"""A bare creature battle for the rule tests: four plain species, moves and states written as
the project data an author would write, one round at a time through the real battle screen."""

from __future__ import annotations

from creature_stage import HP, Screen, health, load, pool

from asteria.gameplay.abilities import AbilityDefinition
from asteria.gameplay.states import StateDefinition
from asteria.rpg.battle.reactions import ReactionDefinition
from asteria.rpg.battle.session_rules import BattleSessionRules
from asteria.rpg.battle.states import BattleStatePolicy
from asteria.rpg.battle.targeting import BattleTargetingDefinition
from asteria.rpg.characters.pets import PetSpeciesDefinition
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember

MINE, FOE = "pet:aa#1", "bb:1"
SPEED = {"aa": 60, "bb": 40, "cc": 50, "dd": 30}


def formula(expression):
    return {
        "schema": "asteria.value_formula",
        "version": 1,
        "terms": [],
        "multipliers": [],
        "minimum": None,
        "maximum": None,
        "expression": str(expression),
    }


def change(target, expression, effect_id="lab.effect"):
    """An effect that changes a resource by an expression."""
    return {
        "schema": "asteria.effect",
        "version": 1,
        "effect_id": effect_id,
        "operations": [{"kind": "resource_delta", "target": target, "value": formula(expression)}],
        "required_tags": [],
        "blocked_tags": [],
    }


class Lab:
    """``move`` / ``state`` / ``react`` write data, ``start`` begins, ``turn`` plays a round."""

    def __init__(self, monkeypatch, *, counters=None, species=None, settings=None, **rules):
        base = dict(party_size=6, battle_slots=1, max_moves=4, stat_formulas={}, exp_share="split")
        self.project, self.game = load(monkeypatch, **{**base, **rules})
        self.db, self.library = self.project.rpg_database, self.project.gameplay_library
        for table in (
            "interaction_rules", "outcome_checks", "reactions", "battle_extension_rules",
            "gauge_compositions", "battle_objectives", "enemy_level_rules", "derived_stats",
        ):  # fmt: skip
            getattr(self.db, table).clear()
        old = next(iter(self.db.battle_session_rules.values())).rules_id
        self.db.battle_session_rules[old] = BattleSessionRules(
            old, knockout_resource_id=HP, battle_counters=counters or {}
        )
        for species_id, speed in SPEED.items():
            fields = dict((species or {}).get(species_id, {}))
            self.db.pet_species[species_id] = PetSpeciesDefinition(
                species_id,
                species_id.upper(),
                stats={"attack": 50, "speed": speed, HP: 100, **fields.pop("stats", {})},
                growth={},
                battle_unit=True,
                resources={HP: 1},
                exp_yield=50,
                **fields,
            )
        self.settings, self.screen = dict(settings or {}), None
        self.move("hit", power=10)
        self.move("wait")

    def move(self, ability_id, power=None, *, aims="foe", tags=(), **fields):
        effects = []
        if power is not None:
            effects = [
                {"mode": "selected", "effect": change(HP, f"-{power}", f"{ability_id}.hit")}
            ]
        data = {
            "schema": "asteria.ability_definition",
            "version": 1,
            "ability_id": ability_id,
            "targeting": {
                "minimum_targets": 1,
                "maximum_targets": 6,
                "allow_self": True,
                "required_tags": [],
                "blocked_tags": [],
            },
            "costs": [],
            "conditions": {"type": "group", "mode": "all", "conditions": []},
            "effects": effects,
            "tags": list(tags),
            "display_name": ability_id.title(),
            **fields,
        }
        self.library.abilities._definitions[ability_id] = AbilityDefinition.from_data(data)
        relation = {"foe": "opponent", "self": "self"}[aims]
        self.db.battle_targeting[ability_id] = BattleTargetingDefinition(
            ability_id, relation=relation, selection_mode="manual", maximum_targets=1
        )

    def state(self, state_id, duration=99, *, policy=None, **fields):
        data = {
            "schema": "asteria.state_definition",
            "version": 3,
            "state_id": state_id,
            "duration": duration,
            "stacking": "refresh",
            "max_stacks": 1,
            "modifiers": [],
            "on_apply": [],
            "periodic": [],
            "on_remove": [],
            "on_expire": [],
            "contributed_tags": [],
            **fields,
        }
        self.library.states._definitions[state_id] = StateDefinition.from_data(data)
        self.db.battle_state_policies[state_id] = BattleStatePolicy(state_id, **(policy or {}))

    def react(self, reaction_id, trigger, who="event_source", **fields):
        self.db.reactions[reaction_id] = ReactionDefinition(
            reaction_id, f"rpg.battle.{trigger}", who, **{"allow_self": True, **fields}
        )

    def start(
        self, mine=("hit",), foe=("wait",), *, bench=(), foe_bench=(), prepare=None, **fields
    ):
        """``bench`` / ``foe_bench``: ``(species, moves)`` waiting behind the first."""
        for species_id, moves in (("aa", mine), *bench):
            self.game.add_pet(species_id, level=10).moves = list(moves)
        if prepare is not None:
            prepare(self.game.pets())
        members = [EncounterMember(pet_species_id="bb", level=10, moves=tuple(foe),
                                   held_item_id=fields.pop("foe_item", ""),
                                   trait_id=fields.pop("foe_trait", ""))]  # fmt: skip
        members += [
            EncounterMember(pet_species_id=species_id, level=10, moves=tuple(moves), reserve=True)
            for species_id, moves in foe_bench
        ]
        self.db.encounters["lab"] = EncounterDefinition("lab", members=members, **fields)
        self.screen = Screen(self.project, self.game, self.settings)
        self.game = self.screen.game
        self.screen.start("lab")
        self.opening = self.screen.read()
        return self

    def turn(self, choice):
        """One round; returns the lines told."""
        self.screen.screen.choose(choice if isinstance(choice, tuple) else ("move", choice))
        return self.screen.read()

    def hp(self, member_id):
        return health(self.game, member_id)

    def value(self, member_id, name):
        return pool(self.game, member_id).current(name)

    def states(self, member_id):
        active = self.game.battle.member(member_id).subject.states.active_states()
        return [a.state_id for a in active]
