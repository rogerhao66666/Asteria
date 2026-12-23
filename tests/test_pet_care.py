"""What becomes of an owned creature (D114): how it is born, what it holds and is fed, effort,
affinity, ways to evolve, eggs and minders, trades, boxes, obedience, the clock, encounters by
the part of the day, roaming foes and balls that depend on the moment."""

import random

import creature_stage as stage
import pytest

from asteria.events import WorldCommand
from asteria.gameplay.modifiers import StatModifier
from asteria.rpg.battle.capture import CaptureRule
from asteria.rpg.characters.abilities import PassiveDefinition
from asteria.rpg.characters.pets import PetEvolution, PetRecord, PetSpeciesDefinition
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
from asteria.rpg.items.definitions import ItemDefinition
from asteria.rpg.world.clock import ClockRules, DayPart
from asteria.rpg.world.map_rules import AreaRule, MapRuleSet
from asteria.runtime.session.support import GameSessionError

HP = stage.HP


def species(game, species_id, **fields):
    """A species of the stage again with ``fields`` changed."""
    store = game.project.rpg_database.pet_species
    data = {**store[species_id].to_data(), **fields}
    store[species_id] = PetSpeciesDefinition.from_data(data)
    return store[species_id]


def two_kinds(game):
    ids = sorted(game.project.rpg_database.pet_species)
    return ids[0], ids[1]


def item(game, item_id, count=1, **fields):
    game.project.rpg_database.items[item_id] = ItemDefinition(item_id, item_id.title(), **fields)
    if count:
        game.save.rpg_state.inventory.add(item_id, count)
    return game.project.rpg_database.items[item_id]


def do(game, name, **args):
    return game.world_commands.dispatch(WorldCommand(name, args))


def set_var(game, name, value):
    game.save.event_context.set_variable(name, value)


@pytest.fixture
def play(monkeypatch):
    def start(**rules):
        _project, game = stage.load(monkeypatch, **rules)
        for pet in list(game.pets()):
            pet.kept_at = "elsewhere"
        game.save.rpg_state.party_pet_ids = ()
        return game

    return start


# -- birth, traits, held items -----------------------------------------------------------------
def test_a_creature_is_born_with_gender_trait_and_the_rare_look(play):
    game = play(variant_chance=1.0)
    kind, _ = two_kinds(game)
    trait = PassiveDefinition("strong", modifiers=(StatModifier("x", "power", "multiply", 2.0),))
    game.project.rpg_database.passives["strong"] = trait
    species(game, kind, gender="female", traits=["strong"])
    pet = game.add_pet(kind, level=5)
    assert (pet.gender, pet.trait_id, pet.variant) == ("female", "strong", True)
    again = PetRecord.from_data(pet.to_data())
    assert (again.gender, again.trait_id, again.variant) == ("female", "strong", True)
    plain = game._creature_subject(pet, game.pet_species(pet)).stats.get("power")
    unit = game._pet_unit(pet).subject
    assert unit.stats.get("power") == plain * 2
    for tag in ("gender.female", "trait.strong", "variant"):
        assert unit.tags.contains(tag)


def test_held_items_come_from_the_bag_and_work(play):
    game = play()
    kind, _ = two_kinds(game)
    game.project.rpg_database.passives["band"] = PassiveDefinition(
        "band", tags=("banded",), modifiers=(StatModifier("b", "power", "add", 7.0),)
    )
    item(game, "ribbon", held_passive_id="band")
    item(game, "stone")
    pet = game.add_pet(kind, level=5)
    bag = game.save.rpg_state.inventory
    game.give_held_item(pet.instance_id, "ribbon")
    assert pet.held_item_id == "ribbon" and bag.count("ribbon") == 0
    unit = game._pet_unit(pet).subject
    assert unit.tags.contains("held.ribbon") and unit.tags.contains("banded")
    game.give_held_item(pet.instance_id, "stone")
    assert bag.count("ribbon") == 1 and pet.held_item_id == "stone"
    assert game.take_held_item(pet.instance_id) == "stone" and bag.count("stone") == 1


# -- feeding and growing -----------------------------------------------------------------------
def test_items_raise_levels_affinity_effort_and_revive(play):
    game = play(effort_gene="ev", effort_per_stat=20, effort_total=25, affinity_level_up=3)
    kind, _ = two_kinds(game)
    pet = game.add_pet(kind, level=3)
    item(game, "candy", raises_levels=1)
    item(game, "protein", 3, trains_effort={"power": 15})
    item(game, "zinc", trains_effort={"speed": 15})
    item(game, "herb", raises_affinity=10)
    item(game, "spark", revives_share=0.5)
    assert game.use_item_on_pet(pet, "candy") and pet.level == 4 and pet.affinity == 3
    assert game.use_item_on_pet(pet, "protein") and pet.genes["ev.power"] == 15
    assert game.use_item_on_pet(pet, "protein") and pet.genes["ev.power"] == 20
    assert not game.use_item_on_pet(pet, "protein")  # full: the item stays in the bag
    assert game.save.rpg_state.inventory.count("protein") == 1
    assert game.use_item_on_pet(pet, "zinc") and pet.genes["ev.speed"] == 5  # the total's limit
    assert game.use_item_on_pet(pet, "herb") and pet.affinity == 13
    assert not game.use_item_on_pet(pet, "spark")  # it stands
    pet.resources[HP] = 0.0
    top = game.pet_resources_at(pet)[HP]
    assert game.use_item_on_pet(pet, "spark") and pet.resources[HP] == int(top * 0.5)


def test_every_way_to_evolve(play):
    game = play()
    kind, other = two_kinds(game)
    item(game, "stone")
    item(game, "scale")

    def ways(**fields):
        species(game, kind, evolutions=[{"to_species_id": other, "min_level": 1, **fields}])
        return game.pet_evolution(pet.instance_id, moment=fields.get("moment", "battle"))

    pet = game.add_pet(kind, level=5)
    pet.gender = "male"
    assert ways() is not None
    assert ways(min_level=9) is None
    assert ways(gender="female") is None and ways(gender="male") is not None
    assert ways(switch="grown") is None
    game.save.event_context.set_switch("grown", True)
    assert ways(switch="grown") is not None
    assert ways(party_species_id=other) is None
    game.add_pet(other)
    assert ways(party_species_id=other) is not None
    assert ways(move_id="nothing") is None
    assert ways(move_id=game.pet_moves(pet)[0]) is not None
    assert ways(condition="self.level > 4") is not None
    assert ways(condition="self.level > 40") is None
    assert ways(held_item_id="scale") is None
    pet.held_item_id = "scale"
    assert ways(held_item_id="scale", consume_held=True, moment="trade") is not None
    assert game.pet_evolution(pet.instance_id) is None  # only when traded
    game.evolve_pet(pet.instance_id, moment="trade")
    assert pet.species_id == other and pet.held_item_id == ""


def test_an_evolution_item_works_from_the_bag(play):
    game = play()
    kind, other = two_kinds(game)
    item(game, "stone")
    species(game, kind, evolutions=[{"to_species_id": other, "min_level": 1, "item_id": "stone"}])
    pet = game.add_pet(kind, level=5)
    assert game.use_item_on_pet(pet, "stone") and pet.species_id == other
    assert game.save.rpg_state.inventory.count("stone") == 0


def test_the_player_may_stop_an_evolution(play):
    game = play(evolution_asks=True)
    kind, other = two_kinds(game)
    species(game, kind, evolutions=[{"to_species_id": other, "min_level": 5, "automatic": True}])
    pet = game.add_pet(kind, level=5)
    game._maybe_evolve(pet)
    assert pet.species_id == kind
    assert game.pending_evolutions() == ((pet.instance_id, other, "battle"),)
    assert game.answer_evolution(pet.instance_id, False) == "" and not game.pending_evolutions()
    game._maybe_evolve(pet)
    assert game.answer_evolution(pet.instance_id, True) and pet.species_id == other


# -- eggs, minders, trades --------------------------------------------------------------------
def nursery(play, **rules):
    game = play(egg_steps=2, egg_chance=1.0, gene_ranges={"iv": [0, 31]}, **rules)
    kind, other = two_kinds(game)
    for each in (kind, other):
        species(game, each, gender="mixed", breeding_groups=["field"], hatch_steps=3)
    keeper = game.add_pet(kind, level=5)
    pair = [game.add_pet(kind, level=5), game.add_pet(other, level=5)]
    pair[0].gender, pair[1].gender = "female", "male"
    for pet in pair:
        game.leave_pet(pet.instance_id, "farm")
    return game, keeper, pair


def test_two_creatures_left_together_have_an_egg_that_hatches(play):
    game, _keeper, pair = nursery(play, inherited_genes=2)
    assert len(game.kept_pets("farm")) == 2 and len(game.party_pets()) == 1
    assert all(p not in game.stored_pets() for p in pair)
    game.creatures_walked()
    assert ("egg", "farm") in game.creatures_walked() and game.egg_ready("farm")
    egg = game.take_egg("farm")
    assert egg.is_egg and egg.species_id == pair[0].species_id and egg in game.party_pets()
    assert egg not in game.battle_pets() and not game.pet_standing(egg)
    assert game.pet_display(egg) == "Egg"
    inherited = [k for k in egg.genes if egg.genes[k] in {p.genes.get(k) for p in pair}]
    assert len(inherited) >= 2
    game.creatures_walked()
    game.creatures_walked()
    assert ("hatched", egg.instance_id) in game.creatures_walked()
    assert not egg.is_egg and game.hatched_pets == (egg.instance_id,)


def test_taking_one_back_ends_the_pair(play):
    game, _keeper, pair = nursery(play)
    for _ in range(2):
        game.creatures_walked()
    game.take_pet_back("farm", pair[0].instance_id)
    assert not game.egg_ready("farm") and pair[0] in game.party_pets()
    with pytest.raises(GameSessionError):
        game.take_egg("farm")


def test_the_same_gender_has_no_egg_but_the_any_group_does(play):
    game, _keeper, pair = nursery(play, breeds_with_any="any")
    pair[1].gender = "female"
    assert game.parents_at("farm") is None
    species(game, pair[1].species_id, breeding_groups=["any"])
    assert game.parents_at("farm") == (pair[0], pair[1])


def test_the_last_one_able_to_fight_stays(play):
    game = play()
    kind, _ = two_kinds(game)
    pet = game.add_pet(kind)
    for act in (lambda: game.leave_pet(pet.instance_id, "farm"),
                lambda: game.release_pet(pet.instance_id)):  # fmt: skip
        with pytest.raises(GameSessionError):
            act()
    assert pet in game.party_pets()


def test_a_trade_takes_the_place_and_evolves(play):
    game = play()
    kind, other = two_kinds(game)
    species(
        game, other,
        evolutions=[{"to_species_id": kind, "min_level": 1, "moment": "trade", "automatic": True}],
    )  # fmt: skip
    first, second = game.add_pet(kind, level=7), game.add_pet(kind)
    set_var(game, "chosen", first.instance_id)
    do(game, "TRADE_PET", pet_variable="chosen", species_id=other, owner="Mina", nickname="Pip")
    new = game.party_pets()[0]
    assert new.owner == "Mina" and new.nickname == "Pip" and new.level == 7
    assert new.species_id == kind and game.party_pets()[1] is second  # it evolved at once
    assert first not in game.pets()


def test_the_choice_commands_fill_a_variable_and_wait(play):
    game = play()
    kind, _ = two_kinds(game)
    pets = [game.add_pet(kind), game.add_pet(kind, nickname="Bo")]
    program = do(game, "CHOOSE_PET", variable="who")
    assert program is not None and game._rpg_value("pet_choice") == "open"
    assert [r[1] for r in game.pet_choice_request["rows"]][1] == "Bo"
    game.finish_pet_choice(pets[1].instance_id)
    assert game._rpg_value("pet_choice") == ""
    assert game._rpg_value("pet_species:who") == kind
    do(game, "CHOOSE_PET_MOVE", variable="move", pet_variable="who")
    move = game.pet_choice_request["rows"][0][0]
    game.finish_pet_choice(move)
    before = len(game.pet_moves(pets[1]))
    if before > 1:
        do(game, "FORGET_PET_MOVE", pet_variable="who", move_variable="move")
        assert move not in game.pet_moves(pets[1])
        assert move in game.past_moves(pets[1])
        do(game, "TEACH_PET_MOVE", pet_variable="who", move_variable="move")
        assert move in game.pet_moves(pets[1])
    do(game, "RENAME_PET", pet_variable="who", nickname="Max")
    assert pets[1].nickname == "Max"
    set_var(game, "who", "")
    assert do(game, "RELEASE_PET", pet_variable="who") is None and len(game.party_pets()) == 2


# -- walking and obeying ----------------------------------------------------------------------
def test_walking_hurts_the_poisoned_and_pleases_the_rest(play):
    game = play(
        affinity_steps=2, step_states=[{"state_id": "sick", "steps": 1, "amount": 2}]
    )  # fmt: skip
    kind, _ = two_kinds(game)
    pet = game.add_pet(kind)
    pet.states = ["sick"]
    pet.resources[HP] = 3.0
    assert game.creatures_walked() == () and pet.resources[HP] == 1.0
    assert ("fainted", pet.instance_id) in game.creatures_walked() and pet.affinity == 1


def test_only_outsiders_above_the_limit_disobey(play):
    game = play(
        obedience=[{"switch": "", "level": 10}, {"switch": "badge", "level": 30}],
        disobey_chance=1.0,
    )
    kind, _ = two_kinds(game)
    pet = game.add_pet(kind, level=20)
    game.start_encounter(sorted(game.project.rpg_database.encounters)[0])
    member = game.pet_member_id(pet)
    assert not game.disobeys(member)
    pet.owner = "Mina"
    assert game.disobeys(member)
    game.save.event_context.set_switch("badge", True)
    assert not game.disobeys(member)


# -- the clock --------------------------------------------------------------------------------
PARTS = (DayPart("day", 6.0), DayPart("night", 18.0, (90, 100, 170)))


def test_the_clock_names_the_parts_and_their_light():
    rules = ClockRules("clock", mode="game", parts=PARTS, blend_minutes=60)
    assert rules.part_at(3 * 60).part_id == "night" and rules.part_at(12 * 60).part_id == "day"
    assert rules.color_at(12 * 60) == (255, 255, 255)
    assert rules.color_at(18 * 60 + 30) == (172, 178, 212)  # half way
    assert ClockRules.from_data(rules.to_data()) == rules
    with pytest.raises(ValueError):
        ClockRules("clock", parts=(DayPart("day"), DayPart("day", 3.0)))


def test_time_passes_and_alarms_ring(play):
    game = play()
    assert game.day_part() == "" and game.day_light() is None
    game.project.rpg_database.clock_rules["clock"] = ClockRules(
        "clock", mode="game", start_hour=17.0, minutes_per_second=2.0, parts=PARTS, blend_minutes=0
    )
    assert game._rpg_value("day_part") == "day" and game._rpg_value("hour") == 17.0
    do(game, "SET_ALARM", alarm_id="plant", minutes=60)
    assert game._rpg_value("alarm:plant") == "waiting"
    game._tick_clock(30.0)
    assert game._rpg_value("day_part") == "night" and game._rpg_value("alarm:plant") == "done"
    assert game.day_light() == (90, 100, 170)
    do(game, "SET_TIME", day_part="day")
    assert game._rpg_value("hour") == 6.0 and game._rpg_value("weekday") == 1
    do(game, "SET_TIME", minutes=90)
    assert game._rpg_value("hour") == 7.5


def test_the_device_clock(play):
    game = play()
    game.project.rpg_database.clock_rules["clock"] = ClockRules("clock", parts=PARTS)
    game.device_minutes = lambda: 10 * 1440 + 23 * 60
    game.device_weekday = lambda: 6
    assert game.day_part() == "night" and game._rpg_value("weekday") == 6
    do(game, "SET_TIME", minutes=120)
    assert game._rpg_value("hour") == 1.0 and game._rpg_value("weekday") == 0


# -- the wild ---------------------------------------------------------------------------------
def test_an_area_has_other_creatures_at_night():
    rows = [{"day_part": "night", "encounter_id": "owl", "weight": 1}]
    rule = AreaRule("tag:grass", encounters={"cub": 1}, part_encounters=rows)
    rng = random.Random(1)
    assert rule.pick_encounter(rng, "night") == "owl" and rule.pick_encounter(rng, "day") == "cub"
    assert AreaRule.from_data(rule.to_data()) == rule


def test_a_roaming_foe_keeps_its_wounds_and_goes_for_good(play):
    game = play()
    kind, other = two_kinds(game)
    db = game.project.rpg_database
    db.encounters["roamer"] = EncounterDefinition(
        "roamer", members=(EncounterMember(pet_species_id=other, level=9),)
    )
    rules = MapRuleSet("wild", roamers=[{"encounter_id": "roamer", "scenes": ["a"]}])
    assert MapRuleSet.from_data(rules.to_data()) == rules
    db.map_rule_sets["wild"] = rules
    game.add_pet(kind, level=9)
    game.start_encounter("roamer")
    foe = game.active_enemy_ids()[0]
    stage.set_health(game, foe, 4)
    game.leave_battle("ran")
    game.mode = "field"
    game.start_encounter("roamer")
    foe = game.active_enemy_ids()[0]
    assert stage.health(game, foe) == 4
    stage.set_health(game, foe, 0)
    game._write_battle_pets_to_save()
    assert game.world.counters["roam.roamer.gone"]


def test_balls_that_depend_on_the_moment(play):
    game = play()
    kind, other = two_kinds(game)
    db = game.project.rpg_database
    item(game, "dusk", 5)
    item(game, "timer", 5)
    item(game, "again", 5)
    db.capture_rules["*"] = CaptureRule(
        "*", mode="rate", capture_rate=10, item_bonuses={"plain": 1},
        item_formulas={
            "dusk": '4 if day_part == "night" else 1',
            "timer": "min(4, 1 + rounds)",
            "again": "3 if owned else 1",
        },
    )  # fmt: skip
    assert CaptureRule.from_data(db.capture_rules["*"].to_data()) == db.capture_rules["*"]
    db.encounters["wild"] = EncounterDefinition(
        "wild", members=(EncounterMember(pet_species_id=other, level=3),)
    )
    db.capture_rules.pop(other, None)
    game.add_pet(kind, level=9)
    game.start_encounter("wild")
    foe = game.active_enemy_ids()[0]
    plain = game.capture_chance(foe, "dusk")
    db.clock_rules["clock"] = ClockRules("clock", mode="game", start_hour=20, parts=PARTS)
    assert game.capture_chance(foe, "dusk") == pytest.approx(plain * 4)
    game._rounds_fought = 2
    assert game.capture_chance(foe, "timer") == pytest.approx(plain * 3)
    assert game.capture_chance(foe, "again") == pytest.approx(plain)
    game.world.note_enemy(other, "captured")
    assert game.capture_chance(foe, "again") == pytest.approx(plain * 3)
    with pytest.raises(ValueError):
        CaptureRule("*", item_formulas={"x": "nonsense + 1"})


def test_evolution_data_is_small_until_used():
    assert "moment" not in PetEvolution("b", min_level=3).to_data()
