"""The start menu's bag: pockets, using, giving and teaching items."""

from __future__ import annotations

from asteria.runtime.creature.battle_style import _owned_item_ids
from asteria.runtime.creature.menu_style import _me, taught_ability
from asteria.runtime.session.ability_use import cured_states

NOT_HELD = "not_held"  # the property of an item no creature may hold (a key item)


class CreatureMenuBagMixin:
    """The start menu's bag: pockets, using, giving and teaching items."""

    # -- the bag -----------------------------------------------------------------------------
    def pockets(self):
        pockets = (self.menu.get("bag") or {}).get("pockets")
        if pockets:
            return list(pockets)
        return [
            {"name": self.tr("creature.pocket.items", "ITEMS"), "picture": "items", "tag": ""},
            {
                "name": self.tr("creature.pocket.balls", "BALLS"),
                "picture": "balls",
                "tag": "capture",
            },  # fmt: skip
        ]

    def pocket_items(self, index=None):
        """``[(item_id, count)]`` in a pocket: the items carrying its tag; the first pocket
        has the items no pocket tags; ``capture`` holds every capture rule's items."""
        pockets = self.pockets()
        index = self.pocket if index is None else index
        db = self.game.project.rpg_database
        inventory = self.game.save.rpg_state.inventory
        balls = set()
        for rule in db.capture_rules.values():
            balls |= set(rule.capture_items())
        tags = [p.get("tag", "") for p in pockets]

        def pocket_of(item_id):
            item = db.items[item_id]
            for n, tag in enumerate(tags):
                if tag and tag != "capture" and tag in item.tags:
                    return n
            if item_id in balls and "capture" in tags:
                return tags.index("capture")
            return 0

        return [
            (item_id, inventory.count(item_id))
            for item_id in _owned_item_ids(inventory, db.items)
            if inventory.count(item_id) > 0 and pocket_of(item_id) == index
        ]

    def _input_bag(self):
        pockets = self.pockets()
        items = self.pocket_items()
        count = len(items) + 1  # + CLOSE BAG
        if self._pressed("move_left"):
            self.pocket, self.list_cursor, self.bag_scroll = (self.pocket - 1) % len(pockets), 0, 0
        if self._pressed("move_right"):
            self.pocket, self.list_cursor, self.bag_scroll = (self.pocket + 1) % len(pockets), 0, 0
        if self._pressed("move_up"):
            self.list_cursor = max(0, self.list_cursor - 1)
        if self._pressed("move_down"):
            self.list_cursor = min(count - 1, self.list_cursor + 1)
        self.bag_scroll = min(self.bag_scroll, self.list_cursor)
        self.bag_scroll = max(self.bag_scroll, self.list_cursor + 1 - self.BAG_ROWS)
        if self._pressed("cancel") or (self._pressed("confirm") and self.list_cursor >= count - 1):
            if self.giving_to is not None:  # nothing chosen for it: back to the party
                self._given("")
            else:
                self._back()
        elif self._pressed("confirm"):
            if self.giving_to is not None:
                self._given(items[self.list_cursor][0])
                return
            self.phase, self.action_cursor, self.note = "bag_action", 0, ""

    def holds_items(self):
        """Whether creatures can be given items to hold here (``party.hold_items``)."""
        return bool((self.menu.get("party") or {}).get("hold_items", True))

    def _given(self, item_id):
        """The bag was opened from the party to pick what ``giving_to`` is to hold."""
        pets, at = self._party(), self.giving_to
        self.giving_to, self.phase, self.list_cursor = None, "party", at
        self.party_note = self.tr("creature.choose", "Choose a creature.")
        if item_id and at < len(pets):
            self.party_note = self._give(pets[at], item_id)

    def _give(self, pet, item_id):
        """``pet`` takes an item to hold; returns the line that tells of it."""
        items = self.game.project.rpg_database.items
        item = items[item_id]
        name, what = self.game.pet_display(pet), self.game.name_of(item, item_id)
        if pet.is_egg:
            return self.tr("pets.egg_holds_nothing", "An egg can't hold an item")
        if NOT_HELD in item.tags:
            return self.tr("creature.menu.not_held", "The {item} can't be held.", item=what)
        before = self.game.give_held_item(pet.instance_id, item_id)
        if before:
            return self.tr(
                "creature.menu.swapped_item",
                "{name} now holds the {item}, the {before} went back.",
                name=name,
                item=what,
                before=self.game.name_of(items.get(before), before),
            )
        return self.tr("creature.menu.gave_item", "{name} now holds the {item}.", name=name,
                       item=what)  # fmt: skip

    def bag_actions(self):
        give = (("give", self.tr("creature.menu.give", "GIVE")),) if self.holds_items() else ()
        return (
            ("use", self.tr("creature.menu.use", "USE")),
            *give,
            ("toss", self.tr("creature.menu.toss", "TOSS")),
            ("cancel", self.tr("creature.cancel", "CANCEL")),
        )

    def _input_bag_action(self):
        rows = self.bag_actions()
        if self.note:  # a line is shown: a key shows its next lines, then closes it
            if self._pressed("confirm") or self._pressed("cancel"):
                lines = self.wrap(self.note, 208)
                if len(lines) > 2:
                    self.note = "\n".join(lines[2:])
                else:
                    self.note, self.phase = "", "bag"
            return
        if self._pressed("move_up"):
            self.action_cursor = (self.action_cursor - 1) % len(rows)
        if self._pressed("move_down"):
            self.action_cursor = (self.action_cursor + 1) % len(rows)
        if self._pressed("cancel"):
            self.phase = "bag"
            return
        if not self._pressed("confirm"):
            return
        choice = rows[self.action_cursor][0]
        items = self.pocket_items()
        item_id = items[self.list_cursor][0] if self.list_cursor < len(items) else ""
        item = self.game.project.rpg_database.items.get(item_id) if item_id else None
        program = dict((self.menu.get("bag") or {}).get("use_programs") or {}).get(item_id)
        if choice == "use" and program:  # the field does what it does (REPEL, a bike...)
            self.done = True
            self.game.events.start(str(program))
            return
        if choice == "use" and item is not None and taught_ability(item):
            # party_menu.c: "Booted up a TM." / "It contained ..." / "Teach ... ?" YES / NO
            move = self._move_name(taught_ability(item))
            self.phase, self.target_item, self.list_cursor_saved = (
                "bag_teach",
                item_id,
                (self.list_cursor),
            )
            self.teach_lines = [
                self.tr("creature.menu.tm_booted", "Booted up a TM."),
                self.tr("creature.menu.tm_contained", "It contained\n{move}.", move=move),
            ]
            self.note, self.action_cursor = self.teach_lines.pop(0), 0
        elif choice == "use" and item is not None and self._usable_on_pets(item):
            self.phase, self.target_item, self.list_cursor_saved = (
                "bag_target",
                item_id,
                (self.list_cursor),
            )
            self.list_cursor = 0
            self.party_note = self.tr("creature.menu.use_on_which", "Use on which creature?")
        elif choice == "use":
            self.note = self.game.expand_message(
                (self.menu.get("bag") or {}).get("cant_use")
                or self.tr("creature.menu.cant_use", "This can't be used now."),
                plain=True,
            )
        elif choice == "give" and item_id:
            self.phase, self.target_item, self.list_cursor_saved = (
                "bag_target",
                item_id,
                self.list_cursor,
            )
            self.list_cursor, self.giving = 0, True
            self.party_note = self.tr("creature.menu.give_to_which", "Give to which creature?")
        elif choice == "toss" and item_id:
            self.game.save.rpg_state.inventory.remove(item_id, 1)
            name = self.game.name_of(self.game.project.rpg_database.items[item_id], item_id)
            self.note = self.tr("creature.menu.tossed", "Threw away 1 {item}.", item=name)
            self.list_cursor = min(self.list_cursor, max(0, len(self.pocket_items()) - 1))
        else:
            self.phase = "bag"

    def _move_name(self, ability_id):
        ability = self.game.project.gameplay_library.abilities.get(ability_id)
        return self.game.name_of(ability, ability_id) if ability is not None else ability_id

    def _input_bag_teach(self):
        """The TM's lines, then YES / NO; YES chooses the creature to teach."""
        item = self.game.project.rpg_database.items.get(self.target_item)
        move = self._move_name(taught_ability(item)) if item is not None else ""
        if self.note:
            if self._pressed("confirm") or self._pressed("cancel"):
                if self.teach_lines:
                    self.note = self.teach_lines.pop(0)
                else:
                    self.note = ""
                    self.teach_ask = self.tr(
                        "creature.menu.teach_ask", "Teach {move}\nto a creature?", move=move
                    )
            return
        if self._pressed("move_up") or self._pressed("move_down"):
            self.action_cursor = 1 - self.action_cursor
        if self._pressed("cancel") or (self._pressed("confirm") and self.action_cursor == 1):
            self.phase, self.list_cursor = "bag", self.list_cursor_saved
        elif self._pressed("confirm"):
            self.phase, self.list_cursor = "bag_target", 0
            self.party_note = self.tr(
                "creature.menu.teach_which", "Teach which creature?", move=move
            )

    def slot_label(self, pet):
        """ABLE / NOT ABLE / LEARNED over a slot while a TM is chosen (party_menu.c)."""
        if self.phase != "bag_target" or not self.target_item or self.giving:
            return None
        if self._evolves_with(pet, self.target_item):
            return self.tr("creature.menu.able", "ABLE")
        check = self.game.teaching_check(pet, self.target_item)
        if check == "able":
            return self.tr("creature.menu.able", "ABLE")
        if check == "not_able":
            return self.tr("creature.menu.not_able", "NOT ABLE")
        if check == "learned":
            return self.tr("creature.menu.learned", "LEARNED")
        return None

    def _usable_on_pets(self, item):
        """Whether USE asks for a creature: it heals or cures, feeds one, or some species
        evolves with it."""
        if item.use_effects or item.for_creatures or cured_states(item):
            return True
        species = self.game.project.rpg_database.pet_species.values()
        return any(e.item_id == item.item_id for s in species for e in s.evolutions)

    def _evolves_with(self, pet, item_id):
        return not pet.is_egg and (
            self.game.pet_evolution(pet.instance_id, item_id=item_id) is not None
        )

    def _input_bag_target(self):
        pets = self._party()
        if self.note:  # the result is shown: a key goes back to the bag
            if self._pressed("confirm") or self._pressed("cancel"):
                self.note, self.phase, self.giving = "", "bag", False
                self.list_cursor = min(self.list_cursor_saved, len(self.pocket_items()))
            return
        if self._pressed("move_up") or self._pressed("move_left"):
            self.list_cursor = (self.list_cursor - 1) % (len(pets) + 1)
        if self._pressed("move_down") or self._pressed("move_right"):
            self.list_cursor = (self.list_cursor + 1) % (len(pets) + 1)
        if self._pressed("cancel") or (self._pressed("confirm") and self.list_cursor >= len(pets)):
            self.phase, self.list_cursor, self.giving = "bag", self.list_cursor_saved, False
            return
        if not self._pressed("confirm"):
            return
        pet = pets[self.list_cursor]
        if self.giving:
            self.note = self._give(pet, self.target_item)
            return
        if self._teach_result(pet):
            return
        before, level = self._pet_health(pet, None)[0], pet.level
        shape, name, states = pet.species_id, self.game.pet_display(pet), list(pet.states)
        used = self.game.use_item_on_pet(pet, self.target_item)
        after = self._pet_health(pet, None)[0]
        if not used:
            self.note = self.tr("creature.menu.no_effect", "It won't have any effect.")
        elif pet.species_id != shape:
            species = self.game.pet_species(pet)
            self.note = self.tr("pets.evolve_done", "{name} evolved into {species}!", name=name,
                                species=self.game.name_of(species, pet.species_id))  # fmt: skip
        elif pet.level > level:
            self.note = self.tr("creature.menu.grew", "{name} grew to Lv{level}!", name=name,
                                level=pet.level)  # fmt: skip
            if self.game.pending_pet_moves():
                self.done = True  # the field asks which move to forget
        elif after > before:
            self.note = self.tr(
                "creature.menu.hp_restored",
                "{name}'s HP was restored by {amount} point(s).",
                name=self.game.pet_display(pet),
                amount=f"{after - before:.0f}",
            )
        elif pet.states != states:
            self.note = self.tr("creature.menu.cured", "{name} was cured.", name=name)
        else:  # (training, uses, a liking: nothing the party screen shows)
            self.note = self.tr("creature.menu.liked", "{name} took it gladly.", name=name)

    def _teach_result(self, pet):
        """A TM on the chosen creature: learned, known already, not compatible, or (its
        moves full) the field's forget-a-move prompt takes over. False: not a TM."""
        item = self.game.project.rpg_database.items.get(self.target_item)
        ability = taught_ability(item) if item is not None else ""
        if not ability:
            return False
        name, move = self.game.pet_display(pet), self._move_name(ability)
        check = self.game.teaching_check(pet, self.target_item)
        if check == "learned":
            self.note = self.tr("creature.menu.already_knows", "{name} already knows\n{move}.",
                                name=name, move=move)  # fmt: skip
        elif check != "able":
            self.note = self.tr(
                "creature.menu.not_compatible",
                "{name} and {move}\nare not compatible.",
                name=name,
                move=move,
            )
        elif self.game.use_item_on_pet(pet, self.target_item):
            if any(a == ability for _p, a in self.game.pending_pet_moves()):
                self.done = True  # the field asks which move to forget
                return True
            self.note = self.tr("creature.menu.learned_move", "{name} learned\n{move}!",
                                name=name, move=move)  # fmt: skip
            sound = (self.menu.get("bag") or {}).get("learned_sound")
            if sound:
                self.game.presentation_requests.append(_me(sound))
        return True
