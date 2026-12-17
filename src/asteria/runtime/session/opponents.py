"""Creatures side by side on the stage: their places, the guests of an encounter, who a move is
aimed at, and what trained foes do besides their moves (a change of creature, an item)."""

from __future__ import annotations

from asteria.gameplay.abilities import _clone_subject
from asteria.gameplay.effects import apply_effect
from asteria.rpg.battle.move_choice import choose_aimed_move, move_rules_of
from asteria.rpg.battle.opponent_choice import choose_switch, switch_rules_of
from asteria.rpg.battle.targeting import TargetSelectionMode
from asteria.rpg.enemies.encounter_parts import encounter_word_key
from asteria.runtime.session.ability_use import cure_states, self_context

GUEST_MEMBER_PREFIX = "guest:"
SWITCH_PRIORITY, ITEM_PRIORITY = 1000, 900  # before any move, as the player's own


class OpponentsMixin:
    """The stage's places, guests, aims, and the foes' changes and items."""

    # defaults until a battle sets them (code may read them first)
    _side_slots = None
    _places = None
    _planned_targets = None
    _foe_plans = None
    _foe_items_left = None
    _switches_made = 0
    _came_in = None
    _guest_places = 0  # how many guests fight at once
    _hold_refill = False  # (hold_stage)

    def _begin_stage(self, encounter, hero_slots, foe_slots):
        """A battle starts: everything about its stage from the beginning."""
        self._side_slots = {"heroes": int(hero_slots), "enemies": int(foe_slots)}
        self._places = {"heroes": [], "enemies": []}
        self._planned, self._planned_targets, self._foe_plans = {}, {}, {}
        self._foe_items_left = [item.count for item in encounter.foe_items]
        self._switches_made, self._came_in = 0, {}
        self._hold_refill = False

    # -- places ----------------------------------------------------------------------------------
    def side_slots(self, side="heroes"):
        """How many of the player's own creatures (or of the foes) stand on the stage at once
        in this battle (0: all of them); a guest has a place besides these."""
        slots = (self._side_slots or {}).get(side)
        if slots is None:
            rules = self.pet_rules
            return rules.battle_slots if rules is not None else 0
        return slots

    def stage_places(self, side):
        """The side's places on the stage in order, each a member id or None (empty). Whoever
        comes in takes the first empty place; a change takes over the place."""
        places = (self._places or {}).get(side)
        if places is None or self.battle is None:
            return ()
        standing = [*self.stage_ids(side)]
        if side == "heroes":
            standing += [m for m in self.active_hero_ids() if self.is_guest(m)]
        places[:] = [m if m in standing else None for m in places]
        for member_id in standing:
            if member_id in places:
                continue
            if None in places:
                places[places.index(None)] = member_id
            else:
                places.append(member_id)
        return tuple(places)

    def place_of(self, member_id):
        """``(side, place)`` of a member on the stage, or None."""
        for side in ("heroes", "enemies"):
            places = self.stage_places(side)
            if member_id in places:
                return side, places.index(member_id)
        return None

    def _take_place(self, side, out_member, in_member):
        places = (self._places or {}).get(side)
        if places and out_member in places:
            places[places.index(out_member)] = in_member

    # -- words -----------------------------------------------------------------------------------
    def encounter_word(self, text, *where, encounter_id=None):
        """One of the encounter's own words in the player's language (``encounter_words`` lists
        them with their keys), else as written."""
        lookup = self.data_lookup
        if lookup is None or not text:
            return text
        return lookup(encounter_word_key(encounter_id or self.encounter_id or "", *where)) or text

    def _own_name(self, member, encounter, guest):
        """The nickname ``encounter`` gives one of its creatures, in the player's language (its
        battle has not begun yet)."""
        word, members = ("guest", encounter.guests) if guest else ("member", encounter.members)
        number = next((n for n, listed in enumerate(members, 1) if listed is member), 0)
        return self.encounter_word(
            member.nickname, f"{word}{number}", "nickname", encounter_id=encounter.encounter_id
        )

    # -- guests ----------------------------------------------------------------------------------
    def is_guest(self, member_id):
        """A creature the encounter brought to fight beside the player, played by the game."""
        return str(member_id).startswith(GUEST_MEMBER_PREFIX)

    def _guest_units(self, encounter, rng):
        """The encounter's guests as units of the player's side: ``(units, reserve ids)``."""
        units, reserve, serial = [], [], 0
        for guest in encounter.guests:
            for _ in range(guest.count):
                serial += 1
                unit = self._species_foe_unit(guest, serial, rng, encounter, guest=True)
                units.append(unit)
                if guest.reserve:
                    reserve.append(unit.member_id)
        return tuple(units), tuple(reserve)

    def refill_guests(self):
        """A guest fell: the next of the guests waiting comes in. Returns who came in."""
        battle = self.battle
        sent = []
        guests = [m.member_id for m in battle.parties["heroes"].members
                  if self.is_guest(m.member_id)]  # fmt: skip
        waiting = [m for m in guests if m in battle.benched and battle.standing(battle.member(m))]
        out = [m for m in guests if battle.is_active(battle.member(m))]
        while waiting and len(out) < self._guest_places:
            member_id = waiting.pop(0)
            battle.send_in(member_id)
            self._note_came_in(member_id)
            self._log("sent_in", member_id=member_id, data={"side": "heroes", "guest": True})
            out.append(member_id)
            sent.append(member_id)
        return tuple(sent)

    def hold_stage(self, held=True):
        """The host says when the next creatures come in (``bring_in``, at a round's end)
        instead of the moment a place empties."""
        self._hold_refill = bool(held)

    def bring_in(self):
        """Fill the places the game fills by itself - the foes' and the guests'. Returns who
        came in."""
        held, self._hold_refill = self._hold_refill, False
        try:
            return (*self._refill_slots("enemies"), *self.refill_guests())
        finally:
            self._hold_refill = held

    def game_plays(self, member_id):
        """Whether the game plays this member: every foe, and the player's guests."""
        return self.battle.member(member_id).side == "enemies" or self.is_guest(member_id)

    def opponents_of(self, member_id):
        """The members standing against ``member_id`` now."""
        if self.battle.member(member_id).side == "heroes":
            return self.active_enemy_ids()
        return self.active_hero_ids()

    # -- rounds ----------------------------------------------------------------------------------
    def _note_came_in(self, member_id):
        if self._came_in is not None:
            self._came_in[str(member_id)] = self.battle_round()

    # -- who a move lands on ---------------------------------------------------------------------
    def target_choices(self, member_id, ability_id):
        """Whom the player may aim the move at: the candidates when the move lets its user pick
        and there are several, else empty (it needs no choosing)."""
        definition = self.battle.targeting.definition_for(ability_id)
        if definition is None or definition.selection_mode is not TargetSelectionMode.MANUAL:
            return ()
        if definition.maximum_targets > 1:
            return ()
        found = self.battle.targeting.candidates(member_id, ability_id)
        ordered = [m for side in ("enemies", "heroes") for m in self.stage_places(side)
                   if m in found]  # fmt: skip
        return tuple(ordered) if len(ordered) > 1 else ()

    def aim(self, member_id, ability_id, wanted=None):
        """The targets of a move as its user's turn comes. ``wanted``: the ``(side, place)`` it
        was aimed at - whoever stands there now, and when nobody does, the next one of that
        side. Returns ``(targets, settled)``; settled: they are final (dice already rolled)."""
        definition = self.battle.targeting.definition_for(ability_id)
        if definition is None or definition.selection_mode is TargetSelectionMode.MANUAL:
            found = self.battle.targeting.candidates(member_id, ability_id)
            if definition is not None and definition.maximum_targets > 1:
                return tuple(found[: definition.maximum_targets]), False
            if wanted is not None:
                side, place = wanted
                places = self.stage_places(side)
                ordered = [*places[place : place + 1], *places]
                for target_id in ordered:
                    if target_id is not None and target_id in found:
                        return (target_id,), False
            return self.default_targets(member_id, ability_id), False
        if definition.selection_mode is TargetSelectionMode.ALL:
            return self.battle.targeting.candidates(member_id, ability_id), False
        chosen = self.battle.targeting.resolve(member_id, ability_id, (), rng=self.battle.rng)
        return chosen.selected_ids, True

    # -- what the game's creatures do ------------------------------------------------------------
    def _game_move(self, member_id):
        """``(move, (side, place) or None)`` the game picks for one of its creatures."""
        opponents = self.opponents_of(member_id)
        friends = [
            m
            for m in self.battle.members.values()
            if self.battle.is_active(m) and self.unit_record(m.member_id) is not None
        ]
        if len(friends) <= 2 and len(opponents) < 2:  # one on one: as it always was
            return self._creature_move(member_id), None
        record = self.foe_record(member_id)
        usable = [
            a
            for a in self.battle.member(member_id).ability_ids
            if record is None or self.pet_uses_left(record, a) != 0
        ]
        rules = move_rules_of(self._encounter_tags())
        ability_id, target = choose_aimed_move(self, member_id, usable, opponents, rules)
        return ability_id, (self.place_of(target) if target is not None else None)

    def _plan_besides_moves(self, member_ids):
        """The foes that do something else this round: ``{member id: priority}``; what it is
        waits in ``_foe_plans`` for their turn."""
        self._foe_plans = {}
        priorities = {}
        tags = self._encounter_tags()
        rules = switch_rules_of(tags)
        taken = set()
        promised = [0] * len(self._foe_items_left or ())
        for member_id in member_ids:
            if self.is_guest(member_id):
                continue
            waiting = [m for m in self.bench_ids("enemies") if m not in taken]
            if (rules[0] or rules[1]) and waiting and self._may_change(member_id, rules, taken):
                chosen = choose_switch(
                    self, member_id, waiting, self.opponents_of(member_id), rules
                )
                if chosen is not None:
                    taken.add(chosen)
                    self._foe_plans[member_id] = ("switch", chosen)
                    priorities[member_id] = SWITCH_PRIORITY
                    continue
            index = self._item_wanted(member_id, promised)
            if index is not None:
                promised[index] += 1
                self._foe_plans[member_id] = ("item", index)
                priorities[member_id] = ITEM_PRIORITY
        return priorities

    def _may_change(self, member_id, rules, taken):
        if self._switches_made + len(taken) >= rules[2] or self.held_on_stage(member_id):
            return False
        return self.battle_round() > (self._came_in or {}).get(member_id, 1)

    def _item_wanted(self, member_id, promised):
        """Which of the encounter's items this foe would use on itself now (its index)."""
        encounter = self.project.rpg_database.encounters.get(self.encounter_id or "")
        left = self._foe_items_left or ()
        for index, entry in enumerate(getattr(encounter, "foe_items", ()) or ()):
            if index >= len(left) or left[index] - promised[index] < 1:
                continue
            if not self._item_fits(member_id, entry):
                continue
            if entry.chance < 1.0 and self.battle.rng.random() >= entry.chance:
                continue
            return index
        return None

    def _item_fits(self, member_id, entry):
        item = self.project.rpg_database.items.get(entry.item_id)
        resource = self.rules.knockout_resource_id
        if item is None or not resource:
            return False
        subject = _clone_subject(self.battle.member(member_id).subject)
        pool = subject.resources
        if not pool.contains(resource) or pool.current(resource) <= 0:
            return False
        low = entry.below > 0 and pool.current(resource) <= entry.below * pool.maximum(resource)
        if item.battle_ability:  # its ability says what it does
            return low or (entry.ailing and self._ability_cures(item.battle_ability, subject))
        before = {name: pool.current(name) for name in pool.names()}
        cured = cure_states(subject, item)
        if entry.ailing and cured:
            return True
        if not low:
            return False
        for effect in item.use_effects:
            apply_effect(effect, subject.stats, pool, subject.tags,
                         formula_context=self_context(subject))  # fmt: skip
        return bool(cured) or any(pool.current(name) > value for name, value in before.items())

    def _ability_cures(self, ability_id, subject):
        """Whether an item's ability takes away a state ``subject`` has."""
        definition = self.battle.ability_runtime.registry.get(ability_id)
        states = subject.states
        return states is not None and any(
            entry.get("remove") and states.get(entry["state"]) is not None
            for entry in getattr(definition, "apply_states", ()) or ()
        )

    def _do_besides_move(self, member_id):
        """Carry out what the foe planned besides a move; False when it can no longer be done
        (then it uses a move)."""
        plan = (self._foe_plans or {}).pop(str(member_id), None)
        if plan is None:
            return False
        kind, what = plan
        if kind == "switch":
            if what not in self.bench_ids("enemies") or self.held_on_stage(member_id):
                return False
            self.switch_pet(member_id, what)
            self._switches_made += 1
            return True
        encounter = self.project.rpg_database.encounters.get(self.encounter_id or "")
        entry = encounter.foe_items[what]
        if self._foe_items_left[what] < 1 or not self._item_fits(member_id, entry):
            return False
        self._foe_items_left[what] -= 1
        self._log("foe_item", member_id=str(member_id), data={"item": entry.item_id})
        health = self._health(member_id)
        before = health.current if health is not None else 0.0  # (an effect swaps the value)
        states = self.battle.member(member_id).subject.states
        had = {a.state_id for a in states.active_states()} if states is not None else set()
        targets = (member_id,)
        if self.project.rpg_database.items[entry.item_id].battle_ability:
            targets = None  # its ability says whom it is for
        self.use_battle_item(member_id, entry.item_id, targets, from_bag=False)
        health = self._health(member_id)
        now = {a.state_id for a in states.active_states()} if states is not None else set()
        self._log(
            "foe_item_done",
            member_id=str(member_id),
            data={
                "healed": health is not None and health.current > before,
                "cured": tuple(sorted(had - now)),
            },
        )
        return True


__all__ = ["GUEST_MEMBER_PREFIX", "OpponentsMixin"]
