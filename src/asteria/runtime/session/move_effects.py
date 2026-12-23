"""What a creature battle remembers between moves and what moves do besides damage: the moves a
state leaves to choose from, states laid on a whole side, effects that come rounds later,
changes of creature, moves that become other moves, copied moves and forms, held items."""

from __future__ import annotations

from asteria.gameplay.abilities import _effective_stats
from asteria.gameplay.conditions import GameplayConditionContext
from asteria.gameplay.expressions import SubjectView, evaluate
from asteria.gameplay.states import StackingPolicy
from asteria.gameplay.triggers import TriggerEvent, TriggerRuntime
from asteria.rpg.battle.reactions import reaction_word_key
from asteria.rpg.text import data_text
from asteria.runtime.session.support import GameSessionError

LASTING = 1e9  # rounds: as long as what it copies
MAX_CHAIN = 4  # an answer to an answer to an answer...
KEEPS_ITEM = "keeps_item"
SIDES = {"own_side": True, "foe_side": False}


class MoveEffectsMixin:
    """The memory of a battle's moves and the effects that outlast one."""

    # defaults until a battle sets them (code may read them first)
    _side_states = None  # side -> {state id: {"rounds", "layers", "source"}}
    _later = ()  # effects that come later: {"rounds", "ability", "actor", "place", "member"}
    _last_moves = {}  # member id -> the move it used last since it came in
    _last_used = _last_before = ""  # the move anyone used last, and the one before it
    _state_moves = {}  # (member id, state id) -> the move the state is about
    _state_seats = {}  # (member id, state id) -> where the one that gave it stood
    _copied = {}  # member id -> {"species", "stats", "counters"} while it has another's form
    _own_moves = {}  # member id -> its own moves while one of them is copied
    _own_tags = {}  # member id -> its tags as it came into the battle
    _items_back = {}  # pet instance id -> the item it gets back after the battle
    _entries_due = False  # who stands at the beginning has not "come in" yet
    _round_done = 0  # the last round whose end was played
    _weather_done = 0  # the last round the weather counted
    _acted_early = frozenset()  # who struck a leaving creature: its turn is used
    _early_plans = {}  # a foe's move picked before the round was planned
    _chosen = {}  # the heroes' moves of this round
    _faced = {}  # foe member id -> the creatures of the player that stood against it
    _known_down = frozenset()
    _chain_depth = 0
    last_outcome_tags = frozenset()
    _afar = False
    _triggers = {}
    asks_switch = False  # the host lets the player pick who comes in after a move
    pending_switch = None  # (member id, keeps) waiting for that pick

    def _begin_move_effects(self):
        self._side_states = {"heroes": {}, "enemies": {}}
        self._later, self._last_moves = [], {}
        self._last_used = self._last_before = ""
        self._state_moves, self._state_seats = {}, {}
        self._copied, self._own_moves, self._items_back = {}, {}, {}
        self._own_tags = {}
        for member_id in self.battle.members:
            self._remember_tags(member_id)
        self._entries_due, self._round_done, self._weather_done = True, 0, 0
        self._acted_early, self._early_plans, self._chosen = set(), {}, {}
        self._faced, self._known_down, self._triggers = {}, set(), {}
        self._chain_depth, self._afar = 0, False
        self.asks_switch, self.pending_switch = False, None

    def _remember_tags(self, member_id):
        """What a fighter is besides what its states and the weather make it."""
        brought = self._brought_tags(member_id)
        tags = self.battle.member(member_id).subject.tags.values()
        self._own_tags[str(member_id)] = tuple(t for t in tags if t not in brought)

    def _brought_tags(self, member_id):
        subject = self.battle.member(member_id).subject
        library = self.project.gameplay_library.states
        active = () if subject.states is None else subject.states.active_states()
        return {
            *(tag for a in active for tag in library.require(a.state_id).contributed_tags),
            *(t for t in subject.tags.values() if t.startswith(self.WEATHER_TAG_PREFIX)),
        }

    # -- coming in -------------------------------------------------------------------------------
    def begin_entries(self):
        """Whoever stands on the stage as the battle opens comes in, the fastest first: traits
        and held items that answer to it do. Once a battle."""
        if not self._entries_due or self.battle is None:
            return False
        self._entries_due = False
        speed = self.rules.initiative_stat or "speed"
        out = [m for m in self.battle.members.values() if self.battle.is_active(m)]
        for member in sorted(out, key=lambda m: -SubjectView(m.subject).value(speed)):
            if self.battle is not None and self.battle.is_active(member):
                self._entered(member.member_id)
        return True

    def health_of(self, member_id):
        return self._knockout_values((str(member_id),)).get(str(member_id))

    def _entered(self, member_id):
        """``member_id`` came onto the stage: what lies on its side meets it, then the answers
        to its coming."""
        battle = self.battle
        if battle is None:
            return
        self._note_faced()
        self._welcome(member_id)
        if battle.is_active(battle.member(member_id)):
            self._react("rpg.battle.entered", member_id, self.opponents_of(member_id))
        self._notice_fallen()

    def _note_faced(self):
        """Who of the player's creatures stands against which foe (experience per foe)."""
        if self.battle is None:
            return
        mine = [p.instance_id for m in self.active_hero_ids() if (p := self.pet_of_member(m))]
        for foe in self.active_enemy_ids():
            self._faced.setdefault(foe, set()).update(mine)

    # -- states ----------------------------------------------------------------------------------
    def _policy(self, state_id):
        return self.battle.battle_states.policies.get(str(state_id))

    def _give_state(self, state_id, source_id, target_id, *, chance=1.0):
        """A state given by a move, a trait, a hazard: applied by the battle's policies, with
        the move it is about and where its giver stood; logged; answered."""
        battle = self.battle
        policy = self._policy(state_id)
        limit = policy.move_limit if policy is not None else ""
        last = self._last_moves.get(str(target_id), "")
        data = {"state": str(state_id), "chance": chance, "source": str(source_id)}
        if limit in ("goes_on", "only_last", "not_last") and not last:
            data.update(applied=False, reason="failed")  # it has used nothing yet
            self._log("state_applied", member_id=str(target_id), data=data)
            return None
        before = self._knockout_values((str(target_id),)).get(str(target_id))
        result = battle.apply_state(state_id, source_id, target_id)
        data.update(applied=result.applied, reason=result.reason)
        if result.applied:
            key = (str(target_id), str(state_id))
            if limit:
                self._state_moves[key] = last
            if policy is not None and policy.source_share:
                self._state_seats[key] = self.place_of(source_id)
        after = self._knockout_values((str(target_id),)).get(str(target_id))
        if after != before:
            data["hp"] = after
        self._log("state_applied", member_id=str(target_id), data=data)
        if result.applied:
            definition = self.project.gameplay_library.states.get(str(state_id))
            tags = (f"state.{state_id}", *getattr(definition, "contributed_tags", ()))
            self._react("rpg.battle.state_applied", target_id, (str(source_id),), tags)
            self._fire_triggers(TriggerEvent.ON_STATE_APPLIED, target_id, source_id)
            self._notice_fallen(source_id)
        return result

    def _goes_on_already(self, state_id, member_id):
        """A state that makes its holder repeat a move is not given anew by that move."""
        policy = self._policy(state_id)
        states = self.battle.member(member_id).subject.states
        return (
            policy is not None
            and policy.move_limit == "goes_on"
            and states is not None
            and states.get(state_id) is not None
        )

    def _state_ran_out(self, member_id, state_id):
        """A state ended by itself: what its policy leaves behind."""
        self._state_moves.pop((str(member_id), str(state_id)), None)
        policy = self._policy(state_id)
        for follows in policy.end_states if policy is not None else ():
            if self.battle.is_active(self.battle.member(member_id)):
                self._give_state(follows, member_id, member_id)

    def _share_tick(self, member_id, state_id, changes, source_id):
        """What a state's tick took goes in part to who stands where its giver stood."""
        policy = self._policy(state_id)
        resource = self.rules.knockout_resource_id
        lost = -float(changes.get(resource, 0.0))
        if policy is None or not policy.source_share or lost <= 0:
            return
        seat = self._state_seats.get((str(member_id), str(state_id)))
        taker = source_id
        if seat is not None:
            places = self.stage_places(seat[0])
            taker = places[seat[1]] if seat[1] < len(places) else None
        member = self.battle.members.get(taker or "")
        if member is None or not self.battle.is_active(member):
            return
        pool = member.subject.resources
        gain = max(1.0, float(int(lost * policy.source_share)))
        pool.set_current(resource, min(pool.maximum(resource), pool.current(resource) + gain))
        self._log("shared", member_id=member.member_id, target_ids=(str(member_id),),
                  data={"amount": gain, "state": str(state_id)})  # fmt: skip

    # -- the moves a state leaves ----------------------------------------------------------------
    def _move_limits(self, member_id):
        """``[(state id, limit, the move it is about)]`` at work on a member."""
        if self.battle is None:
            return ()
        states = self.battle.member(member_id).subject.states
        if states is None or not states.has_active:
            return ()
        found = []
        for active in states.active_states():
            policy = self._policy(active.state_id)
            if policy is None or not policy.move_limit:
                continue
            move = self._state_moves.get((str(member_id), active.state_id), "")
            if policy.move_limit == "not_twice":
                move = self._last_moves.get(str(member_id), "")
            found.append((active.state_id, policy.move_limit, move))
        return tuple(found)

    def forced_move(self, member_id):
        """The move a state makes the member repeat without being asked, or ""."""
        for _state, limit, move in self._move_limits(member_id):
            if limit == "goes_on" and move in self.battle.member(member_id).ability_ids:
                return move
        return ""

    def move_limited_by(self, member_id, ability_id):
        """The states that keep the member from choosing this move of its own now."""
        stops = []
        for state_id, limit, move in self._move_limits(member_id):
            if not move:
                continue
            if (ability_id != move) if limit in ("goes_on", "only_last") else ability_id == move:
                stops.append(state_id)
        return tuple(stops)

    def usable_moves(self, member_id):
        """A member's moves it could choose now: uses left, and no state against them."""
        battle = self.battle
        member = battle.member(member_id)
        forced = self.forced_move(member_id)
        if forced:
            return (forced,)
        record = self.unit_record(member_id)
        return tuple(
            move
            for move in member.ability_ids
            if (record is None or self.pet_uses_left(record, move) != 0)
            and battle.ability_availability(member_id, move).allowed
            and not self.move_limited_by(member_id, move)
        )

    def _note_move(self, member_id, ability_id):
        if ability_id in self.battle.member(member_id).ability_ids:
            self._last_moves[str(member_id)] = str(ability_id)
            self._last_before, self._last_used = self._last_used, str(ability_id)

    def _disobedient(self, member_id, ability_id):
        """What a creature that would not obey does instead: another of its moves, or nothing
        (None); the move itself when it obeys."""
        if self.forced_move(member_id) or not self.disobeys(member_id):
            return ability_id
        others = [m for m in self.usable_moves(member_id) if m != ability_id]
        chosen = self.battle.rng.choice([None, *others])
        self._log("disobeyed", member_id=str(member_id), ability_id=chosen or "",
                  data={"wanted": str(ability_id)})  # fmt: skip
        return chosen

    # -- sides -----------------------------------------------------------------------------------
    def side_states(self, side):
        """What lies on a side now: ``{state id: {"rounds", "layers", "source"}}``."""
        return dict((self._side_states or {}).get(side, {}))

    def _other_side(self, side):
        return "enemies" if side == "heroes" else "heroes"

    def _standing_on(self, side):
        battle = self.battle
        return [m.member_id for m in battle.parties[side].members if battle.is_active(m)]

    def _lay_on_side(self, state_id, source_id, side):
        """A state for a whole side: everyone there has it and whoever comes in later, or it
        waits in layers for those (``enter_states``)."""
        definition = self.project.gameplay_library.states.require(state_id)
        policy = self._policy(state_id)
        laid = self._side_states[side]
        entry = laid.get(state_id)
        data = {"state": state_id, "side": side, "applied": True, "moment": "applied"}
        if entry is not None:
            stacks = definition.stacking == StackingPolicy.STACK
            if not stacks or entry["layers"] >= definition.max_stacks:
                data.update(applied=False, moment="already", layers=entry["layers"])
                self._log("side_state", member_id=str(source_id), data=data)
                return False
            entry["layers"] += 1
        else:
            rounds = definition.duration
            if policy is not None and policy.duration_range:
                rounds = float(self.battle.rng.randint(*policy.duration_range))
            entry = laid[state_id] = {"rounds": rounds, "layers": 1, "source": str(source_id)}
        self._log("side_state", member_id=str(source_id), data={**data, "layers": entry["layers"]})
        if policy is None or not policy.enter_states:
            for member_id in self._standing_on(side):
                self._share_side_state(state_id, entry, member_id)
        return True

    def _share_side_state(self, state_id, entry, member_id):
        """One member's copy of its side's state: it lasts as long as the side has it."""
        subject = self.battle.member(member_id).subject
        policy = self._policy(state_id)
        if subject.states is None or (
            policy is not None and subject.tags.contains_any(policy.immune_target_tags)
        ):
            return
        while (active := subject.states.get(state_id)) is None or active.stacks < entry["layers"]:
            stacks = active.stacks if active is not None else 0
            subject.states.apply(state_id, duration=LASTING, source_id=entry["source"])
            if subject.states.get(state_id).stacks <= stacks:
                return

    def _welcome(self, member_id):
        """What its side has in store for who comes in."""
        side = self.battle.member(member_id).side
        for state_id, entry in list((self._side_states or {}).get(side, {}).items()):
            policy = self._policy(state_id)
            if policy is None or not policy.enter_states:
                self._share_side_state(state_id, entry, member_id)
                continue
            meets = policy.enter_states[min(entry["layers"], len(policy.enter_states)) - 1]
            own = self._policy(meets)
            tags = self.battle.member(member_id).subject.tags
            if own is not None and tags.contains_any(own.immune_target_tags):
                continue  # it flies over it: nothing to tell
            self._give_state(meets, entry["source"], member_id)
            if not self.battle.is_active(self.battle.member(member_id)):
                return

    def _lift_from_side(self, state_id, side, moment, member_id=""):
        if (self._side_states or {}).get(side, {}).pop(state_id, None) is None:
            return False
        for member in self.battle.parties[side].members:
            states = member.subject.states
            if states is not None and states.get(state_id) is not None:
                states.remove(state_id)
        data = {"state": state_id, "side": side, "applied": True, "moment": moment}
        self._log("side_state", member_id=str(member_id), data=data)
        return True

    def _side_states_for(self, entry, actor_id):
        """An ability's ``apply_states`` entry that names a side."""
        side = self.battle.member(actor_id).side
        if not SIDES[entry["to"]]:
            side = self._other_side(side)
        if entry["remove"]:
            self._lift_from_side(entry["state"], side, "removed", actor_id)
        else:
            self._lay_on_side(entry["state"], actor_id, side)

    # -- the end of a turn, of a round -----------------------------------------------------------
    def _turn_settled(self):
        """After every turn each member may answer how things stand (a berry eaten when low)."""
        self._notice_fallen()
        self._note_faced()
        self._ask_everyone("rpg.battle.turn_settled")

    def _ask_everyone(self, trigger):
        if not self._listens(trigger):
            return
        for member in list(self.battle.members.values()):
            if self.battle is not None and self.battle.is_active(member):
                self._react(trigger, member.member_id, (member.member_id,))

    def round_over(self):
        """The end of a round, once: what lies on the sides counts down, effects whose time has
        come happen, traits and held items answer."""
        if self.battle is None or self.mode != "battle":
            return
        index = self.battle.turn_queue.round_index
        if index <= self._round_done:
            return
        self._round_done = index
        self._acted_early, self._early_plans, self._chosen = set(), {}, {}
        for side, laid in (self._side_states or {}).items():
            for state_id, entry in list(laid.items()):
                entry["rounds"] -= 1
                if entry["rounds"] <= 0:
                    self._lift_from_side(state_id, side, "ended")
        waiting, self._later = self._later, []
        for effect in waiting:
            effect["rounds"] -= 1
            if effect["rounds"] > 0:
                self._later.append(effect)
            elif self.battle is not None:
                self._come_due(effect)
        if self.battle is None:
            return
        self._ask_everyone("rpg.battle.round_settled")
        self._notice_fallen()

    def _round_ended(self, _event):
        """A host that plays no round of its own: the next round begins, so this one is over."""
        self.round_over()
        if self.battle is not None and self._round_done and self._weather_done < self._round_done:
            self.weather_round({})

    def _notice_fallen(self, striker_id=None):
        """Answers to a fall, once for each that fell."""
        battle = self.battle
        if battle is None or not self.rules.knockout_resource_id:
            return
        for member in list(battle.members.values()):
            member_id = member.member_id
            down = self._knockout_values((member_id,)).get(member_id, 1.0) <= 0
            if not down:
                self._known_down = {m for m in self._known_down if m != member_id}
            elif member_id not in self._known_down and member_id not in battle.benched:
                self._known_down = {*self._known_down, member_id}
                by = (str(striker_id),) if striker_id and str(striker_id) != member_id else ()
                self._react("rpg.battle.fell", member_id, by)
                if by:
                    self._fire_triggers(TriggerEvent.ON_DEFEAT, striker_id, member_id)

    # -- answers: traits, held items, counters ---------------------------------------------------
    def _listens(self, trigger):
        if self.battle is None:
            return False
        return any(r.trigger == trigger for r in self.battle.reactions.definitions.values())

    def _react(self, trigger, source_id, target_ids=(), tags=()):
        """Ask the project's reactions; each that came is told and leaves its effects."""
        if not self._listens(trigger) or self._chain_depth >= MAX_CHAIN:
            return None
        battle = self.battle
        self._chain_depth += 1
        try:
            chain = battle.resolve_reactions(
                trigger, str(source_id), tuple(str(t) for t in target_ids), tags=tuple(tags)
            )
            results = iter(chain.action_results)
            for request in chain.requests:
                result = next(results, None) if request.ability_id is not None else None
                if self.battle is None:
                    break
                self._tell_reaction(request, result)
        finally:
            self._chain_depth -= 1
        return chain

    def _tell_reaction(self, request, result):
        rule = self.battle.reactions.definitions[request.reaction_id]
        reactor = request.reactor_id
        if rule.message:
            record = self.unit_record(reactor)
            db = self.project.rpg_database
            trait = db.passives.get(record.trait_id) if record is not None else None
            item = db.items.get(record.held_item_id) if record is not None else None
            data = {
                "text": self.reaction_text(rule),
                "trait": self.name_of(trait, "") if trait is not None else "",
                "item": self.name_of(item, "") if item is not None else "",
            }
            self._log("reaction_line", member_id=reactor, data=data)
        if rule.uses_held_item:
            self._use_up_held(reactor)
        if request.ability_id is None:
            return
        if result is not None and not result.execution_result.executed:
            return
        targets = tuple(request.target_ids)
        self._log(
            "action",
            member_id=reactor,
            ability_id=request.ability_id,
            target_ids=targets,
            outcomes=self._action_outcomes(reactor, request.ability_id, targets, None),
            data={"reaction": request.reaction_id, "quiet": bool(rule.message)},
        )
        kept = self.last_outcome_tags, self.last_target_outcomes
        self.last_outcome_tags, self.last_target_outcomes = set(), {}
        try:
            definition = self.battle.ability_runtime.registry.get(request.ability_id)
            self._after_ability(reactor, definition, targets)
        finally:
            self.last_outcome_tags, self.last_target_outcomes = kept

    def reaction_text(self, rule):
        """A reaction's message in the player's language, else as written."""
        key = reaction_word_key(rule.reaction_id)
        return data_text.text_by_key(self.data_lookup, key, rule.message)

    def _member_triggers(self, member_id):
        """The triggers a fighter's passives and gear bring into the battle."""
        member_id = str(member_id)
        if member_id not in self._triggers:
            record = self.unit_record(member_id)
            found = ()
            if record is not None:
                found = [t for p in self.creature_passives(record) for t in p.triggers]
            elif member_id in self.project.rpg_database.actors:
                found = self.resolve_actor_build(member_id).triggers
            unique = {t.trigger_id: t for t in found}
            self._triggers[member_id] = TriggerRuntime(unique.values()) if unique else None
        return self._triggers[member_id]

    def _fire_triggers(self, event, member_id, other_id=None):
        """Run the member's own triggers for ``event``; their effects go to the other one."""
        runtime = self._member_triggers(member_id)
        if runtime is None or self._chain_depth >= MAX_CHAIN:
            return
        mine = self.battle.member(member_id).subject
        other = self.battle.members.get(str(other_id)) if other_id else None
        target = other.subject if other is not None else mine
        fired = runtime.dispatch(event, GameplayConditionContext(mine, target))
        if any(result.fired for result in fired):
            told = other.member_id if other is not None else str(member_id)
            self._log("trigger", member_id=told, data={"by": str(member_id), "event": str(event)})

    # -- what a move brings besides its blow -----------------------------------------------------
    def _move_extras(self, actor_id, definition, targets):
        wanted = (
            definition.held_item, definition.copies, definition.later_ability,
            definition.calls, definition.switches,
        )  # fmt: skip
        if not any(wanted) or self.battle is None:
            return
        missed = self._missed(self.last_outcome_tags) and not self.last_target_outcomes
        landed = [
            t
            for t in targets
            if not missed and not self._missed(self.last_target_outcomes.get(t, ()))
        ]
        if not landed:
            return
        done = []
        if definition.held_item:
            done.append(self._move_item(actor_id, landed[0], definition.held_item))
        if definition.copies:
            done.append(self._copy(actor_id, landed[0], definition))
        if definition.later_ability:
            done.append(self._leave_for_later(actor_id, landed[0], definition))
        if definition.calls:
            done.append(self._call_move(actor_id, landed[0], definition))
        if definition.switches and self.battle is not None:
            done.append(self._change_by_move(actor_id, landed, definition))
        if not any(done) and not self._deals_damage(definition):
            self._log("move_failed", member_id=str(actor_id), ability_id=definition.ability_id)

    @staticmethod
    def _deals_damage(definition):
        return bool(definition.effects or definition.apply_states or definition.commands)

    def _leave_for_later(self, actor_id, target_id, definition):
        place = self.place_of(target_id)
        key = (definition.later_ability, place or str(target_id))
        if any((e["ability"], e["place"] or e["member"]) == key for e in self._later):
            return False
        self._later.append(
            {
                "rounds": max(1, definition.later_rounds) + 1,  # (this round's end is the first)
                "ability": definition.later_ability,
                "actor": str(actor_id),
                "place": place,
                "member": str(target_id),
            }
        )
        return True

    def _come_due(self, effect):
        target = effect["member"]
        if effect["place"] is not None:
            side, index = effect["place"]
            places = self.stage_places(side)
            target = places[index] if index < len(places) else None
        battle = self.battle
        if target is None or not battle.is_active(battle.member(target)):
            return
        self._afar = True
        try:
            self._act_beyond(effect["actor"], effect["ability"], (target,))
        finally:
            self._afar = False

    def _act_beyond(self, actor_id, ability_id, targets, power=1.0):
        """An ability its user did not choose among its moves (called, foreseen): no state, no
        place on the bench and no missing knowledge stops it."""
        battle = self.battle
        definition = battle.ability_runtime.registry.get(ability_id)
        if definition is None or not targets:
            return ()
        granted, ignoring, forced = (
            battle.granted_abilities, battle.ignoring_states, self._forced_cast,
        )  # fmt: skip
        battle.granted_abilities = {*granted, (str(actor_id), str(ability_id))}
        battle.ignoring_states = self._forced_cast = True
        offensive = self.ability_offensive(ability_id)
        try:
            results = self._repeat_action(actor_id, ability_id, targets, offensive, 1, power=power)
            if self.battle is not None and any(getattr(r, "success", True) for r in results):
                self._after_ability(actor_id, definition, targets)
        finally:
            battle.granted_abilities, battle.ignoring_states = granted, ignoring
            self._forced_cast = forced
        return results

    def _call_move(self, actor_id, target_id, definition):
        """The ability becomes another one, picked now."""
        registry = self.battle.ability_runtime.registry
        source = definition.calls
        mine = self.battle.member(actor_id)
        if source == "own_moves":
            pool = mine.ability_ids
        elif source == "party_moves":
            waiting = self.bench_ids(mine.side)
            pool = [a for m in waiting for a in self.battle.member(m).ability_ids]
        elif source == "target_last":
            others = [t for t in (target_id, *self.opponents_of(actor_id)) if t != str(actor_id)]
            pool = [self._last_moves[t] for t in others[:1] if t in self._last_moves]
        elif source == "last_used":
            pool = [self._last_before] if self._last_before else []
        else:
            pool = [
                ability_id
                for species in self.project.rpg_database.pet_species.values()
                for ability_id in (*(m.ability_id for m in species.learnset), *species.teachable)
            ]
        refused = set(definition.calls_except)
        usable = sorted(
            {
                a
                for a in pool
                if (other := registry.get(a)) is not None
                and not other.calls
                and a != definition.ability_id
                and not refused.intersection(other.tags)
            }
        )
        if not usable or self._chain_depth >= MAX_CHAIN:
            return False
        called = self.battle.rng.choice(usable)
        targets, _settled = self.aim(actor_id, called)
        if not targets:
            return False
        self._chain_depth += 1
        try:
            self._act_beyond(actor_id, called, targets)
        finally:
            self._chain_depth -= 1
        return True

    # -- copies ----------------------------------------------------------------------------------
    def _copy(self, actor_id, target_id, definition):
        if definition.copies == "form":
            return self._copy_form(actor_id, target_id)
        move = self._last_moves.get(str(target_id), "")
        member = self.battle.member(actor_id)
        if (
            not move
            or move in member.ability_ids
            or definition.ability_id not in (member.ability_ids)
        ):
            return False
        record = self.unit_record(actor_id)
        moves = [move if a == definition.ability_id else a for a in member.ability_ids]
        if definition.copies == "move":
            self._own_moves.setdefault(str(actor_id), tuple(member.ability_ids))
        elif record is not None:
            known = list(record.moves) or list(self.pet_moves(record))
            record.moves = [move if a == definition.ability_id else a for a in known]
        self.battle.set_member_abilities(actor_id, moves)
        self._log("copied", member_id=str(actor_id), ability_id=move, data={"what": "move"})
        return True

    def _copy_form(self, actor_id, target_id):
        """Its user takes the target's shape: species, stats (its own health), properties,
        counters and moves."""
        mine, other = (self.battle.member(m) for m in (actor_id, target_id))
        record, theirs = self.unit_record(actor_id), self.unit_record(target_id)
        if theirs is None or record is None or actor_id == target_id or actor_id in self._copied:
            return False
        subject = mine.subject
        keep = {"level", *subject.resources.names()}
        self._copied[str(actor_id)] = {
            "species": self.shape_of(target_id),
            "stats": {name: subject.stats.get(name) for name in subject.stats.names()},
        }
        self._own_moves.setdefault(str(actor_id), tuple(mine.ability_ids))
        for name in other.subject.stats.names():
            if name not in keep and subject.stats.contains(name):
                subject.stats.set(name, other.subject.stats.get(name))
        own, its = (self._own_tags.get(str(m), ()) for m in (actor_id, target_id))
        personal = ("held.", "gender.", "variant", "outsider")  # (these stay its own)
        self._be_tagged(
            actor_id,
            [t for t in own if t.startswith(personal)]
            + [t for t in its if not t.startswith(personal)],
        )
        for name in self.rules.battle_counters or {}:
            if subject.resources.contains(name) and other.subject.resources.contains(name):
                subject.resources.set_current(name, other.subject.resources.current(name))
        self.battle.set_member_abilities(actor_id, other.ability_ids)
        data = {"what": "form", "species": self._copied[str(actor_id)]["species"]}
        self._log("copied", member_id=str(actor_id), target_ids=(str(target_id),), data=data)
        return True

    def shape_of(self, member_id):
        """The species a creature looks like now (its own, or the one it took the form of)."""
        copied = self._copied.get(str(member_id))
        if copied is not None:
            return copied["species"]
        record = self.unit_record(member_id)
        return record.species_id if record is not None else ""

    def _be_tagged(self, member_id, wanted):
        """Give a member exactly ``wanted`` tags, besides those its states and the weather
        bring."""
        subject = self.battle.member(member_id).subject
        for tag in set(subject.tags.values()) - set(wanted) - self._brought_tags(member_id):
            subject.tags.remove(tag)
        for tag in wanted:
            subject.tags.add(tag)

    def _be_itself(self, member_id):
        """Back to its own form, moves and properties (it left the stage, the battle ended)."""
        member_id = str(member_id)
        copied = self._copied.pop(member_id, None)
        if copied is not None:
            stats = self.battle.member(member_id).subject.stats
            for name, value in copied["stats"].items():
                stats.set(name, value)
        moves = self._own_moves.pop(member_id, None)
        if moves is not None:
            self.battle.set_member_abilities(member_id, moves)
            record = self.unit_record(member_id)
            if record is not None:
                for ability_id in [a for a in record.pp if a not in moves]:
                    del record.pp[ability_id]
        if member_id in self._own_tags and self.unit_record(member_id) is not None:
            self._be_tagged(member_id, self._own_tags[member_id])

    # -- held items ------------------------------------------------------------------------------
    def _move_item(self, actor_id, target_id, what):
        mine, theirs = self.unit_record(actor_id), self.unit_record(target_id)
        if mine is None or theirs is None or mine is theirs:
            return False
        if self.battle.member(target_id).subject.tags.contains(KEEPS_ITEM):
            return False
        had, gets = mine.held_item_id, theirs.held_item_id
        if what == "swap":
            if not (had or gets):
                return False
            self._hold(actor_id, gets)
            self._hold(target_id, had)
        else:
            if not gets or (what == "take" and had):
                return False
            if what == "remove" and self.pet_of_member(target_id) is not None:
                self._items_back.setdefault(theirs.instance_id, gets)
            self._hold(target_id, "")
            if what == "take":
                self._hold(actor_id, gets)
        data = {"what": what, "item": gets, "gave": had if what == "swap" else ""}
        self._log("held_item", member_id=str(actor_id), target_ids=(str(target_id),), data=data)
        return True

    def _use_up_held(self, member_id):
        if (record := self.unit_record(member_id)) is not None and record.held_item_id:
            self._hold(member_id, "")

    def _hold(self, member_id, item_id):
        """A creature in the battle holds ``item_id`` now ("" = nothing): what the old one gave
        goes, what the new one gives comes."""
        record = self.unit_record(member_id)
        subject = self.battle.member(member_id).subject
        species = self.pet_species(record)

        def dressed():
            bare = self._creature_subject(record, species)
            self._dress_creature(bare, record)
            return bare

        before = dressed()
        record.held_item_id = str(item_id or "")
        after = dressed()
        for name in after.stats.names():
            delta = after.stats.get(name) - before.stats.get(name)
            if delta and subject.stats.contains(name):
                subject.stats.add(name, delta)
        old, new = set(before.tags.values()), set(after.tags.values())
        for tag in old - new:
            if subject.tags.contains(tag):
                subject.tags.remove(tag)
        for tag in new - old:
            subject.tags.add(tag)
        own = set(self._own_tags.get(str(member_id), ()))
        self._own_tags[str(member_id)] = tuple((own - (old - new)) | (new - old))
        self._triggers.pop(str(member_id), None)

    def _settle_moves(self):
        """The battle is over: forms, moves and items knocked away go back."""
        for member_id in {*self._copied, *self._own_moves}:
            if self.battle is not None and member_id in self.battle.members:
                self._be_itself(member_id)
        for pet in self.save.rpg_state.pets:
            item_id = self._items_back.pop(pet.instance_id, "")
            if item_id and not pet.held_item_id:
                pet.held_item_id = item_id

    # -- changes of creature ---------------------------------------------------------------------
    def _change_by_move(self, actor_id, landed, definition):
        if definition.switches == "user":
            side = self.battle.member(actor_id).side
            waiting = self.bench_ids(side)
            if not waiting or actor_id not in self.stage_ids(side):
                return False
            keeps = definition.switch_keeps
            if side == "heroes" and self.asks_switch and not self.is_guest(actor_id):
                self.pending_switch = (str(actor_id), keeps)
                return True
            self._bring_in_by_move(actor_id, self.battle.rng.choice(waiting), keeps)
            return True
        for target_id in landed:
            if not self.battle.is_active(self.battle.member(target_id)):
                continue
            side = self.battle.member(target_id).side
            waiting = self.bench_ids(side) if target_id in self.stage_ids(side) else ()
            if waiting:
                chosen = self.battle.rng.choice(waiting)
                self._bring_in_by_move(target_id, chosen, definition.switch_keeps, True)
                return True
            if not self.trained_foes() and len(self._standing_on(side)) == 1:
                self._log("driven_off", member_id=target_id)
                self.leave_battle("driven_off")
                return True
        return False

    def finish_switch_by_move(self, in_member_id):
        """The player picked who comes in for the creature whose move sent it back."""
        if self.pending_switch is None:
            raise GameSessionError("no creature is being called back by a move")
        (out_member, keeps), self.pending_switch = self.pending_switch, None
        self._bring_in_by_move(out_member, in_member_id, keeps)

    def _bring_in_by_move(self, out_member, in_member, keeps, dragged=False):
        leaving = self.battle.member(out_member).subject
        counters, states = {}, []
        if keeps:
            names = self.rules.battle_counters or {}
            counters = {
                n: leaving.resources.current(n) for n in names if leaving.resources.contains(n)
            }
            side = self.side_states(self.battle.member(out_member).side)
            states = [
                (a.state_id, a.remaining, a.source_id)
                for a in (() if leaving.states is None else leaving.states.active_states())
                if a.state_id not in side
                and (policy := self._policy(a.state_id)) is not None
                and policy.battle_only
                and not policy.move_limit
            ]
            seats = {s: self._state_seats.get((str(out_member), s)) for s, *_rest in states}
        self.switch_pet(out_member, in_member, by_move=True, settle=False)
        self.battle_log[-1].data.update(counters=counters, dragged=dragged)
        coming = self.battle.member(in_member).subject
        for name, value in counters.items():
            if coming.resources.contains(name):
                coming.resources.set_current(name, value)
        for state_id, remaining, source_id in states:
            coming.states.apply(state_id, duration=remaining, source_id=source_id)
            if seats[state_id] is not None:
                self._state_seats[(str(in_member), state_id)] = seats[state_id]
        self._entered(in_member)

    # -- a blow at one who leaves ----------------------------------------------------------------
    def strike_leaving(self, leaver_id):
        """Before a creature is called back: an opponent whose move of this round
        ``strikes_leaving`` uses it now. Returns whether the leaver still stands."""
        battle = self.battle
        registry = battle.ability_runtime.registry

        def strength(ability_id):
            return getattr(registry.get(ability_id), "strikes_leaving", 0.0) if ability_id else 0.0

        for member_id in self.opponents_of(leaver_id):
            if member_id in self._acted_early or self.unit_record(member_id) is None:
                continue
            moves = battle.member(member_id).ability_ids
            if not any(strength(a) for a in moves):
                continue
            if not self.game_plays(member_id):
                move = self._chosen.get(member_id)
            elif member_id in self._planned:
                move = self._planned[member_id]
            else:  # it picks its move of the round now and keeps it
                plan = self._early_plans.setdefault(member_id, self._game_move(member_id))
                move = plan[0]
            subject = battle.member(member_id).subject
            if not strength(move) or not battle.battle_states.turn_availability(subject).allowed:
                continue
            if move not in self.usable_moves(member_id):
                continue
            self._acted_early = {*self._acted_early, member_id}
            self._note_move(member_id, move)
            self.spend_pet_use(self.unit_record(member_id), move)
            self._act_beyond(member_id, move, (str(leaver_id),), power=strength(move))
            if not battle.is_active(battle.member(leaver_id)):
                break
        return battle.is_active(battle.member(leaver_id))

    # -- numbers written in a move's commands ----------------------------------------------------
    def _command_value(self, text, actor_id, target_id):
        """A command's value written ``=expression``: a number from its user and target."""
        mine = self.battle.member(actor_id).subject
        other = self.battle.members.get(str(target_id)) if target_id else None
        other = other.subject if other is not None else mine
        names = {
            "source": SubjectView(mine, _effective_stats(mine)),
            "target": SubjectView(other, _effective_stats(other)),
        }
        value = evaluate(text[1:], names, self.battle.rng)
        return int(value) if value == int(value) else value

    # -- a foe that runs -------------------------------------------------------------------------
    def _foe_flees(self, member_id):
        """The encounter's ``foe_flee``: the chance, on its turn, that a wild foe is gone."""
        encounter = self.project.rpg_database.encounters.get(self.encounter_id or "")
        text = getattr(encounter, "foe_flee", "")
        if not text or self.trained_foes() or self.held_on_stage(member_id):
            return False
        mine = self.battle.member(member_id).subject
        facing = self.opponents_of(member_id)
        other = self.battle.member(facing[0]).subject if facing else mine
        names = {
            "source": SubjectView(mine, _effective_stats(mine)),
            "target": SubjectView(other, _effective_stats(other)),
            "rounds": float(self.battle_round()),
        }
        if self.battle.rng.random() >= evaluate(text, names, self.battle.rng):
            return False
        self._log("foe_fled", member_id=str(member_id))
        if len(self.active_enemy_ids()) == 1 and not self.bench_ids("enemies"):
            self.leave_battle("foe_fled")
        else:
            self._captured.add(str(member_id))  # gone: neither beaten nor worth anything
            self.battle.remove_combatant(member_id, state_id="escaped", reason="fled")
        return True


__all__ = ["MoveEffectsMixin"]
