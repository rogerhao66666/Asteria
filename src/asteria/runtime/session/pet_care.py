"""What becomes of an owned creature: how it is born (gender, trait, the rare look), what it holds
and is fed, effort and affinity, evolving, obeying, eggs and the minder that keeps them, trades,
and what walking does to it. Every number is the project's (``PetRules``, the species, the item);
what a project leaves unset does nothing."""

from __future__ import annotations

import random

from asteria.gameplay.expressions import SubjectView, evaluate
from asteria.gameplay.modifiers import ModifierSet, StatModifier
from asteria.gameplay.tags import normalize_tag
from asteria.rpg.text.built_in_text import Words
from asteria.runtime.session.support import GameSessionError

STEPS_COUNTER = "pets.steps"
EGG_COUNTER = "nursery.egg."


class PetCareMixin:
    # defaults until something sets them (code may read them first)
    _pending_evolutions = ()
    hatched_pets = ()  # instance ids whose hatching the host has not shown yet
    pet_choice_request = None  # CHOOSE_PET / CHOOSE_PET_MOVE: the host asks, the event waits

    # -- birth -----------------------------------------------------------------------------------
    def _born(self, pet, species, rng):
        """What a new creature has for life, for whatever its record does not say yet."""
        rules = self.pet_rules
        if not pet.gender:
            pet.gender = species.roll_gender(rng)
        if not pet.trait_id and species.traits:
            pet.trait_id = rng.choice(species.traits)
        if rules is not None and rules.variant_chance and not pet.variant:
            pet.variant = rng.random() < rules.variant_chance
        return pet

    # -- traits and held items -------------------------------------------------------------------
    def creature_passives(self, pet):
        """The passives at work in a creature: its trait's, then its held item's."""
        db = self.project.rpg_database
        item = db.items.get(pet.held_item_id) if pet.held_item_id else None
        ids = (pet.trait_id, item.held_passive_id if item is not None else "")
        return tuple(db.passives[i] for i in ids if i in db.passives)

    def _dress_creature(self, subject, pet):
        """Give a creature's battle subject what its trait and held item add: their stat
        changes, their properties, and ``gender.``, ``trait.``, ``held.`` and ``variant`` ones
        any rule may ask for. Returns the tags added."""
        passives = self.creature_passives(pet)
        wanted = [tag for passive in passives for tag in passive.tags]
        for prefix, value in (
            ("gender", pet.gender),
            ("trait", pet.trait_id),
            ("held", pet.held_item_id),
        ):
            if value:
                wanted.append(normalize_tag(f"{prefix}.{value}"))
        if pet.variant:
            wanted.append("variant")
        if pet.owner:
            wanted.append("outsider")
        added = [t for t in dict.fromkeys(wanted) if not subject.tags.contains(t)]
        for tag in added:
            subject.tags.add(tag)
        changes = ModifierSet(
            StatModifier(
                f"{passive.passive_id}:{modifier.modifier_id}",
                modifier.stat,
                modifier.operation,
                modifier.value,
                priority=modifier.priority,
                required_tags=modifier.required_tags,
                blocked_tags=modifier.blocked_tags,
            )
            for passive in {p.passive_id: p for p in passives}.values()
            for modifier in passive.modifiers
        )
        if passives:
            for name in {m.stat for m in changes.modifiers()}:
                value = changes.evaluate(name, subject.stats.get(name), tags=subject.tags)
                subject.stats.set(name, value)
        return tuple(added)

    def give_held_item(self, instance_id, item_id):
        """The creature takes an item of the bag to hold; what it held goes back there."""
        pet = self._pet(instance_id)
        inventory = self.save.rpg_state.inventory
        item = self.project.rpg_database.items.get(str(item_id))
        if item is None or inventory.count(item.item_id) < 1:
            raise GameSessionError(f"the bag has no {item_id}")
        if pet.is_egg:
            raise GameSessionError(Words("pets.egg_holds_nothing", "An egg can't hold an item"))
        inventory.remove(item.item_id, 1)
        before = self.take_held_item(instance_id)
        pet.held_item_id = item.item_id
        return before

    def take_held_item(self, instance_id):
        """What the creature holds goes into the bag; returns its id ("" = it held nothing)."""
        pet = self._pet(instance_id)
        held, pet.held_item_id = pet.held_item_id, ""
        if held:
            self.save.rpg_state.inventory.add(held, 1)
        return held

    # -- feeding ---------------------------------------------------------------------------------
    def _feed_creature(self, pet, item):
        """The creature part of using ``item`` on ``pet`` (``ItemDefinition.CREATURE_DATA``);
        returns whether anything changed."""
        species = self.pet_species(pet)
        changed = False
        if item.revives_share and not self.pet_standing(pet):
            resource = self.rules.knockout_resource_id
            top = self.pet_resources_at(pet).get(resource, 0.0)
            pet.resources[resource] = max(1.0, float(int(top * item.revives_share)))
            changed = True
        if item.raises_affinity:
            changed = bool(pet.add_affinity(species, item.raises_affinity)) or changed
        for stat, amount in item.trains_effort.items():
            changed = bool(self.train_effort(pet, stat, amount)) or changed
        if item.restores_uses:
            before = dict(pet.pp)
            self.restore_pet_uses(
                pet, amount=None if item.restores_uses < 0 else item.restores_uses
            )
            full = all(
                self.pet_uses_left(pet, move) == before.get(move, self.pet_uses_left(pet, move))
                for move in self.pet_moves(pet)
            )
            changed = changed or not full
        for _ in range(item.raises_levels):
            if pet.level >= species.max_level:
                break
            need = species.exp_to_next(pet.level) - pet.experience
            self._raise_creature(pet, species, need)
            changed = True
        return changed

    def _raise_creature(self, pet, species, amount):
        """Experience with everything a level brings (health, moves, affinity, evolving)."""
        old_level, maxima = pet.level, self.pet_resources_at(pet)
        gained = pet.gain(species, amount)
        if gained:
            self._grow_pet_resources(pet, maxima)
            self._teach_new_moves(pet, species, old_level)
            rules = self.pet_rules
            if rules is not None and rules.affinity_level_up:
                pet.add_affinity(species, rules.affinity_level_up * gained)
        self._maybe_evolve(pet)
        return gained

    def train_effort(self, pet, stat, amount):
        """Effort of one stat, within the rules' limits; returns what was really added."""
        rules = self.pet_rules
        if rules is None or not rules.effort_gene:
            return 0.0
        prefix = f"{rules.effort_gene}."
        key = prefix + str(stat)
        have = pet.genes.get(key, 0.0)
        after = max(0.0, have + float(amount))
        if rules.effort_per_stat:
            after = min(after, max(have, float(rules.effort_per_stat)))
        if rules.effort_total and after > have:
            others = sum(v for k, v in pet.genes.items() if k.startswith(prefix) and k != key)
            after = max(have, min(after, rules.effort_total - others))
        if after != have:
            maxima = self.pet_resources_at(pet)
            pet.genes[key] = after
            self._grow_pet_resources(pet, maxima)
        return after - have

    # -- evolving --------------------------------------------------------------------------------
    def _evolution_allows(self, pet):
        """What ``PetRecord.evolution_for`` cannot know by itself: the switch, the part of the
        day, who else is in the party, the creature's stats."""

        def allows(evolution):
            if evolution.switch and not self.save.event_context.get_switch(evolution.switch):
                return False
            if evolution.day_part and evolution.day_part != self.day_part():
                return False
            others = (p for p in self.party_pets() if p is not pet and not p.is_egg)
            wanted = evolution.party_species_id
            if wanted and all(p.species_id != wanted for p in others):
                return False
            return not evolution.condition or bool(
                evaluate(evolution.condition, {"self": self.creature_view(pet)})
            )

        return allows

    def creature_view(self, pet):
        """An owned creature as a formula reads it (``self.attack``, ``self.level``,
        ``self.gene("iv.speed")``, ``self.has("type.grass")``)."""
        subject = self._creature_subject(pet, self.pet_species(pet))
        subject.stats.set("affinity", pet.affinity)
        return _CreatureView(subject, pet.genes)

    def _maybe_evolve(self, pet, *, moment="battle"):
        """An evolution that comes by itself: it happens now, or waits for the player's answer
        (``PetRules.evolution_asks``). Returns whether one is due."""
        species = self.pet_species(pet)
        if species is None:
            return False
        evolution = pet.evolution_for(species, moment=moment, allows=self._evolution_allows(pet))
        if evolution is None or not evolution.automatic or evolution.item_id:
            return False
        rules = self.pet_rules
        if rules is not None and rules.evolution_asks:
            if pet.instance_id not in {i for i, _m in self._pending_evolutions}:
                self._pending_evolutions = (
                    *self._pending_evolutions,
                    (pet.instance_id, moment),
                )
        else:
            self.evolve_pet(pet.instance_id, moment=moment)
        return True

    def pending_evolutions(self):
        """``((instance id, the species it would become, moment), ...)`` still to be answered
        with ``answer_evolution``; one that no longer holds is dropped."""
        found = []
        for instance_id, moment in self._pending_evolutions:
            pet = next((p for p in self.pets() if p.instance_id == instance_id), None)
            species = self.pet_species(pet) if pet is not None else None
            evolution = species and pet.evolution_for(
                species, moment=moment, allows=self._evolution_allows(pet)
            )
            if evolution:
                found.append((instance_id, evolution.to_species_id, moment))
        self._pending_evolutions = tuple((i, m) for i, _to, m in found)
        return tuple(found)

    def answer_evolution(self, instance_id, yes=True):
        """The player let it evolve or stopped it; returns the new species id, or ""."""
        waiting = {i: moment for i, _to, moment in self.pending_evolutions()}
        self._pending_evolutions = tuple(
            (i, m) for i, m in self._pending_evolutions if i != str(instance_id)
        )
        if not yes or str(instance_id) not in waiting:
            return ""
        return self.evolve_pet(instance_id, moment=waiting[str(instance_id)])

    # -- obeying ---------------------------------------------------------------------------------
    def obey_level(self):
        """The highest level that surely obeys, or None when all do."""
        rules = self.pet_rules
        if rules is None or not rules.obedience:
            return None
        context = self.save.event_context
        return max(
            (r["level"] for r in rules.obedience
             if not r["switch"] or context.get_switch(r["switch"])),
            default=0,
        )  # fmt: skip

    def disobeys(self, member_id):
        """Rolled when the player's creature is about to act: whether it does as it likes."""
        pet = self.pet_of_member(member_id)
        top = self.obey_level() if pet is not None else None
        if top is None or pet.level <= top:
            return False
        rules = self.pet_rules
        if rules.obey_outsiders_only and not pet.owner:
            return False
        return self.battle.rng.random() < rules.disobey_chance

    def lead_scale(self, name):
        """What the first creature's trait and held item do to the walk: the product of
        ``PetRules.lead_passives`` ``encounter_scale`` or ``egg_scale``."""
        rules = self.pet_rules
        if rules is None or not rules.lead_passives:
            return 1.0
        lead = next((p for p in self.party_pets() if not p.is_egg), None)
        scale = 1.0
        mine = {p.passive_id for p in self.creature_passives(lead)} if lead is not None else ()
        for row in rules.lead_passives:
            if row["passive_id"] in mine:
                scale *= row[name]
        return scale

    # -- walking ---------------------------------------------------------------------------------
    def creatures_walked(self):
        """One more step in the field: affinity, lasting states, eggs. Returns what happened:
        ``("fainted" | "hatched" | "egg", instance id or minder)`` each."""
        rules = self.pet_rules
        if rules is None:
            return ()
        steps = int(self.world.add_counter(STEPS_COUNTER, 1))
        party = self.party_pets()
        news = []
        if rules.affinity_steps and steps % rules.affinity_steps == 0:
            for pet in party:
                if not pet.is_egg:
                    pet.add_affinity(self.pet_species(pet), 1)
        for row in rules.step_states:
            if steps % row["steps"]:
                continue
            for pet in party:
                if row["state_id"] in pet.states and self.pet_standing(pet) and not pet.is_egg:
                    if self._step_hurts(pet, row):
                        news.append(("fainted", pet.instance_id))
        faster = self.lead_scale("egg_scale")
        for pet in party:
            if pet.is_egg:
                pet.egg_steps = max(0, pet.egg_steps - max(1, round(faster)))
                if not pet.egg_steps:
                    self._hatch(pet)
                    news.append(("hatched", pet.instance_id))
        if rules.egg_steps and steps % rules.egg_steps == 0:
            for place in sorted({p.kept_at for p in self.pets() if p.kept_at}):
                if self._lay_egg(place):
                    news.append(("egg", place))
        return tuple(news)

    def _step_hurts(self, pet, row):
        resource = self.rules.knockout_resource_id
        top = self.pet_resources_at(pet).get(resource)
        if top is None:
            return False
        left = pet.resources.get(resource, top) - row["amount"]
        pet.resources[resource] = max(0.0 if row["can_faint"] else 1.0, left)
        if pet.resources[resource] > 0:
            return False
        species, rules = self.pet_species(pet), self.pet_rules
        if rules.affinity_fainted:
            pet.add_affinity(species, rules.affinity_fainted)
        return True

    # -- minders and eggs ------------------------------------------------------------------------
    def kept_pets(self, place):
        """The creatures left at ``place``."""
        return tuple(p for p in self.pets() if p.kept_at == str(place))

    def leave_pet(self, instance_id, place):
        """Leave a creature with the minder ``place`` (it is in neither party nor storage)."""
        pet, place = self._pet(instance_id), str(place or "").strip()
        if not place:
            raise GameSessionError("a minder needs a name")
        self._leaves_party(pet)
        pet.kept_at = place
        return pet

    def take_pet_back(self, place, instance_id=""):
        """The minder gives a creature back (the first one left, or ``instance_id``)."""
        kept = [
            p for p in self.kept_pets(place) if not instance_id or p.instance_id == instance_id
        ]
        if not kept:
            raise GameSessionError(f"{place} keeps no such creature")
        if self.party_full():
            raise GameSessionError(Words("pets.party_full", "The party is full"))
        pet = kept[0]
        pet.kept_at = ""
        self.world.counters.pop(EGG_COUNTER + str(place), None)  # its egg goes with the pair
        state = self.save.rpg_state
        state.party_pet_ids = (*state.party_pet_ids, pet.instance_id)
        return pet

    def _leaves_party(self, pet):
        """``pet`` goes out of the party: someone able to fight must stay."""
        party = self.party_pets()
        if pet in party and not any(
            p is not pet and not p.is_egg and self.pet_standing(p) for p in party
        ):
            raise GameSessionError(Words("pets.last_one", "The last one must stay with you"))
        state = self.save.rpg_state
        state.party_pet_ids = tuple(i for i in state.party_pet_ids if i != pet.instance_id)
        if state.active_pet_id == pet.instance_id:
            state.active_pet_id = next(iter(state.party_pet_ids), "")

    def parents_at(self, place):
        """``(mother, other)`` of the two creatures at ``place`` that can have young, or None:
        different genders and a breeding group in common, or one of the ``breeds_with_any``
        group (then the other one is the mother's place)."""
        kept = self.kept_pets(place)
        if len(kept) != 2:
            return None
        first, second = kept
        wild = self.pet_rules.breeds_with_any if self.pet_rules is not None else ""
        groups = [set(self.pet_species(p).breeding_groups) for p in kept]
        anyone = [bool(wild) and wild in g for g in groups]
        if all(anyone) or not all(groups):
            return None
        if any(anyone):
            return (second, first) if anyone[0] else (first, second)
        if not groups[0] & groups[1] or {first.gender, second.gender} != {"female", "male"}:
            return None
        return (first, second) if first.gender == "female" else (second, first)

    def egg_ready(self, place):
        return bool(self.world.counters.get(EGG_COUNTER + str(place)))

    def _lay_egg(self, place):
        rng = random.Random(f"{place}:{self.world.counters.get(STEPS_COUNTER, 0)}")
        if self.egg_ready(place) or self.parents_at(place) is None:
            return False
        if rng.random() >= self.pet_rules.egg_chance:
            return False
        self.world.add_counter(EGG_COUNTER + str(place), 1)
        return True

    def take_egg(self, place):
        """The minder hands over the egg: it joins the party (or storage) and hatches as the
        player walks. Returns the egg."""
        parents = self.parents_at(place)
        if not self.egg_ready(place) or parents is None:
            raise GameSessionError(f"{place} has no egg")
        mother, other = parents
        db, rules = self.project.rpg_database, self.pet_rules
        species = self.pet_species(mother)
        species = db.pet_species.get(species.egg_species_id, species)
        rng = random.Random(f"{place}:{mother.instance_id}:{self.world.counters[STEPS_COUNTER]}")
        egg = self.give_egg(species.species_id, rng=rng)
        rolled = sorted(
            k for k in egg.genes
            if k.partition(".")[0] in rules.gene_ranges
        )  # fmt: skip
        for key in rng.sample(rolled, min(rules.inherited_genes, len(rolled))):
            parent = rng.choice((mother, other))
            egg.genes[key] = parent.genes.get(key, egg.genes[key])
        known = {move for parent in parents for move in self.pet_moves(parent)}
        taken = [m for m in species.egg_moves if m in known]
        if taken:
            moves = [*self.pet_moves(egg), *(m for m in taken if m not in self.pet_moves(egg))]
            egg.moves = moves[-rules.max_moves :] if rules.max_moves else moves
        self.world.counters.pop(EGG_COUNTER + str(place), None)
        return egg

    def give_egg(self, species_id, *, steps=0, rng=None):
        """An egg of ``species_id`` joins the player."""
        rules = self.pet_rules
        if rules is None:
            raise GameSessionError("eggs need Pet Rules")
        egg = self.add_pet(species_id, level=rules.egg_level, rng=rng)
        species = self.pet_species(egg)
        egg.egg_steps = max(1, int(steps) or species.hatch_steps or rules.egg_hatch_steps)
        return egg

    def _hatch(self, pet):
        pet.egg_steps = 0
        self.hatched_pets = (*self.hatched_pets, pet.instance_id)
        self.world.note_enemy(pet.species_id, "captured")
        self._log("pet_hatched", member_id=pet.instance_id, data={"species": pet.species_id})

    # -- the boxes of the storage -----------------------------------------------------------------
    def boxed(self):
        """Whether storage is in numbered boxes."""
        rules = self.pet_rules
        return bool(rules is not None and rules.storage and rules.box_count and rules.box_size)

    def pets_in_box(self, box):
        """The stored creatures of one box (all of them without boxes)."""
        stored = self.stored_pets()
        return tuple(p for p in stored if p.box == int(box)) if self.boxed() else stored

    def box_with_room(self, first=None):
        """``first`` when it has room, else the first box that has, else None."""
        if not self.boxed():
            return 0
        rules = self.pet_rules
        start = int(first) if first is not None and 0 <= int(first) < rules.box_count else 0
        order = [start, *(n for n in range(rules.box_count) if n != start)]
        return next((n for n in order if len(self.pets_in_box(n)) < rules.box_size), None)

    def no_place_for_more(self):
        """The party is full and so is every box: nothing more can be caught."""
        return self.party_full() and self.boxed() and self.box_with_room() is None

    def move_pet_to_box(self, instance_id, box):
        """A stored creature goes into another box that has room."""
        pet = self._pet(instance_id)
        if pet not in self.stored_pets() or self.box_with_room(box) != int(box):
            raise GameSessionError(Words("pets.box_full", "That box is full"))
        pet.box = int(box)
        return pet

    # -- giving away, trading, moves -------------------------------------------------------------
    def release_pet(self, instance_id):
        """Let a creature go for good; what it held goes into the bag. Returns its record."""
        pet = self._pet(instance_id)
        self._leaves_party(pet)
        self.take_held_item(instance_id)
        state = self.save.rpg_state
        state.pets = [p for p in state.pets if p is not pet]
        self._pending_pet_moves = [x for x in self._pending_pet_moves if x[0] != pet.instance_id]
        return pet

    def trade_pet(self, instance_id, species_id, *, level=0, nickname="", owner="", item_id=""):
        """Hand over a creature for another one, which takes its place in the party: of
        ``species_id``, at ``level`` (0 = the same level), raised by ``owner``. One that evolves
        when traded does. Returns the newcomer."""
        old = self._pet(instance_id)
        species = self.project.rpg_database.pet_species.get(str(species_id))
        if species is None:
            raise GameSessionError(f"unknown pet species {species_id}")
        state = self.save.rpg_state
        self.party_pets()
        place = state.party_pet_ids.index(old.instance_id) if (
            old.instance_id in state.party_pet_ids
        ) else None  # fmt: skip
        state.pets = [p for p in state.pets if p is not old]
        state.party_pet_ids = tuple(i for i in state.party_pet_ids if i != old.instance_id)
        new = self.add_pet(
            species.species_id,
            level=int(level) or old.level,
            nickname=nickname,
        )
        new.owner = str(owner or "").strip()
        new.held_item_id = str(item_id or "").strip()
        if place is not None:
            ids = [i for i in state.party_pet_ids if i != new.instance_id]
            ids.insert(place, new.instance_id)
            state.party_pet_ids = tuple(ids)
        if state.active_pet_id == old.instance_id:
            state.active_pet_id = new.instance_id
        self.world.note_enemy(new.species_id, "captured")
        self._maybe_evolve(new, moment="trade")
        return new

    def past_moves(self, pet):
        """The moves its species has taught by its level that it does not know now (what a
        move reminder offers)."""
        species = self.pet_species(pet)
        learned = (*species.battle_abilities, *species.known_abilities(pet.level, pet.affinity))
        return tuple(m for m in dict.fromkeys(learned) if m not in self.pet_moves(pet))

    def forget_pet_move(self, instance_id, ability_id):
        """The creature forgets a move; the last one stays."""
        pet = self._pet(instance_id)
        moves = list(self.pet_moves(pet))
        if str(ability_id) not in moves or len(moves) < 2:
            raise GameSessionError(f"{instance_id} cannot forget {ability_id}")
        moves.remove(str(ability_id))
        pet.moves = moves
        pet.pp.pop(str(ability_id), None)
        return pet

    # -- asking the player for one ---------------------------------------------------------------
    PET_CHOICES = ("party", "stored", "all")
    MOVE_CHOICES = ("known", "past", "teachable")

    def request_pet_choice(self, variable, *, among="party", prompt="", eggs=False, place=""):
        """CHOOSE_PET: the host lists the creatures; the chosen one's id goes into ``variable``
        ("" when the player backs out). ``place``: those left with that minder."""
        if among not in self.PET_CHOICES:
            raise GameSessionError(f"CHOOSE_PET among must be one of {self.PET_CHOICES}")
        pets = self.kept_pets(place) if place else {
            "party": self.party_pets, "stored": self.stored_pets, "all": self.pets,
        }[among]()  # fmt: skip
        rows = [
            (p.instance_id, self.pet_display(p), self.tr("pets.row_level", "Lv {level}",
             level=p.level))
            for p in pets if eggs or not p.is_egg
        ]  # fmt: skip
        prompt = prompt or self.tr("pets.choose_one", "Which creature?")
        return self._ask_choice(variable, prompt, rows)

    def request_move_choice(self, variable, pet_id, *, among="known", prompt=""):
        """CHOOSE_PET_MOVE: a move of the creature ``pet_id`` (``known`` now, learned in the
        ``past`` or ``teachable`` by items); its id goes into ``variable``."""
        if among not in self.MOVE_CHOICES:
            raise GameSessionError(f"CHOOSE_PET_MOVE among must be one of {self.MOVE_CHOICES}")
        pet = self._pet(pet_id)
        moves = {
            "known": lambda: self.pet_moves(pet),
            "past": lambda: self.past_moves(pet),
            "teachable": lambda: self.pet_species(pet).teachable,
        }[among]()
        library = self.project.gameplay_library.abilities
        rows = [(m, self.name_of(library.get(m), m), "") for m in moves]
        return self._ask_choice(variable, prompt or self.tr("pets.choose_move", "Which move?"),
                                rows)  # fmt: skip

    def _ask_choice(self, variable, prompt, rows):
        self.save.event_context.set_variable(str(variable), "")
        if rows:
            self.pet_choice_request = {
                "variable": str(variable),
                "prompt": self.expand_message(str(prompt), plain=True),
                "rows": tuple(rows),
            }
        return self.pet_choice_request

    def finish_pet_choice(self, value=""):
        request, self.pet_choice_request = self.pet_choice_request, None
        if request:
            self.save.event_context.set_variable(request["variable"], str(value or ""))
        return bool(request)


class _CreatureView(SubjectView):
    """A creature's subject with its own numbers for ``gene()``."""

    __slots__ = ("genes",)

    def __init__(self, subject, genes):
        super().__init__(subject)
        self.genes = dict(genes or {})

    def gene(self, name):
        return float(self.genes.get(str(name), 0.0))


__all__ = ["EGG_COUNTER", "PetCareMixin", "STEPS_COUNTER"]
