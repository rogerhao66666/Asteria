"""One round of a creature battle: choosing moves, who goes first, hits, effects and fainting."""

from __future__ import annotations

import random

from asteria.runtime.creature.battle_style import _effectiveness, _experience_between


class BattleRoundMixin:
    """One round of a creature battle: moves, turn order, hits, effects and fainting."""

    # -- the round -------------------------------------------------------------------------------
    def choose(self, choice):
        """The player's choice for this round: ``("move", ability_id)``, ``("switch",
        member_id)``, ``("item", item_id)``, ``("ball", item_id)`` or ``("run",)``. Switches,
        items, balls and running happen at once (before any move); a move waits for its turn.
        With several creatures a side it is one creature's choice, and a move, an item or a
        ball may carry the ``(side, place)`` it is aimed at."""
        if self.several():
            self._choose_for(choice)
            return
        game = self.game
        actor = self._stage("heroes")
        self.phase = "story"
        kind = choice[0]
        if kind == "run":
            if self._try_to_run(actor):
                return
            self.choice = ("done",)
        elif kind == "switch":
            if game.held_on_stage(actor):
                self.say(
                    self.tr(
                        "creature.cant_switch",
                        "{name} can't be\nswitched out!",
                        name=self.name(actor),
                    )
                )
                self.act("command")
                return
            self._leave_and_switch(actor, choice[1])
            self.choice = ("done",)
        elif kind == "ball":
            self._throw_ball(actor, choice[1])
            if game.battle is None or not game.side_standing("enemies"):
                return
            self.choice = ("done",)
        elif kind == "item":
            self._use_item(actor, choice[1], actor)
            self.choice = ("done",)
        else:
            self.choice = choice
        self._resolve_round()

    def _try_to_run(self, actor):
        """Running away: True when that settles it (refused: the player chooses again; got
        away: the battle is over), False when the attempt failed and cost the turn."""
        game = self.game
        reason = game.escape_unavailable()
        if self.trainer or "no_escape" in self.tags:
            self.say(
                self.game.expand_message(self.encounter["no_running_text"], plain=True)
                if self.encounter.get("no_running_text")
                else self.tr(
                    "creature.no_running", "No! There's no running from a trainer battle!"
                )
            )
            self.act("command")
            return True
        if reason:
            self.say(reason)
            self.act("command")
            return True
        result = game.attempt_escape(actor)
        if result.succeeded:
            game.last_battle_outcome = "ran"
            self._sound("flee")
            self.say(self.tr("creature.got_away", "Got away safely!"))
            self.act("end")
            return True
        self.say(self.tr("creature.cant_escape", "Can't escape!"))
        return False

    def _use_item(self, actor, item_id, target):
        """``actor``'s turn goes to an item from the bag, used on ``target``."""
        game = self.game
        item = game.project.rpg_database.items.get(item_id)
        self.say(
            self.tr(
                "creature.used_item",
                "{player} used {item}!",
                player=self.player_name(),
                item=game.name_of(item, item_id),
            )
        )
        before = self._hp(target)
        game.use_battle_item(actor, item_id, (target,))
        self.act("hp", values={target: self._hp(target)})
        if self._hp(target) > before:
            self.say(
                self.tr(
                    "creature.hp_restored", "{name}'s HP was restored.", name=self.name(target)
                )
            )
        game.drain_battle_log()

    def _resolve_round(self):
        """Every turn of the round in the battle's order: the player's creatures use their
        moves (or nothing, when they already switched, threw or ran), the game's use theirs."""
        game = self.game
        if not self.several():
            actor = self._stage("heroes")
            self.choices = {} if actor is None else {actor: self.choice or ("done",)}
        choices, self.choices = self.choices, {}
        game.plan_round({m: c[1] if c[0] == "move" else None for m, c in choices.items()})
        self._round = {"choices": choices, "start": None, "turns": 0}
        self._play_turns()

    def _play_turns(self):
        """The round's turns one after the other; a move that sends its user back stops them
        until the player has picked who comes in (``_resume_round``)."""
        game, battle, at = self.game, self.game.battle, self._round
        while game.battle is not None and at["turns"] < 50:
            at["turns"] += 1
            if not game.active_enemy_ids() or not game.active_hero_ids():
                break
            # only the first turn may begin a new round: then that round is it
            actor = game.current_turn_actor(new_round=at["start"] is None)
            if actor is None:
                break
            if at["start"] is None:  # the round the choice is for: the next turn's
                at["start"] = battle.turn_queue.round_index
            elif battle.turn_queue.round_index != at["start"]:
                break
            if not game.game_plays(actor):
                choice = at["choices"].pop(actor, ("done",))
                if choice[0] in ("move", "out_of_uses"):
                    try:
                        if self.several():
                            self._use_move(actor, choice)
                        elif choice[0] == "move":
                            game.use_ability(actor, choice[1])
                        else:
                            game.use_out_of_uses_move(actor)
                    except Exception as exc:  # noqa: BLE001 - told to the player, turn passes
                        from asteria.rpg.text.built_in_text import translated

                        self.say(translated(exc, game.tr))
            else:
                game.enemy_act(actor)
            self._tell(game.drain_battle_log())
            if game.battle is None:
                break
            if game.pending_switch is not None:
                self.act("party", forced=True)
                return
            game.end_turn()
            self._tell(game.drain_battle_log())
        if game.battle is not None:  # turns skipped as the round turned over (asleep...)
            self._tell(game.drain_battle_log())
        self.choice = None
        self._after_round()

    def _resume_round(self, in_member):
        """Who comes in for the creature its own move sent back: the round goes on."""
        game = self.game
        game.finish_switch_by_move(in_member)
        self._tell(game.drain_battle_log())
        if game.battle is not None:
            game.end_turn()
            self._tell(game.drain_battle_log())
        self._play_turns()

    def _leave_and_switch(self, out_member, in_member):
        """A change the player chose: whoever strikes a leaving creature does so first."""
        game = self.game
        game.strike_leaving(out_member)
        self._tell(game.drain_battle_log())
        if game.battle is None:
            return
        if out_member not in game.stage_ids("heroes"):  # it fell on the way back
            out_member = None
        self._switch_in(out_member, in_member)

    def _switch_in(self, out_member, in_member):
        """Call ``out_member`` back (when there is one) and send ``in_member`` out."""
        game = self.game
        health = self._hp(in_member)  # (before anything meets it on the stage)
        if out_member is not None:
            key = self._place_key(out_member, "heroes")
            self.say(self._come_back_line(out_member), wait=False)
            self.act("withdraw", side=key, member=out_member)
            game.switch_pet(out_member, in_member)
            self._swap_order(out_member, in_member)
        else:
            game.send_in_pet(in_member)
            key = self._place_key(in_member, "heroes")
            if self.several() and self.visible.get(key) is not None:
                self._swap_order(self.visible[key], in_member)  # it takes that one's place
            else:
                self._lead(in_member)
        self.fallen.discard(in_member)
        met = [e for e in game.drain_battle_log() if e.kind not in ("switched", "sent_in")]
        for name in self.counter_names:  # a creature coming in starts from even stages
            self.counter_seen.pop((in_member, name), None)
        self.say(self._go_line(in_member), wait=False)
        self.act("send_out", side=key, member=in_member, hp=health)
        self.act("box", side=key)
        self.act("mark")
        self._tell(met)

    def _sound(self, moment):
        """A sound of the battle (``sounds``: {moment: sound}), in its place in the story."""
        if self.sounds.get(moment):
            self.act("sound", asset=str(self.sounds[moment]))

    def _cry(self, member_id):
        pattern = str(self.sounds.get("cry", ""))
        if pattern and member_id is not None:
            self.act("sound", asset=pattern.replace("{species}", self._species_key(member_id)))

    def _weather_line(self, kind, moment, member_id=None):
        line = dict(self.weather_rules.get(kind) or {}).get(moment)
        if line:
            name = self.name(member_id, owner=True) if member_id else ""
            self.say(str(line).replace("{name}", name))

    def _state_line(self, state_id, moment, member_id, fallback=None, source=None):
        """The project's line for an ailment ``moment`` (``applied``, ``already``, ``tick``,
        ``prevented``, ``expired``, ``cured``) from ``state_messages``, with ``{name}``."""
        lines = dict(self.state_messages.get(state_id) or {})
        template = lines.get(moment)
        if template == "":  # the project keeps this moment silent
            return ""
        if not template:
            return fallback
        line = str(template).replace("{name}", self.name(member_id, owner=True))
        return line.replace("{source}", self.name(source, owner=True) if source else "")

    def _tell(self, entries):
        """Battle log entries as the story: who used what, a miss, bars, critical blows,
        effectiveness, stat stages, ailments, fainting."""
        game = self.game
        rolled = []  # the outcome tags of the next action's hit checks
        each = {}  # the same by target, for a blow that lands on several
        later = []  # drain / recoil logged before the action they belong to
        for entry in entries:
            kind = entry.kind
            data = dict(entry.data or {})
            if kind == "hit_check":
                tags = [str(t) for t in data.get("tags", ())]
                if data.get("spread"):
                    for target_id in entry.target_ids:
                        each.setdefault(target_id, []).extend(tags)
                else:
                    rolled.extend(tags)
            elif kind in ("drain", "recoil"):
                later.append(entry)
            elif kind == "action" and entry.ability_id:
                self._tell_action(entry, rolled, each)
                for extra in later:
                    self._tell_drain_or_recoil(extra)
                rolled, later, each = [], [], {}
            elif kind == "strikes":
                count = int(data.get("count", 1))
                self.say(self.tr("creature.hit_times", "Hit {count} time(s)!", count=count))
            elif kind == "sent_in" and data.get("side") == "enemies":
                self._tell_foe_sent_in(entry.member_id, data.get("hp"))
            elif kind == "sent_in" and data.get("guest"):
                self.say(self._guest_line(entry.member_id), wait=False)
                self._tell_out(entry.member_id, "heroes", data.get("hp"))
            elif kind == "switched" and data.get("by_move"):
                self._tell_changed_by_move(entry.member_id, entry.target_ids[0], data)
            elif kind == "switched" and data.get("side") == "enemies":
                self._tell_foe_changed(entry.member_id, entry.target_ids[0], data.get("hp"))
            elif kind in self.MOVE_NEWS:
                getattr(self, self.MOVE_NEWS[kind])(entry, data)
            elif kind == "foe_item":
                self._tell_foe_item(entry.member_id, data.get("item", ""))
            elif kind == "foe_item_done":
                self._tell_foe_item_done(entry.member_id, data)
            elif kind == "phase":
                self._tell_phase(entry, data)
            elif kind == "phase_changed" and game.battle is not None:
                member = entry.member_id
                self.act("hp", values={member: self._hp(member)})
                self._tell_moved_counters()
            elif kind == "state_applied":
                self._tell_state(entry, data)
                if data.get("hp") is not None:  # the state itself hurt or healed
                    member = entry.member_id
                    self.act("hp", values={member: data["hp"]}, hit=(member,))
                    self._faint_if_down(member)
            elif kind == "turn_skipped":
                for state_id in data.get("states", ()):
                    line = self._state_line(state_id, "prevented", entry.member_id)
                    if line:
                        self.say(line, wait=False)
                        break
                if data.get("hp") is not None:  # it lost its turn to a blow of its own
                    self.act("hp", values={entry.member_id: data["hp"]}, hit=(entry.member_id,))
                self._faint_if_down(entry.member_id)
            elif kind == "state_turn":
                line = self._state_line(data.get("state", ""), "turn", entry.member_id)
                if line:
                    self.say(line)
            elif kind == "weather_set":
                self._weather_line(data.get("kind", ""), "started")
            elif kind == "weather_failed":
                self.say(self.tr("creature.but_it_failed", "But it failed!"))
            elif kind == "weather_line":
                self._weather_line(data.get("kind", ""), data.get("moment", ""))
            elif kind == "weather_hurt":
                member = entry.member_id
                self._weather_line(data.get("kind", ""), "hurt", member)
                if game.battle is not None and member in game.battle.members:
                    self.act("hp", values={member: self._hp(member)}, hit=(member,))
                    self._faint_if_down(member)
            elif kind == "state_tick":
                line = self._state_line(data.get("state", ""), "tick", entry.member_id)
                if line:
                    self.say(line, wait=False)
                member = entry.member_id
                if game.battle is not None and member in game.battle.members:
                    self.act("hp", values={member: self._hp(member)}, hit=(member,))
                    self._faint_if_down(member)
            elif kind == "state_expired":
                line = self._state_line(data.get("state", ""), "expired", entry.member_id)
                if line:
                    self.say(line)
            elif kind == "state_removed" and data.get("trigger") == "chance":
                line = self._state_line(data.get("state", ""), "cured", entry.member_id)
                if line:
                    self.say(line)

    def _tell_drain_or_recoil(self, entry):
        game = self.game
        member = entry.member_id
        if game.battle is None or member not in game.battle.members:
            return
        self.act("hp", values={member: self._hp(member)})
        if entry.kind == "drain":
            target = (entry.target_ids or (member,))[0]
            self.say(
                self.tr(
                    "creature.drained",
                    "{name} had its\nenergy drained!",
                    name=self.name(target, owner=True),
                )
            )
        else:
            self.say(
                self.tr(
                    "creature.recoil",
                    "{name} is hit\nwith recoil!",
                    name=self.name(member, owner=True),
                )
            )
            self._faint_if_down(member)

    def _tell_action(self, entry, rolled, each=None):
        game = self.game
        user = entry.member_id
        data = dict(entry.data or {})
        names = dict(user=self.name(user, owner=True), move=self.move_name(entry.ability_id))
        if data.get("afar"):  # used rounds ago, it lands now
            self.say(self.tr("creature.lands_now", "{user}'s {move}\ntook effect!", **names))
        elif not data.get("quiet"):  # (a trait's answer with a line of its own)
            # the game moves on by itself: the bars drain under the line
            self.say(self.tr("creature.used", "{user} used {move}!", **names), wait=False)
        definition = game.project.gameplay_library.abilities.get(entry.ability_id)
        fail = self.settings.get("fail_tag", "")
        if fail and fail in getattr(definition, "tags", ()):  # a move with nothing it can do
            self.say(self.tr("creature.but_it_failed", "But it failed!"))
            return
        if self.settings.get("miss_tag", "outcome.miss") in rolled:
            self.say(
                self.tr(
                    "creature.missed",
                    "{name}'s\nattack missed!",
                    name=self.name(user, owner=True),
                )
            )
            return
        miss = self.settings.get("miss_tag", "outcome.miss")
        several = len(entry.target_ids) > 1  # a blow on several: each is told by its name
        missed = {t for t, tags in (each or {}).items() if miss in tags}
        for target_id in entry.target_ids if missed else ():
            if target_id in missed:
                self.say(
                    self.tr(
                        "creature.avoided",
                        "{name} avoided\nthe attack!",
                        name=self.name(target_id, owner=True),
                    )
                )
        if missed and missed >= set(entry.target_ids):
            return
        if game.battle is None:  # it ended the battle
            return
        values = {t: self._hp(t) for t in entry.target_ids if t in game.battle.members}
        values[user] = self._hp(user)
        for target_id, outcome in entry.outcomes or ():
            ratio = _effectiveness(outcome, str(self.settings.get("effectiveness_rules", "")))
            if ratio and values.get(target_id, 0) < self.target_hp.get(target_id, 0):
                self._sound("super" if ratio > 1.001 else "weak" if ratio < 0.999 else "hit")
                break
        self.act("hp", values=values, hit=tuple(entry.target_ids))
        if self.settings.get("crit_tag", "outcome.crit") in rolled:
            self.say(self.tr("creature.critical", "A critical hit!"))
        crit = self.settings.get("crit_tag", "outcome.crit")
        for target_id, tags in (each or {}).items():
            if crit in tags and target_id not in missed:
                self.say(
                    self.tr(
                        "creature.critical_on",
                        "A critical hit\non {name}!",
                        name=self.name(target_id, owner=True),
                    )
                )
        prefix = str(self.settings.get("effectiveness_rules", ""))
        outcome_lines = dict(self.settings.get("outcome_lines") or {})
        for target_id, outcome in entry.outcomes or ():
            if target_id in missed:
                continue
            tags = set(getattr(outcome, "outcome_tags", ()) or ())
            special = next((t for t in outcome_lines if t in tags), None)
            if special is not None:  # e.g. a target that protected itself
                self.say(
                    str(outcome_lines[special]).replace("{name}", self.name(target_id, owner=True))
                )
                continue
            ratio = _effectiveness(outcome, prefix)
            if ratio == 0:
                self.say(
                    self.tr(
                        "creature.no_effect",
                        "It doesn't affect {name}...",
                        name=self.name(target_id, owner=True),
                    )
                )
            elif ratio > 1.001 and several:
                self.say(
                    self.tr(
                        "creature.super_effective_on",
                        "It's super effective\non {name}!",
                        name=self.name(target_id, owner=True),
                    )
                )
            elif ratio < 0.999 and several:
                self.say(
                    self.tr(
                        "creature.not_very_effective_on",
                        "It's not very effective\non {name}...",
                        name=self.name(target_id, owner=True),
                    )
                )
            elif ratio > 1.001:
                self.say(self.tr("creature.super_effective", "It's super effective!"))
            elif ratio < 0.999:
                self.say(self.tr("creature.not_very_effective", "It's not very effective..."))
        self._tell_counters(entry)
        for target_id in values:
            self._faint_if_down(target_id)

    def _tell_moved_counters(self):
        """Tell every stat stage that moved since last told; returns which ones."""
        game = self.game
        moved_any = set()
        if not self.counter_names or game.battle is None:
            return moved_any
        battle = game.battle
        own = self._out("heroes") if self.several() else game.stage_ids("heroes")
        for member_id in (*game.stage_ids("enemies"), *own):
            pool = battle.member(member_id).subject.resources
            for counter, label in self.counter_names.items():
                if not pool.contains(counter):
                    continue
                now = pool.current(counter)
                before = self.counter_seen.get((member_id, counter), 0.0)
                self.counter_seen[(member_id, counter)] = now
                moved = int(round(now - before))
                if moved:
                    moved_any.add((member_id, counter))
                    words = dict(name=self.name(member_id, owner=True), stat=label)
                    self.say(self._stat_line(max(-2, min(2, moved)), words))
        return moved_any

    def _tell_counters(self, entry):
        """Stat stages that moved since last told (``counters`` names them): rose / fell,
        sharply / harshly - from the action or anything it set off; a stage the action meant
        to move that was already at its end would not go further."""
        game = self.game
        if not self.counter_names or game.battle is None:
            return
        battle = game.battle
        moved_any = self._tell_moved_counters()
        definition = game.project.gameplay_library.abilities.get(entry.ability_id)
        for application in getattr(definition, "effects", ()) or ():
            members = (entry.member_id,) if application.mode.value == "self" else entry.target_ids
            for operation in application.effect.operations:
                counter = operation.target
                if counter not in self.counter_names:
                    continue
                value = operation.value
                wanted = (
                    float(value)
                    if isinstance(value, (int, float))
                    else sum(
                        t.coefficient
                        for t in getattr(value, "terms", ())
                        if t.source.value == "constant"
                    )
                )
                for member_id in members:
                    if (member_id, counter) in moved_any or member_id not in battle.members:
                        continue
                    words = dict(
                        name=self.name(member_id, owner=True), stat=self.counter_names[counter]
                    )
                    if wanted > 0:
                        self.say(
                            self.tr(
                                "creature.stat_wont_rise",
                                "{name}'s {stat}\nwon't go higher!",
                                **words,
                            )
                        )
                    elif wanted < 0:
                        self.say(
                            self.tr(
                                "creature.stat_wont_fall",
                                "{name}'s {stat}\nwon't go lower!",
                                **words,
                            )
                        )

    def _stat_line(self, moved, words):
        """The line for a stat stage that moved by ``moved`` (-2..2)."""
        if moved >= 2:
            return self.tr("creature.stat_sharply_rose", "{name}'s {stat}\nsharply rose!", **words)
        if moved == 1:
            return self.tr("creature.stat_rose", "{name}'s {stat}\nrose!", **words)
        if moved == -1:
            return self.tr("creature.stat_fell", "{name}'s {stat}\nfell!", **words)
        return self.tr("creature.stat_harshly_fell", "{name}'s {stat}\nharshly fell!", **words)

    def _tell_state(self, entry, data):
        state_id = data.get("state", "")
        member = entry.member_id
        if data.get("applied"):
            definition = self.game.project.gameplay_library.states.get(state_id)
            label = self.game.name_of(definition, "") or state_id
            fallback = self.tr(
                "creature.state_applied",
                "{name} is now {state}!",
                name=self.name(member, owner=True),
                state=label,
            )
            line = self._state_line(state_id, "applied", member, fallback, data.get("source"))
            if line:
                self.say(line)
            return
        if float(data.get("chance", 1.0)) < 1.0:
            return  # a secondary effect that did not come: nothing is said
        reason = data.get("reason", "")
        if reason == "immune":
            self.say(
                self.tr(
                    "creature.no_effect",
                    "It doesn't affect {name}...",
                    name=self.name(member, owner=True),
                )
            )
        elif reason == "already" and self._state_line(state_id, "already", member):
            self.say(self._state_line(state_id, "already", member))
        else:
            self.say(self.tr("creature.but_it_failed", "But it failed!"))

    def _tell_foe_sent_in(self, member, hp=None):
        """A trainer's next creature: the player may first change theirs (the game asks
        when it has another one ready), then the foe comes out."""
        offered = not self.several() and self.trainer and self.game.bench_ids("heroes")
        if offered and self._stage("heroes"):
            self.say(
                self.tr(
                    "creature.about_to_use",
                    "{trainer} is\nabout to use {name}.",
                    trainer=self.trainer_title(),
                    name=self.name(member),
                )
            )
            self.say(
                self.tr(
                    "creature.will_change",
                    "Will {player} change\ncreatures?",
                    player=self.player_name(),
                ),
                wait=False,
            )
            self.act("ask", question="change", member=member)
        self._tell_foe_out(member, hp)

    def _tell_foe_out(self, member, hp=None):
        self.say(
            self.tr(
                "creature.trainer_sent_out",
                "{trainer} sent out {name}!",
                trainer=self.trainer_title() or self.tr("creature.foe", "The foe"),
                name=self.name(member),
            ),
            wait=False,
        )
        for name in self.counter_names:  # whoever comes in starts from even stages
            self.counter_seen.pop((member, name), None)
        self._tell_out(member, "enemies", hp)
        self.act("mark")

    def _tell_foe_changed(self, out_member, in_member, hp=None):
        """A trained foe called its creature back for another."""
        key = self._place_key(out_member, "enemies")
        self.say(
            self.tr(
                "creature.trainer_withdrew",
                "{trainer} withdrew {name}!",
                trainer=self.trainer_title() or self.tr("creature.foe", "The foe"),
                name=self.name(out_member),
            ),
            wait=False,
        )
        self.act("withdraw", side=key, member=out_member)
        self._tell_foe_out(in_member, hp)

    def _tell_foe_item(self, member, item_id):
        game = self.game
        item = game.project.rpg_database.items.get(item_id)
        self.say(
            self.tr(
                "creature.used_item",
                "{player} used {item}!",
                player=self.trainer_title() or self.name(member, owner=True),
                item=game.name_of(item, item_id),
            )
        )

    def _tell_foe_item_done(self, member, data):
        self.act("hp", values={member: self._hp(member)})
        name = self.name(member, owner=True)
        if data.get("healed"):
            self.say(self.tr("creature.hp_restored", "{name}'s HP was restored.", name=name))
        for state_id in data.get("cured", ()):
            fallback = self.tr("creature.cured", "{name} is well again!", name=name)
            line = self._state_line(state_id, "cured", member, fallback)
            if line:
                self.say(line)

    def _faint_if_down(self, member_id):
        if member_id in self.drop or member_id in self.fallen or self._hp(member_id) > 0:
            return
        self.fallen.add(member_id)
        self._cry(member_id)
        self._sound("faint")
        self.act("faint", member=member_id)
        self.say(
            self.tr("creature.fainted", "{name} fainted!", name=self.name(member_id, owner=True))
        )

    def _after_round(self):
        game = self.game
        if game.battle is None:  # a turning point of the encounter stopped it
            self.act("end")
            return
        game.round_over()
        self._tell(game.drain_battle_log())
        if game.battle is None:
            self.act("end")
            return
        game.weather_round(self.weather_rules)
        self._tell(game.drain_battle_log())
        if game.bring_in():  # (one on one the next foe is already in)
            self._tell(game.drain_battle_log())
        if game.close_round():  # a turning point before anyone chooses again
            self._tell(game.drain_battle_log())
        if game.battle is None:
            self.act("end")
            return
        if self.several():
            self._after_several()
            return
        if not game.side_standing("enemies"):
            self._victory()
            return
        if not game.active_hero_ids():
            if game.switch_needed("heroes"):
                if not self.trainer and "no_escape" not in self.tags:
                    # in the wild the game asks first; "no" tries to run
                    self.say(self.tr("creature.use_next", "Use next creature?"), wait=False)
                    self.act("ask", question="next")
                    return
                self.act("party", forced=True)
                return
            self._defeat()
            return
        self.act("command")

    def _throw_ball(self, actor, item_id, target=None):
        game = self.game
        target = target or self._stage("enemies")
        key = self._place_key(target, "enemies")
        item = game.project.rpg_database.items.get(item_id)
        self.say(
            self.tr(
                "creature.threw",
                "{player} used {item}!",
                player=self.player_name(),
                item=game.name_of(item, item_id),
            ),
            wait=False,
        )
        chance = game.capture_chance(target, item_id) or 0.0
        caught = game.attempt_capture(actor, target, item_id=item_id)
        logged = [e for e in game.drain_battle_log() if e.kind == "capture"]
        shakes = (logged[-1].data or {}).get("shakes") if logged else None
        if shakes is None:  # a rule without shake checks: as many shakes as the odds suggest
            rng = random.Random(f"{game.encounter_id}:{target}:{len(game.pets())}")
            shakes = 3 if caught else min(3, sum(rng.random() < chance**0.25 for _ in range(3)))
        self.act("throw", member=target, side=key, shakes=min(3, int(shakes)), caught=caught)
        if caught:
            self.say(
                self.tr("creature.caught", "Gotcha! {name} was caught!", name=self.name(target))
            )
            pet = game.pets()[-1]
            if pet.instance_id not in {p.instance_id for p in game.party_pets()}:
                self.say(
                    self.tr(
                        "creature.sent_to_storage",
                        "{name} was transferred to storage.",
                        name=game.pet_display(pet),
                    )
                )
            if not game.active_enemy_ids() and not game.bench_ids("enemies"):
                self._victory(caught=True)
            else:  # the others fight on
                self.act("gone", side=key)
        else:
            lines = (
                lambda: self.tr("creature.broke_free", "Oh, no! It broke free!"),
                lambda: self.tr("creature.almost", "Aww! It appeared to be caught!"),
                lambda: self.tr("creature.so_close", "Aargh! Almost had it!"),
                lambda: self.tr("creature.shoot", "Shoot! It was so close, too!"),
            )
            self.say(lines[min(shakes, 3)]())

    def _victory(self, caught=False):
        game = self.game
        game.last_battle_outcome = "caught" if caught else "won"
        self.act("music", track=self.music("victory"))  # the win's tune starts as the foe falls
        before = {p.instance_id: (p.level, p.experience, p.species_id) for p in game.pets()}
        currencies = dict(game.save.rpg_state.currencies)
        try:
            game.finish_victory()
        except Exception as exc:  # noqa: BLE001 - the field must come back
            self.say(str(exc))
        game.drain_battle_log()
        for pet in game.pets():
            old = before.get(pet.instance_id)
            if old is None:
                continue
            species = game.pet_species(pet)
            gained = _experience_between(species, old[0], old[1], pet.level, pet.experience)
            if gained > 0:
                self.say(
                    self.tr(
                        "creature.exp",
                        "{name} gained {amount} EXP. Points!",
                        name=pet.name(species),
                        amount=f"{gained:g}",
                    )
                )
            if pet.level > old[0]:
                self.say(
                    self.tr(
                        "creature.level_up",
                        "{name} grew to LV. {level}!",
                        name=pet.name(species),
                        level=pet.level,
                    )
                )
            if pet.species_id != old[2]:
                self.say(
                    self.tr(
                        "creature.evolved",
                        "{name} evolved into {species}!",
                        name=pet.nickname
                        or game.project.rpg_database.pet_species[old[2]].display_name,
                        species=species.display_name,
                    )
                )
        if self.trainer:
            self.say(
                self.tr(
                    "creature.defeated_trainer",
                    "{player} defeated {trainer}!",
                    player=self.player_name(),
                    trainer=self.trainer_title(),
                )
            )
            speech = self.trainer.get("defeat_text")
            if speech:  # the trainer comes back out and says a word
                self.slides.pop("trainer_out", None)
                if self.several() or self.ended_by_phase:  # (some may still stand there)
                    for key in self._keys("enemies"):
                        self.act("gone", side=key)
                else:
                    self.visible["enemies"] = None
                self.act("trainer", show=True)
                self.act("slide", name="trainer_in", seconds=0.4)
                for page in speech if isinstance(speech, list) else [speech]:
                    self.say(self.game.expand_message(str(page), plain=True))
            prize = float(self.trainer.get("prize", 0) or 0)
            currency = self.settings.get("currency", "gold")
            if prize:
                state = game.save.rpg_state
                state.currencies[currency] = state.currencies.get(currency, 0.0) + prize
                self.say(
                    self.tr(
                        "creature.prize",
                        "{player} got {amount} for winning!",
                        player=self.player_name(),
                        amount=f"{self.settings.get('currency_symbol', '$')}{prize:g}",
                    )
                )
        _ = currencies, caught
        self.act("end")

    def _defeat(self):
        self.game.last_battle_outcome = "lost"
        if self.ended_by_phase == "lost":  # its own lines said how
            self.act("lost")
            return
        self.say(
            self.tr(
                "creature.out_of_creatures",
                "{player} is out of usable creatures!",
                player=self.player_name(),
            )
        )
        self.say(self.tr("creature.whited_out", "{player} whited out!", player=self.player_name()))
        self.act("lost")
