from __future__ import annotations

import random
from dataclasses import dataclass, field

from asteria.core.values import finite, lower_id_set, required_id
from asteria.gameplay import ResourcePool, StatBlock, TagSet
from asteria.gameplay.expressions import check_expression
from asteria.rpg.enemies.encounter_parts import EncounterItem, EncounterPhase


@dataclass(frozen=True, slots=True)
class LootEntry:
    """One possible drop.

    ``required_switch`` makes the drop conditional on an event switch being
    on; ``luck_bonus`` is added to ``chance`` per point of the luck the
    caller passes to :func:`roll_reward` (difficulty or luck modifiers).
    """

    item_id: str
    chance: float = 1.0
    minimum: int = 1
    maximum: int = 1
    required_switch: str = ""
    luck_bonus: float = 0.0

    def __init__(
        self, item_id, *, chance=1.0, minimum=1, maximum=1, required_switch="", luck_bonus=0.0
    ):
        chance = finite(chance, "chance")
        minimum = int(minimum)
        maximum = int(maximum)
        luck_bonus = finite(luck_bonus, "luck_bonus")
        if not 0.0 <= chance <= 1.0:
            raise ValueError("chance must be between 0 and 1")
        if minimum < 0 or maximum < minimum:
            raise ValueError("invalid loot quantity")
        object.__setattr__(self, "item_id", required_id(item_id, "item_id"))
        object.__setattr__(self, "chance", chance)
        object.__setattr__(self, "minimum", minimum)
        object.__setattr__(self, "maximum", maximum)
        object.__setattr__(self, "required_switch", str(required_switch).strip())
        object.__setattr__(self, "luck_bonus", luck_bonus)

    def effective_chance(self, luck=0.0):
        return min(1.0, max(0.0, self.chance + float(luck) * self.luck_bonus))

    def to_data(self):
        data = {
            "item_id": self.item_id,
            "chance": self.chance,
            "minimum": self.minimum,
            "maximum": self.maximum,
        }
        if self.required_switch:
            data["required_switch"] = self.required_switch
        if self.luck_bonus:
            data["luck_bonus"] = self.luck_bonus
        return data

    @classmethod
    def from_data(cls, data):
        return cls(**data)


@dataclass(frozen=True, slots=True)
class RewardDefinition:
    currencies: dict[str, float] = field(default_factory=dict)
    experience: dict[str, float] = field(default_factory=dict)
    loot: tuple[LootEntry, ...] = ()
    drop_table_id: str = (
        ""  # RPG-04: a weighted / guaranteed / pity DropTable rolled with this reward
    )

    def __init__(self, *, currencies=None, experience=None, loot=(), drop_table_id=""):
        def vals(raw, label):
            out = {}
            for k, v in dict(raw or {}).items():
                k = required_id(k, label)
                v = finite(v, label)
                if v < 0:
                    raise ValueError(f"{label} reward must be >= 0")
                out[k] = v
            return out

        loot = tuple(loot)
        if any(not isinstance(x, LootEntry) for x in loot):
            raise TypeError("loot must be LootEntry values")
        object.__setattr__(self, "currencies", vals(currencies, "currency"))
        object.__setattr__(self, "experience", vals(experience, "experience"))
        object.__setattr__(self, "loot", loot)
        object.__setattr__(self, "drop_table_id", str(drop_table_id or "").strip())

    def to_data(self):
        data = {
            "currencies": dict(sorted(self.currencies.items())),
            "experience": dict(sorted(self.experience.items())),
            "loot": [x.to_data() for x in self.loot],
        }
        if self.drop_table_id:
            data["drop_table_id"] = self.drop_table_id
        return data

    @classmethod
    def from_data(cls, data):
        return cls(
            currencies=data["currencies"],
            experience=data["experience"],
            loot=[LootEntry.from_data(x) for x in data["loot"]],
            drop_table_id=data.get("drop_table_id", ""),
        )


@dataclass(frozen=True, slots=True)
class EnemyDefinition:
    enemy_id: str
    display_name: str
    stats: dict[str, float]
    resources: dict[str, float]
    tags: tuple[str, ...]
    abilities: tuple[str, ...]
    reward: RewardDefinition
    description: str = ""  # what it is, in the author's words (D91); written only when set
    OPTIONAL_DATA = {"description": ""}  # shown in the editor while empty

    def __init__(
        self,
        enemy_id,
        display_name=None,
        *,
        stats=None,
        resources=None,
        tags=(),
        abilities=(),
        reward=None,
        description="",
    ):
        enemy_id = required_id(enemy_id, "enemy_id")

        def vals(raw, label):
            out = {}
            for k, v in dict(raw or {}).items():
                k = required_id(k, label)
                v = finite(v, label)
                if label == "resource" and v < 0:
                    raise ValueError("resource maximum must be >= 0")
                out[k] = v
            return out

        if reward is None:
            reward = RewardDefinition()
        if not isinstance(reward, RewardDefinition):
            raise TypeError("reward must be RewardDefinition")
        object.__setattr__(self, "enemy_id", enemy_id)
        object.__setattr__(self, "display_name", str(display_name or enemy_id))
        object.__setattr__(self, "stats", vals(stats, "stat"))
        object.__setattr__(self, "resources", vals(resources, "resource"))
        object.__setattr__(self, "tags", lower_id_set(tags))
        object.__setattr__(
            self,
            "abilities",
            tuple(dict.fromkeys(required_id(x, "ability_id") for x in abilities)),
        )
        object.__setattr__(self, "reward", reward)
        object.__setattr__(self, "description", str(description or ""))

    def instantiate(self):
        resources = ResourcePool()
        for k, v in self.resources.items():
            resources.define(k, v)
        return EnemyRuntime(self, StatBlock(self.stats), resources, TagSet(self.tags))

    def to_data(self):
        return {
            "schema": "asteria.rpg.enemy",
            "version": 1,
            "enemy_id": self.enemy_id,
            "display_name": self.display_name,
            "stats": dict(sorted(self.stats.items())),
            "resources": dict(sorted(self.resources.items())),
            "tags": list(self.tags),
            "abilities": list(self.abilities),
            "reward": self.reward.to_data(),
            **({"description": self.description} if self.description else {}),
        }

    @classmethod
    def from_data(cls, data):
        if data.get("schema") != "asteria.rpg.enemy" or data.get("version") != 1:
            raise ValueError("unsupported enemy definition")
        return cls(
            data["enemy_id"],
            data["display_name"],
            stats=data["stats"],
            resources=data["resources"],
            tags=data["tags"],
            abilities=data["abilities"],
            reward=RewardDefinition.from_data(data["reward"]),
            description=data.get("description", ""),
        )


@dataclass(slots=True)
class EnemyRuntime:
    definition: EnemyDefinition
    stats: StatBlock
    resources: ResourcePool
    tags: TagSet

    @property
    def abilities(self):
        return self.definition.abilities


@dataclass(frozen=True, slots=True)
class EncounterMember:
    """One kind of foe in an encounter: an enemy definition (``enemy_id``) or, in a creature
    game, ``count`` creatures of a pet species (``pet_species_id``) at ``level`` (up to
    ``level_max`` when set, rolled per creature) with the species' moves (or ``moves``) and
    ``genes`` - a wild creature or a trainer's team member. ``reserve`` members wait on the
    bench and come in when a stage slot of their side empties (PetRules.battle_slots).
    ``nickname``: a name of its own for a creature (empty: its species' name).
    ``held_item_id``, ``gender`` and ``trait_id``: what a creature holds and is (empty: rolled
    as its species says); ``variant``: it surely has the rare look."""

    enemy_id: str
    count: int = 1
    weight: float = 1.0
    pet_species_id: str = ""
    level: int = 1
    level_max: int = 0
    reserve: bool = False
    moves: tuple = ()
    genes: dict = None
    nickname: str = ""
    held_item_id: str = ""
    gender: str = ""
    trait_id: str = ""
    variant: bool = False

    OPTIONAL_DATA = {
        "pet_species_id": "",
        "nickname": "",
        "held_item_id": "",
        "gender": "",
        "trait_id": "",
        "variant": False,
        "level": 1,
        "level_max": 0,
        "reserve": False,
        "moves": [],
        "genes": {},
    }

    def __init__(
        self,
        enemy_id="",
        *,
        count=1,
        weight=1.0,
        pet_species_id="",
        level=1,
        level_max=0,
        reserve=False,
        moves=(),
        genes=None,
        nickname="",
        held_item_id="",
        gender="",
        trait_id="",
        variant=False,
    ):
        count = int(count)
        weight = finite(weight, "weight")
        if count < 1:
            raise ValueError("count must be >= 1")
        if weight <= 0:
            raise ValueError("weight must be > 0")
        enemy_id, pet_species_id = str(enemy_id or "").strip(), str(pet_species_id or "").strip()
        if not enemy_id and not pet_species_id:
            raise ValueError("an encounter member needs an enemy_id or a pet_species_id")
        object.__setattr__(self, "enemy_id", enemy_id)
        object.__setattr__(self, "pet_species_id", pet_species_id)
        object.__setattr__(self, "count", count)
        object.__setattr__(self, "weight", weight)
        level, level_max = int(level), int(level_max)
        if level < 1 or level_max < 0:
            raise ValueError("level must be >= 1 and level_max >= 0")
        object.__setattr__(self, "level", level)
        object.__setattr__(self, "level_max", max(level, level_max) if level_max else 0)
        object.__setattr__(self, "reserve", bool(reserve))
        object.__setattr__(self, "moves", tuple(dict.fromkeys(str(x) for x in moves if x)))
        genes = {str(k): finite(v, "gene") for k, v in dict(genes or {}).items() if str(k)}
        object.__setattr__(self, "genes", genes)
        object.__setattr__(self, "nickname", str(nickname or "").strip())
        gender = str(gender or "").strip()
        if gender not in ("", "female", "male"):
            raise ValueError("gender must be female, male or empty")
        object.__setattr__(self, "gender", gender)
        object.__setattr__(self, "held_item_id", str(held_item_id or "").strip())
        object.__setattr__(self, "trait_id", str(trait_id or "").strip())
        object.__setattr__(self, "variant", bool(variant))

    @property
    def kind_id(self):
        """What the foe is called by: the enemy id, or the species id of a species foe."""
        return self.enemy_id or self.pet_species_id

    def to_data(self):
        return {
            "enemy_id": self.enemy_id,
            "count": self.count,
            "weight": self.weight,
            **({"pet_species_id": self.pet_species_id} if self.pet_species_id else {}),
            **({"level": self.level} if self.level != 1 else {}),
            **({"level_max": self.level_max} if self.level_max else {}),
            **({"reserve": True} if self.reserve else {}),
            **({"moves": list(self.moves)} if self.moves else {}),
            **({"genes": dict(sorted(self.genes.items()))} if self.genes else {}),
            **({"nickname": self.nickname} if self.nickname else {}),
            **{
                name: getattr(self, name)
                for name in ("held_item_id", "gender", "trait_id", "variant")
                if getattr(self, name)
            },
        }

    @classmethod
    def from_data(cls, data):
        return cls(**data)


def _parts(values, kind, label):
    values = tuple(values or ())
    if any(not isinstance(x, kind) for x in values):
        raise TypeError(f"{label} must be {kind.__name__} values")
    return values


@dataclass(frozen=True, slots=True)
class EncounterDefinition:
    """Who is fought. In a creature game the rest is optional: ``hero_slots`` / ``foe_slots``
    creatures of each side on the stage at once (0: the Pet Rules' ``battle_slots``), so one
    fight can be two against two, one against two or two against one; ``guests`` fight beside
    the player for this battle only, played by the game (each takes one of the side's places),
    sent out by ``guest_name`` when it is set;
    ``foe_items`` the foes may use; ``battle_phases``, the fight's turning points.

    For a preserve where nobody sends a creature out: ``stand_in_species_id`` fights in the
    player's place (its moves are what can be thrown, its back picture is the player),
    ``usable_items`` are the only items of the bag at hand there (none listed: all), and
    ``foe_flee`` is the chance, as an expression (``source`` the foe, ``target`` who faces it,
    ``rounds``), that a wild foe is gone when its turn comes."""

    encounter_id: str
    members: tuple[EncounterMember, ...]
    tags: tuple[str, ...] = ()
    hero_slots: int = 0
    foe_slots: int = 0
    guests: tuple[EncounterMember, ...] = ()
    guest_name: str = ""
    foe_items: tuple[EncounterItem, ...] = ()
    battle_phases: tuple[EncounterPhase, ...] = ()
    stand_in_species_id: str = ""
    usable_items: tuple[str, ...] = ()
    foe_flee: str = ""

    OPTIONAL_DATA = {
        "stand_in_species_id": "",
        "usable_items": [],
        "foe_flee": "",
        "hero_slots": 0,
        "foe_slots": 0,
        "guests": [],
        "guest_name": "",
        "foe_items": [],
        "battle_phases": [],
    }
    NESTED_OPTIONAL = {  # the editor shows the options of each entry
        "members": EncounterMember,
        "guests": EncounterMember,
        "foe_items": EncounterItem,
        "battle_phases": EncounterPhase,
    }

    def __init__(
        self,
        encounter_id,
        *,
        members,
        tags=(),
        hero_slots=0,
        foe_slots=0,
        guests=(),
        guest_name="",
        foe_items=(),
        battle_phases=(),
        stand_in_species_id="",
        usable_items=(),
        foe_flee="",
    ):
        members = tuple(members)
        if not members:
            raise ValueError("encounter requires at least one member")
        if any(not isinstance(x, EncounterMember) for x in members):
            raise TypeError("members must be EncounterMember values")
        s = object.__setattr__
        s(self, "encounter_id", required_id(encounter_id, "encounter_id"))
        s(self, "members", members)
        s(self, "tags", lower_id_set(tags))
        for name, value in (("hero_slots", hero_slots), ("foe_slots", foe_slots)):
            value = int(value)
            if value < 0:
                raise ValueError(f"{name} must be >= 0")
            s(self, name, value)
        guests = _parts(guests, EncounterMember, "guests")
        if any(not guest.pet_species_id for guest in guests):
            raise ValueError("a guest needs a pet_species_id")
        s(self, "guests", guests)
        s(self, "guest_name", str(guest_name or "").strip())
        s(self, "foe_items", _parts(foe_items, EncounterItem, "foe_items"))
        phases = _parts(battle_phases, EncounterPhase, "battle_phases")
        if len({phase.phase_id for phase in phases}) != len(phases):
            raise ValueError("duplicate battle phase_id")
        s(self, "battle_phases", phases)
        s(self, "stand_in_species_id", str(stand_in_species_id or "").strip())
        items = dict.fromkeys(str(x).strip() for x in usable_items or () if str(x).strip())
        s(self, "usable_items", tuple(items))
        foe_flee = str(foe_flee or "").strip()
        if foe_flee:
            check_expression(foe_flee, ("source", "target", "rounds"))
        s(self, "foe_flee", foe_flee)

    def to_data(self):
        return {
            "schema": "asteria.rpg.encounter",
            "version": 1,
            "encounter_id": self.encounter_id,
            "members": [x.to_data() for x in self.members],
            "tags": list(self.tags),
            **({"hero_slots": self.hero_slots} if self.hero_slots else {}),
            **({"foe_slots": self.foe_slots} if self.foe_slots else {}),
            **({"guests": [x.to_data() for x in self.guests]} if self.guests else {}),
            **({"guest_name": self.guest_name} if self.guest_name else {}),
            **({"foe_items": [x.to_data() for x in self.foe_items]} if self.foe_items else {}),
            **(
                {"battle_phases": [x.to_data() for x in self.battle_phases]}
                if self.battle_phases
                else {}
            ),
            **(
                {"stand_in_species_id": self.stand_in_species_id}
                if self.stand_in_species_id
                else {}
            ),
            **({"usable_items": list(self.usable_items)} if self.usable_items else {}),
            **({"foe_flee": self.foe_flee} if self.foe_flee else {}),
        }

    @classmethod
    def from_data(cls, data):
        if data.get("schema") != "asteria.rpg.encounter" or data.get("version") != 1:
            raise ValueError("unsupported encounter definition")
        return cls(
            data["encounter_id"],
            members=[EncounterMember.from_data(x) for x in data["members"]],
            tags=data["tags"],
            hero_slots=data.get("hero_slots", 0),
            foe_slots=data.get("foe_slots", 0),
            guests=[EncounterMember.from_data(x) for x in data.get("guests") or ()],
            guest_name=data.get("guest_name", ""),
            foe_items=[EncounterItem.from_data(x) for x in data.get("foe_items") or ()],
            battle_phases=[EncounterPhase.from_data(x) for x in data.get("battle_phases") or ()],
            stand_in_species_id=data.get("stand_in_species_id", ""),
            usable_items=data.get("usable_items", ()),
            foe_flee=data.get("foe_flee", ""),
        )


@dataclass(frozen=True, slots=True)
class RewardRoll:
    currencies: dict[str, float]
    experience: dict[str, float]
    items: dict[str, int]


def roll_reward(reward, rng=None, *, luck=0.0, switches=None):
    """Roll a reward's loot; ``switches`` (``name -> bool``) gates conditional drops."""
    if not isinstance(reward, RewardDefinition):
        raise TypeError("reward must be RewardDefinition")
    rng = rng or random.Random()
    items = {}
    for entry in reward.loot:
        if entry.required_switch and not (
            switches is not None and switches(entry.required_switch)
        ):
            continue
        if rng.random() <= entry.effective_chance(luck):
            amount = rng.randint(entry.minimum, entry.maximum)
            if amount:
                items[entry.item_id] = items.get(entry.item_id, 0) + amount
    return RewardRoll(dict(reward.currencies), dict(reward.experience), items)
