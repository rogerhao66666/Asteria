"""Running away, ending turns, objectives, enemy turns, the battle log, previews and casts."""

from __future__ import annotations

from dataclasses import replace

from asteria.rpg import BattleAction, RpgActorSnapshot
from asteria.rpg.battle.lifecycle import resolve_escape_chance
from asteria.rpg.battle.move_choice import choose_move, move_rules_of
from asteria.rpg.battle.targeting import TargetRelation
from asteria.runtime.session.battle_phases import BattlePhasesMixin
from asteria.runtime.session.opponents import OpponentsMixin
from asteria.runtime.session.support import BattleLogEntry, GameSessionError, _base_relative


class TurnsMixin(OpponentsMixin, BattlePhasesMixin):
    # -- running away -----------------------------------------------------------------------
    # defaults until something sets them (code may read them first)
    _turn_delay = 0.0

    def _escape_rule(self):
        """The escape rule an ``escape:<id>`` encounter tag names, else the first by id."""
        rules = self.battle.escape_rules if self.battle is not None else {}
        chosen = self._encounter_choice("escape", rules) if rules else None
        return chosen or (rules[sorted(rules)[0]] if rules else None)

    def escape_unavailable(self):
        """Why the party cannot run now ("" when it can): no rule, or an encounter tagged
        ``no_escape`` (a boss)."""
        if self.battle is None:
            return "Not in battle"
        if self._escape_rule() is None:
            return self.tr("battle.escape.no_rule", "The project defines no escape rule")
        encounter = self.project.rpg_database.encounters.get(self.encounter_id or "")
        if encounter is not None and "no_escape" in encounter.tags:
            return self.tr(
                "battle.escape.blocked", "This battle has no_escape: there is no running away"
            )
        if any(self.held_on_stage(member_id) for member_id in self.stage_ids("heroes")):
            return self.tr("battle.escape.held", "Can't escape!")
        return ""

    def weather_round(self, rules):
        """The end of a round under weather: it counts down and may stop; fighters it hurts lose
        ``hurt_share``-ths of their top health unless they carry an ``immune_tags`` tag."""
        weather = self.battle_weather() if self.battle is not None else None
        self._weather_done = max(1, self._round_done)
        if weather is None:
            return
        kind = weather[0]
        rule = dict(dict(rules or {}).get(kind) or {})
        context = self.save.event_context
        turns = int(context.get_variable(self.BATTLE_WEATHER_TURNS, 0) or 0)
        if turns == 1:
            self.set_battle_weather("none")
            self._log("weather_line", data={"kind": kind, "moment": "ended"})
            return
        if turns > 1:
            context.set_variable(self.BATTLE_WEATHER_TURNS, turns - 1)
        self._log("weather_line", data={"kind": kind, "moment": "continues"})
        share = int(rule.get("hurt_share", 0) or 0)
        resource = self.rules.knockout_resource_id
        if not share or not resource:
            return
        immune = tuple(rule.get("immune_tags", ()))
        for member_id in (*self.active_enemy_ids(), *self.active_hero_ids()):
            subject = self.battle.member(member_id).subject
            if subject.tags.contains_any(immune):
                continue
            hurt = max(1, int(subject.resources.maximum(resource) // share))
            subject.resources.change(resource, -hurt)
            self._log("weather_hurt", member_id=member_id, data={"kind": kind})
        self.settle_objectives()
        if self.battle is not None and self.battle.benched:
            self._refill_slots("enemies")

    def held_on_stage(self, member_id):
        """The states that keep this member from running or being switched out (Wrap...)."""
        if self.battle is None or member_id is None:
            return ()
        self._release_held()
        subject = self.battle.member(member_id).subject
        return self.battle.battle_states.leaving_blocked_by(subject)

    def _release_held(self):
        """A hold ends when whoever holds a member is gone from the stage (or down)."""
        battle = self.battle
        policies = battle.battle_states.policies
        for member in battle.members.values():
            states = member.subject.states
            if states is None or member.member_id in battle.benched:
                continue
            for active in list(states.active_states()):
                policy = policies.get(active.state_id)
                if policy is None or not policy.blocks_leaving:
                    continue
                holder = battle.members.get(active.source_id or "")
                if (
                    holder is None
                    or holder.member_id in battle.benched
                    or not battle.is_active(holder)
                ):
                    states.remove(active.state_id)

    def escape_chance(self):
        rule = self._escape_rule()
        return None if rule is None else resolve_escape_chance(rule, self.battle)

    def attempt_escape(self, actor_id, *, rng=None):
        """Try to run: on success the battle ends with no reward and the party is back on the
        field; a failure only costs the turn."""
        reason = self.escape_unavailable()
        if reason:
            raise GameSessionError("cannot escape: " + reason)
        rule = self._escape_rule()
        result = self.battle.attempt_escape(rule.rule_id, rng=rng or self.battle.rng)
        self._log(
            "escape",
            member_id=str(actor_id),
            data={"succeeded": result.succeeded, "chance": result.chance},
        )
        if result.succeeded:
            self.leave_battle("ran")
        return result

    def end_turn(self):
        if self.mode != "battle":
            raise GameSessionError("no active battle")
        logged, self._logged_turn = self._logged_turn, None
        delay, self._turn_delay = self._turn_delay, 0.0
        if logged is not None and logged[1] in self.battle.benched:
            result = None  # it was called back in its turn: the turn left the order with it
        else:
            result = self.battle.advance_turn(recovery=delay)
        self._turn_settled()
        self.run_battle_phases()
        if self.battle is None:
            return result  # a phase ended the battle
        self.settle_objectives()
        if self.battle is not None and self.battle.benched:
            self._refill_slots("enemies")  # the foes' bench fills their empty slots at once
            if self._guest_places and not self._hold_refill:
                self.refill_guests()
        return result

    def settle_objectives(self):
        """Let the battle's objectives decide the fight: when one succeeds or fails (a leader
        fell, a vigil was held, a ward broke), the side it defeats is knocked out, so the usual
        victory / defeat follows. Returns the deciding outcome, or None."""
        if self.battle is None:
            return None
        outcome = self.battle.resolve_outcome()
        if not outcome.finished or not outcome.objective_ids:
            return None
        resource = self.rules.knockout_resource_id
        for side in outcome.defeated_sides:
            party = self.battle.parties.get(side)
            members = () if party is None else party.members
            if not any(self.battle.is_active(m) for m in members):
                continue  # an empty stage alone: the bench may still come in
            for member in members:
                # (those waiting on the bench too: nobody comes in for a side that lost)
                if resource and self.battle.standing(member):
                    pool = member.subject.resources
                    if resource in pool.to_data()["values"]:
                        pool.get(resource).minimum = 0.0
                        pool.set_current(resource, 0.0)
        return outcome

    def enemy_act(self, member_id):
        """One enemy action: its bound AI, else its first ability on default targets."""
        if self.mode != "battle":
            raise GameSessionError("no active battle")
        if str(member_id) in self._acted_early:
            return None  # it struck a creature that was leaving: that was its turn
        if self._foe_flees(member_id):
            return None
        enemy_id = str(member_id).split(":", 1)[0]
        binding = self.project.rpg_database.enemy_behavior_bindings.get(enemy_id)
        if binding is not None:
            return self.enemy_turn(member_id, binding.ai_id)
        record = self.foe_record(member_id)
        aimed = None  # (the targets, whether they are settled) of a planned move
        if record is not None:  # a creature: its planned move, else one with uses left
            if self._do_besides_move(member_id):
                return None
            planned = self._planned.pop(str(member_id), None)
            if planned is not None and planned not in self.battle.member(member_id).ability_ids:
                planned = None  # it changed since: it picks among the moves it has now
            if planned is not None and planned not in self.usable_moves(member_id):
                if self.out_of_uses_move(member_id):
                    planned = None
                else:  # a state came over it since it chose: the turn is lost
                    reason = self.ability_unavailable(member_id, planned)
                    self._log("move_refused", member_id=str(member_id), ability_id=planned,
                              data={"reason": reason})  # fmt: skip
                    return None
            if planned is not None:
                wanted = (self._planned_targets or {}).pop(str(member_id), None)
                aimed = self.aim(member_id, planned, wanted)
            ability_id = planned if planned is not None else self._creature_move(member_id)
            if ability_id is None:
                if self.out_of_uses_move(member_id):
                    targets = self.default_targets(member_id, self.out_of_uses_move(member_id))
                    return self.use_out_of_uses_move(member_id, targets)
                return None
        else:
            definition = self.project.rpg_database.enemies.get(enemy_id)
            if definition is None or not definition.abilities:
                return None
            ability_id = definition.abilities[0]
        targets, settled = aimed or (self.default_targets(member_id, ability_id), False)
        if not targets:
            return None
        # the same per-hit path as a hero's action: its hits roll their checks (a miss, a
        # critical blow) and the action is logged there
        offensive = self.ability_offensive(ability_id)
        repeated = self.forced_move(member_id) == ability_id
        targets, forced = self._override_targets(member_id, targets)
        self._forced_cast = forced or settled
        try:
            results = self._repeat_action(member_id, ability_id, targets, offensive, 1)
        finally:
            self._forced_cast = False
        result = results[-1] if results else None
        if record is not None and not repeated:
            self.spend_pet_use(record, ability_id)
        if self.battle is not None:
            self._note_move(member_id, ability_id)
        if (
            self.battle is not None and results and getattr(result, "success", True)
        ):  # enemy abilities apply their states, gains and commands too
            self._after_ability(
                member_id, self.battle.ability_runtime.registry.get(ability_id), targets
            )
        return result

    def _creature_move(self, member_id):
        """A creature foe's move: one of its moves with uses left, at random (None: none)."""
        allowed = self.usable_moves(member_id)
        usable = [a for a in self.battle.member(member_id).ability_ids if a in allowed]
        if not usable:
            return None

        rules = move_rules_of(self._encounter_tags())
        if not rules:
            return self.battle.rng.choice(usable)
        targets = self.opponents_of(member_id)
        return choose_move(self, member_id, usable, targets[0] if targets else None, rules)

    def _encounter_tags(self):
        encounter = self.project.rpg_database.encounters.get(self.encounter_id or "")
        return tuple(getattr(encounter, "tags", ()) or ())

    _planned = {}  # member id -> the move it chose for this round

    def plan_round(self, choices=None):
        """Everyone chooses before the round, as in creature games: ``choices`` gives the
        heroes' (``{member id: ability id or None}``); every creature the game plays (the
        foes, the player's guests) picks its move now (used on its turn) and whom it aims at,
        or a change of creature or an item where the encounter's rules say so - those go
        before any move. The round then goes by the moves' ``priority``, then speed (a
        speed-ordered scheduler). Returns ``{member id: priority}``."""
        if self.battle is None:
            return {}
        self._rounds_fought += 1
        self._between_rounds = False
        registry = self.battle.ability_runtime.registry
        self._note_faced()
        self._chosen = {str(m): a for m, a in dict(choices or {}).items() if a}
        self._planned, self._planned_targets = {}, {}
        priorities = {}
        for member_id, ability_id in dict(choices or {}).items():
            definition = registry.get(ability_id) if ability_id else None
            priorities[str(member_id)] = int(getattr(definition, "priority", 0) or 0)
        played = [
            m
            for m in (*self.active_enemy_ids(), *self.active_hero_ids())
            if self.foe_record(m) is not None and self.game_plays(m)
        ]
        priorities.update(self._plan_besides_moves(played))
        for member_id in played:
            if member_id in self._foe_plans:
                continue
            early = self._early_plans.pop(member_id, None)
            ability_id, target = early or self._game_move(member_id)
            if ability_id is None:
                continue
            self._planned[member_id] = ability_id
            self._planned_targets[member_id] = target
            priorities[member_id] = int(getattr(registry.get(ability_id), "priority", 0) or 0)
        scheduler = self.battle.scheduler
        if scheduler is not None and hasattr(scheduler, "set_priorities"):
            scheduler.set_priorities(priorities)
        return priorities

    def run_enemy_turns(self, *, limit=1000):
        """Advance through enemy turns until a hero must act or the battle is decided.

        Returns ``(hero_id_or_None, ((enemy_member_id, result_or_error), ...))``.
        """
        log = []
        for _ in range(int(limit)):
            if self.battle is None:  # a phase of the encounter ended it
                return None, tuple(log)
            actor_id = self.current_turn_actor()
            if actor_id is None or not self.game_plays(actor_id):
                if not self.active_hero_ids() and not self.switch_needed("heroes"):
                    self._log(
                        "battle_finished",
                        data={"winning_sides": ("enemies",), "defeated_sides": ("heroes",)},
                    )
                return actor_id, tuple(log)
            try:
                outcome = self.enemy_act(actor_id)
            except Exception as exc:
                outcome = exc
            log.append((actor_id, outcome))
            self.end_turn()
        raise GameSessionError("enemy turns did not yield to a hero")

    def _log(self, kind, **values):
        self._log_sequence += 1
        entry = BattleLogEntry(self._log_sequence, kind, **values)
        self.battle_log.append(entry)
        return entry

    def drain_battle_log(self):
        """Return and clear battle facts recorded since the last drain."""
        values = tuple(self.battle_log)
        self.battle_log.clear()
        return values

    def _knockout_values(self, target_ids):
        resource = self.rules.knockout_resource_id
        values = {}
        for target_id in target_ids:
            pool = self.battle.member(target_id).subject.resources
            if resource and resource in pool.to_data()["values"]:
                values[target_id] = pool.current(resource)
        return values

    def _action_outcomes(self, actor_id, ability_id, target_ids, before=None):
        """Interaction outcomes for opponent targets, valued by the observed knockout-resource
        change.

        Outcome tags/disposition come from the non-mutating interaction resolver;
        ``value.resolved_value`` is replaced by how much the knockout resource
        actually dropped (when ``before`` was measured), so presentation shows
        what happened rather than a multiplier.
        """
        if not self.ability_offensive(ability_id):
            return ()
        action = BattleAction(actor_id, ability_id, tuple(target_ids))
        after = self._knockout_values(target_ids)
        outcomes = []
        for target_id in target_ids:
            outcome = self.battle.resolve_interaction(action, target_id, 1.0)
            if before is not None and target_id in before and target_id in after:
                observed = max(0.0, before[target_id] - after[target_id])
                outcome = replace(outcome, value=replace(outcome.value, resolved_value=observed))
            outcomes.append((target_id, outcome))
        return tuple(outcomes)

    def preview(self, actor_id, ability_id, target_ids):
        """Predicted resource changes of an action (same pipeline as execute; nothing mutates)."""
        if self.mode != "battle":
            raise GameSessionError("no active battle")
        return self.battle.preview_action(BattleAction(actor_id, ability_id, tuple(target_ids)))

    def execute(self, actor_id, ability_id, target_ids, *, waive_costs=False):
        if self.mode != "battle":
            raise GameSessionError("no active battle")
        result = self.battle.execute(
            BattleAction(actor_id, ability_id, target_ids, forced=self._forced_cast),
            waive_costs=waive_costs,
        )
        if self.rules.action_timing == "timeline":
            recovery = self.battle.action_timing.definition_for(ability_id).recovery
            self._turn_delay = max(self._turn_delay, recovery)  # applied when the turn ends
        return result

    def _begin_cast(self, actor_id, ability_id, targets, timing):
        """Start a cast (ActionTimingDefinition startup + cast time): validated now, resolved
        later by
        ``resolve_casts``; the caster's next turn moves back by the cast time and recovery."""
        battle = self.battle
        action = battle._validate_action(BattleAction(actor_id, ability_id, targets))
        current = float(getattr(battle.turn_queue, "current_time", 0.0) or 0.0)
        ready = battle.turn_queue.peek()
        if ready is not None and ready.member_id == action.actor_id:
            current = max(current, float(getattr(ready, "ready_time", current)))
        pending = battle.action_timing.begin(action, current_time=current)
        self._turn_delay = max(self._turn_delay, timing.windup + timing.recovery)
        self._log(
            "cast_started",
            member_id=str(actor_id),
            ability_id=str(ability_id),
            target_ids=tuple(action.target_ids),
            data={"resolve_at": pending.resolve_at, "cast_time": timing.windup},
        )
        return ()

    def resolve_casts(self):
        """Resolve every cast whose time has come (before the next member acts)."""
        if self.battle is None or not self.battle.action_timing.pending():
            return ()
        results = self.battle.resolve_due_actions()
        for result in results:
            action = result.action
            self._log(
                "action",
                member_id=action.actor_id,
                ability_id=action.ability_id,
                target_ids=action.target_ids,
            )
        return results

    def enemy_turn(self, member_id, ai_id):
        if self.mode != "battle":
            raise GameSessionError("no active battle")
        decision = self.battle.enemy_ai.decide(self.battle, ai_id, member_id, rng=self.battle.rng)
        if decision is None:
            return None
        if decision.action_kind == "ability" and decision.payload.get("ability_id"):
            return self._enemy_ability_turn(member_id, decision)
        before = self._knockout_values(decision.target_ids)
        result = self.battle.enemy_ai.execute_decision(self.battle, decision, rng=self.battle.rng)
        ability_id = (
            decision.payload.get("ability_id") if decision.action_kind == "ability" else None
        )
        if ability_id:
            self._log(
                "action",
                member_id=str(member_id),
                ability_id=str(ability_id),
                target_ids=tuple(decision.target_ids),
                outcomes=self._action_outcomes(member_id, ability_id, decision.target_ids, before),
            )
            if self.battle is not None and getattr(result, "success", True):
                definition = self.battle.ability_runtime.registry.get(ability_id)
                self._after_ability(member_id, definition, tuple(decision.target_ids))
        return result

    def _enemy_ability_turn(self, member_id, decision):
        """An enemy's ability goes through the same per-hit path as a hero's: every hit rolls
        its own checks and instant-kill, and reactions answer it."""
        ability_id = str(decision.payload["ability_id"])
        targets = tuple(decision.target_ids)
        offensive = self.ability_relation(ability_id) == TargetRelation.OPPONENT
        targets, self._forced_cast = self._override_targets(member_id, targets)
        try:
            results = self._repeat_action(member_id, ability_id, targets, offensive, 1)
        finally:
            self._forced_cast = False
        result = results[-1] if results else None
        ai = self.battle.enemy_ai
        ai.set_memory(decision.actor_id, "last_rule_id", decision.rule_id)
        ai.set_memory(
            decision.actor_id,
            "action_count",
            int(ai.get_memory(decision.actor_id, "action_count", 0)) + 1,
        )
        if self.battle is not None and results:
            definition = self.battle.ability_runtime.registry.get(ability_id)
            self._note_move(member_id, ability_id)
            self._after_ability(member_id, definition, targets)
        return result

    def active_enemy_ids(self):
        if self.battle is None:
            return ()
        return tuple(
            m.member_id for m in self.battle.parties["enemies"].members if self.battle.is_active(m)
        )

    def active_hero_ids(self):
        if self.battle is None:
            return ()
        return tuple(
            m.member_id for m in self.battle.parties["heroes"].members if self.battle.is_active(m)
        )

    def _write_battle_heroes_to_save(self):
        self._write_battle_pets_to_save()
        for member in self.battle.members.values():  # the weather tag lasts one battle
            tags = member.subject.tags
            for tag in [t for t in tags.values() if t.startswith(self.WEATHER_TAG_PREFIX)]:
                tags.remove(tag)
        for member in self.battle.parties["heroes"].members:
            if member.member_id not in self.project.rpg_database.actors:
                continue  # a pet unit is not an actor: its record is the owned pet
            old = self.save.rpg_state.actor_snapshots.get(member.member_id)
            ability_state = None if old is None else old.ability_state
            # keep the base, not the battle's build: the next build adds level growth, trees,
            # gear, passives and stat formulas again (storing them compounded every fight)
            base = self._actor_runtime(member.member_id)
            self.save.rpg_state.actor_snapshots[member.member_id] = RpgActorSnapshot(
                member.member_id,
                base.stats.to_data(),
                _base_relative(member.subject.resources, base.resources).to_data(),
                member.subject.tags.to_data(),
                ability_state,
            )
