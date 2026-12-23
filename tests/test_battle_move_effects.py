"""What moves, states, traits and held items do besides a blow in a creature battle."""

from __future__ import annotations

import pytest
from creature_lab import FOE, HP, MINE, Lab, change

from asteria.gameplay import Effect, EffectOperation
from asteria.gameplay.abilities import AbilityDefinition
from asteria.gameplay.triggers import GameplayTrigger
from asteria.rpg.battle.reactions import ReactionDefinition
from asteria.rpg.battle.states import BattleStatePolicy
from asteria.rpg.characters.abilities import PassiveDefinition
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
from asteria.rpg.items.definitions import ItemDefinition

ONE = {"chance": 1.0}


@pytest.fixture
def lab(monkeypatch):
    made = []

    def make(**options):
        made.append(Lab(monkeypatch, **options))
        return made[-1]

    yield make
    for each in made:
        if each.screen is not None:
            each.screen.close()


def gives(state, to="targets", **more):
    return {"apply_states": [{"state": state, "to": to, **more}]}


def said(lines, word):
    return any(word in line for line in lines)


# -- the data -----------------------------------------------------------------------------------
def test_new_fields_are_written_only_when_set_and_come_back():
    plain = BattleStatePolicy("a").to_data()
    assert not {"move_limit", "source_share", "end_states", "enter_states"} & set(plain)
    policy = BattleStatePolicy(
        "a", move_limit="goes_on", source_share=0.5, end_states=["b"], enter_states=["c", "d"]
    )
    assert BattleStatePolicy.from_data(policy.to_data()) == policy
    rule = ReactionDefinition("r", "t", "event_source", condition="source.speed > 3", chance=0.3,
                              uses_held_item=True, message="{name}!")  # fmt: skip
    assert ReactionDefinition.from_data(rule.to_data()) == rule
    move = AbilityDefinition("m", switches="user", switch_keeps=True, calls="any_move",
                             calls_except=["Loud"], copies="form", held_item="swap",
                             later_ability="x", later_rounds=2, strikes_leaving=2)  # fmt: skip
    assert AbilityDefinition.from_data(move.to_data()) == move
    assert not {"switches", "calls", "copies"} & set(AbilityDefinition("m").to_data())
    fight = EncounterDefinition("e", members=[EncounterMember("slime")], foe_flee="rounds / 10",
                                stand_in_species_id="aa", usable_items=["bait"])  # fmt: skip
    assert EncounterDefinition.from_data(fight.to_data()) == fight


@pytest.mark.parametrize(
    "make",
    [
        lambda: BattleStatePolicy("a", move_limit="sometimes"),
        lambda: AbilityDefinition("m", copies="soul"),
        lambda: AbilityDefinition("m", apply_states=[{"state": "a", "to": "moon"}]),
        lambda: ReactionDefinition("r", "t", "event_source", condition="source."),
        lambda: ReactionDefinition("r", "t", "event_source", chance=2),
        lambda: EncounterDefinition("e", members=[EncounterMember("x")], foe_flee="weather"),
    ],
)
def test_what_cannot_be_is_refused(make):
    with pytest.raises(ValueError):
        make()


# -- states and the choice of moves -------------------------------------------------------------
def test_a_taunted_foe_picks_another_move_and_one_with_none_struggles(lab):
    stage = lab()
    stage.state("taunted", policy={"blocked_ability_tags": ["calm"]})
    stage.move("nap", tags=["calm"])
    stage.move("taunt", **gives("taunted"))
    stage.start(mine=("taunt",), foe=("nap",))
    lines = stage.turn("taunt")  # it had chosen to nap: the state is against it now
    assert not said(lines, "used Nap") and stage.hp(MINE) < 100
    assert said(stage.turn("taunt"), "used Struggle")


def test_a_taunted_foe_with_a_blow_left_uses_it(lab):
    stage = lab()
    stage.state("taunted", policy={"blocked_ability_tags": ["calm"]})
    stage.move("nap", tags=["calm"])
    stage.move("taunt", **gives("taunted"))
    stage.start(mine=("taunt",), foe=("nap", "hit"))
    stage.turn("taunt")
    for _ in range(4):
        assert not said(stage.turn("taunt"), "used Nap")


def test_a_state_that_narrows_the_choice_does_not_cost_the_turn(lab):
    stage = lab()
    stage.state("angry", policy={"allowed_ability_tags": ["blow"]})
    stage.move("punch", 12, tags=["blow"])
    stage.move("anger", aims="self", tags=["blow"], **gives("angry", "self"))
    stage.start(mine=("anger", "punch", "wait"))
    stage.turn("anger")
    assert said(stage.turn("punch"), "used Punch") and stage.hp(FOE) == 88
    assert stage.game.ability_unavailable(MINE, "wait")


def test_asleep_only_a_move_for_sleepers_can_be_used(lab):
    stage = lab()
    stage.state("asleep", policy={"prevent_action": True, "allowed_ability_tags": ["dreamt"]})
    stage.move("snore", 15, tags=["dreamt"])
    stage.move("doze", aims="self", **gives("asleep", "self"))
    stage.start(mine=("doze", "snore"))
    stage.turn("doze")
    assert stage.game.usable_moves(MINE) == ("snore",)
    stage.turn("snore")
    assert stage.hp(FOE) == 85


def test_a_rampage_goes_on_unasked_spends_one_use_and_ends_in_confusion(lab):
    stage = lab()
    stage.state("rampaging", 3, policy={"move_limit": "goes_on", "battle_only": True,
                                        "tick_trigger": "rpg.battle.turn_ended",
                                        "end_states": ["dizzy"]})  # fmt: skip
    stage.state("dizzy", policy={"battle_only": True})
    stage.move("thrash", 5, max_uses=4, **gives("rampaging", "self"))
    stage.start(mine=("thrash", "wait"))
    stage.turn("thrash")  # the rounds after it play by themselves until it is over
    pet = stage.game.pet_of_member(MINE)
    assert stage.game.pet_uses_left(pet, "thrash") == 3
    assert stage.hp(FOE) == 100 - 5 * 3
    assert stage.states(MINE) == ["dizzy"]


def test_encore_disable_and_torment_limit_the_choice(lab):
    stage = lab()
    for name, limit in (("encored", "only_last"), ("disabled", "not_last"), ("torn", "not_twice")):
        stage.state(name, policy={"move_limit": limit})
        stage.move(name[:4], **gives(name))
    stage.move("peck", 1)
    stage.start(mine=("enco", "disa", "torn"), foe=("hit", "peck"))
    game = stage.game
    assert said(stage.turn("enco"), "But it failed!")  # it has used nothing yet
    last = game._last_moves[FOE]
    other = {"hit": "peck", "peck": "hit"}[last]
    stage.turn("enco")
    last = game._state_moves[(FOE, "encored")]
    other = {"hit": "peck", "peck": "hit"}[last]
    assert game.usable_moves(FOE) == (last,)
    game.battle.member(FOE).subject.states.remove("encored")
    game._give_state("disabled", MINE, FOE)
    assert game.usable_moves(FOE) == (other,)
    game.battle.member(FOE).subject.states.remove("disabled")
    game._give_state("torn", MINE, FOE)
    assert game.usable_moves(FOE) == (other,)


def test_a_leech_feeds_whoever_stands_where_its_planter_stood(lab):
    stage = lab()
    stage.state("seeded", periodic=[{"interval": 1.0, "effect": change(HP, -12)}],
                policy={"tick_trigger": "rpg.battle.turn_ended", "battle_only": True,
                        "source_share": 1.0})  # fmt: skip
    stage.move("seed", **gives("seeded"))
    stage.start(mine=("seed",), bench=[("cc", ("wait",))],
                prepare=lambda pets: [p.resources.update({HP: 50.0}) for p in pets])  # fmt: skip
    stage.turn("seed")
    assert (stage.hp(MINE), stage.hp(FOE)) == (62, 88)
    stage.turn(("switch", "pet:cc#1"))
    assert (stage.hp("pet:cc#1"), stage.hp(FOE)) == (62, 76)


# -- sides --------------------------------------------------------------------------------------
def test_a_screen_covers_the_side_for_its_rounds_whoever_stands_there(lab):
    stage = lab()
    stage.state("screen", 3, contributed_tags=["screened"])
    stage.move("raise", aims="self", **gives("screen", "own_side"))
    stage.start(mine=("raise", "wait"), bench=[("cc", ("wait",))])
    assert said(stage.turn("raise"), "now lies")
    assert stage.states(MINE) == ["screen"]
    stage.turn(("switch", "pet:cc#1"))
    assert stage.states("pet:cc#1") == ["screen"] and stage.states(MINE) == []
    assert said(stage.turn("wait"), "wore off")
    assert stage.states("pet:cc#1") == []
    assert stage.game.side_states("heroes") == {}


def test_spikes_hurt_whoever_comes_in_by_their_layers_and_can_be_swept_away(lab):
    stage = lab()
    for number, share in ((1, 8), (2, 4)):
        hurt = change(HP, f'-source.maximum("{HP}") / {share}')
        stage.state(f"spiked{number}", on_apply=[hurt],
                    policy={"battle_only": True, "immune_target_tags": ["flying"]})  # fmt: skip
    stage.state("spikes", 1e9, stacking="stack", max_stacks=2,
                policy={"enter_states": ["spiked1", "spiked2"]})  # fmt: skip
    stage.move("scatter", **gives("spikes", "own_side"))
    stage.move("sweep", **gives("spikes", "own_side", remove=True))
    stage.start(mine=("scatter", "sweep"), bench=[("cc", ("scatter",)), ("dd", ("sweep",))])
    stage.turn("scatter")
    assert stage.hp(MINE) == 100 and stage.states(MINE) == []  # it lies in wait
    stage.turn(("switch", "pet:cc#1"))
    assert stage.hp("pet:cc#1") == pytest.approx(87.5)
    stage.turn("scatter")
    assert said(stage.turn("scatter"), "But it failed!")
    stage.turn(("switch", "pet:dd#1"))
    assert stage.hp("pet:dd#1") == 75
    assert said(stage.turn("sweep"), "is gone")
    stage.turn(("switch", "pet:cc#1"))
    assert stage.hp("pet:cc#1") == pytest.approx(87.5)


# -- changes of creature ------------------------------------------------------------------------
def test_a_move_that_goes_back_lets_the_player_pick_who_comes(lab):
    stage = lab()
    stage.move("dash", 10, switches="user")
    stage.start(mine=("dash",), bench=[("cc", ("hit",)), ("dd", ("hit",))], foe=("hit",))
    stage.turn("dash")
    assert stage.screen.screen.phase == "party" and stage.game.pending_switch
    stage.screen.press("move_down", "move_down", "confirm")
    lines = stage.screen.read()
    assert stage.game.stage_ids("heroes") == ("pet:dd#1",)
    assert said(lines, "went back") and stage.hp("pet:dd#1") == 90 and stage.hp(FOE) == 90


def test_passing_the_baton_keeps_the_stages(lab):
    stage = lab(counters={"stage.attack": (-6, 6, 0)})
    stage.state("rooted", policy={"battle_only": True})
    stage.move("pass", aims="self", switches="user", switch_keeps=True)
    stage.start(mine=("pass",), bench=[("cc", ("hit",))])
    game = stage.game
    game.battle.member(MINE).subject.resources.set_current("stage.attack", 2)
    game._give_state("rooted", MINE, MINE)
    stage.turn("pass")
    stage.screen.press("move_down", "confirm")
    stage.screen.read()
    assert stage.value("pet:cc#1", "stage.attack") == 2 and stage.states("pet:cc#1") == ["rooted"]
    assert stage.value(MINE, "stage.attack") == 0


def test_a_roar_drags_out_the_next_or_ends_a_wild_battle(lab):
    stage = lab()
    stage.move("roar", priority=-6, switches="target")
    stage.start(mine=("roar",), foe_bench=[("cc", ("wait",))])
    assert said(stage.turn("roar"), "dragged out")
    assert stage.game.stage_ids("enemies") == ("cc:2",)
    stage.game.battle.member(FOE).subject.resources.set_current(HP, 0)
    assert said(stage.turn("roar"), "driven away")
    assert stage.game.battle is None and stage.game.last_battle_outcome == "driven_off"


def test_a_trainer_s_last_creature_is_not_driven_away(lab):
    stage = lab()
    stage.move("roar", switches="target")
    stage.start(mine=("roar",), tags=["trainer"])
    assert said(stage.turn("roar"), "But it failed!") and stage.game.battle is not None


def test_a_pursuer_strikes_the_one_called_back_twice_as_hard(lab):
    stage = lab()
    stage.move("pursue", 10, strikes_leaving=2)
    stage.start(mine=("wait",), foe=("pursue",), bench=[("cc", ("wait",))])
    stage.turn("wait")
    assert stage.hp(MINE) == 90
    stage.turn(("switch", "pet:cc#1"))
    assert stage.hp(MINE) == 70 and stage.hp("pet:cc#1") == 100


# -- moves that become others -------------------------------------------------------------------
def test_moves_that_call_another_move(lab):
    stage = lab()
    stage.move("mirror", calls="target_last")
    stage.move("dream", calls="own_moves", calls_except=["loud"])
    stage.move("shout", 50, tags=["loud"])
    stage.start(mine=("mirror", "dream", "hit", "shout"), foe=("hit",))
    assert said(stage.turn("mirror"), "But it failed!")  # the foe had used nothing
    assert said(stage.turn("mirror"), "AA used Hit") and stage.hp(FOE) == 90
    stage.turn("dream")
    assert stage.hp(FOE) == 80


def test_any_move_calls_one_some_creature_can_learn(lab):
    from asteria.rpg.characters.pets import PetMove

    stage = lab(species={"dd": {"learnset": [PetMove("hit", 1)]}})
    stage.db.encounters.clear()
    for species_id in list(stage.db.pet_species):
        if species_id not in ("aa", "bb", "cc", "dd"):
            del stage.db.pet_species[species_id]
    stage.move("whim", calls="any_move")
    stage.start(mine=("whim",))
    assert said(stage.turn("whim"), "AA used Hit") and stage.hp(FOE) == 90


def test_a_mimicked_move_is_there_until_the_battle_ends(lab):
    stage = lab()
    stage.move("mimic", copies="move")
    stage.start(mine=("mimic", "wait"), foe=("hit",))
    stage.turn("wait")
    stage.turn("mimic")
    assert stage.game.battle.member(MINE).ability_ids == ("hit", "wait")
    pet = stage.game.pet_of_member(MINE)
    stage.game.leave_battle("ended")
    assert pet.moves == ["mimic", "wait"]


def test_a_sketched_move_is_there_for_good(lab):
    stage = lab()
    stage.move("sketch", copies="move_for_good")
    stage.start(mine=("sketch", "wait"), foe=("hit",))
    stage.turn("wait")
    stage.turn("sketch")
    assert stage.game.pet_of_member(MINE).moves == ["hit", "wait"]


def test_taking_the_foe_s_form_lasts_until_it_leaves(lab):
    stage = lab(species={"bb": {"tags": ["type.water"], "stats": {"attack": 90}},
                         "aa": {"tags": ["type.plain"]}})  # fmt: skip
    stage.move("become", copies="form")
    stage.start(mine=("become",), foe=("hit",), bench=[("cc", ("wait",))])
    stage.turn("become")
    game, subject = stage.game, stage.game.battle.member(MINE).subject
    assert game.battle.member(MINE).ability_ids == ("hit",)
    assert subject.tags.contains("type.water") and not subject.tags.contains("type.plain")
    assert subject.stats.get("attack") == 90 and game.shape_of(MINE) == "bb"
    assert stage.hp(MINE) == 90 and game.pet_of_member(MINE).species_id == "aa"
    stage.turn(("switch", "pet:cc#1"))
    assert game.shape_of(MINE) == "aa" and game.battle.member(MINE).ability_ids == ("become",)
    assert subject.stats.get("attack") == 50 and subject.tags.contains("type.plain")


# -- held items ---------------------------------------------------------------------------------
def _with_items(stage):
    for passive_id, stat in (("claw_power", "attack"),):
        stage.db.passives[passive_id] = PassiveDefinition.from_data(
            {
                **PassiveDefinition(passive_id, tags=["sharp"]).to_data(),
                "modifiers": [
                    {
                        "modifier_id": "more",
                        "stat": stat,
                        "operation": "add",
                        "value": 25.0,
                        "priority": 0,
                        "required_tags": [],
                        "blocked_tags": [],
                    }
                ],
            }
        )
    stage.db.items["claw"] = ItemDefinition("claw", "Claw", held_passive_id="claw_power")
    stage.db.items["berry"] = ItemDefinition("berry", "Berry")


@pytest.mark.parametrize(
    ("what", "mine_after", "foe_after"), [("take", "claw", ""), ("remove", "", "")]
)
def test_a_held_item_can_be_taken_or_knocked_away(lab, what, mine_after, foe_after):
    stage = lab()
    _with_items(stage)
    stage.move("grab", held_item=what)
    stage.start(mine=("grab",), foe_item="claw")
    attack = {m: stage.game.battle.member(m).subject.stats.get("attack") for m in (MINE, FOE)}
    assert attack == {MINE: 50, FOE: 75}
    assert said(stage.turn("grab"), "Claw")
    game = stage.game
    assert game.unit_record(MINE).held_item_id == mine_after
    assert game.unit_record(FOE).held_item_id == foe_after
    foe = game.battle.member(FOE).subject
    assert foe.stats.get("attack") == 50 and not foe.tags.contains("sharp")
    assert game.battle.member(MINE).subject.tags.contains("held.claw") == bool(mine_after)


def test_swapped_items_and_a_knocked_away_one_of_the_player_s_comes_back(lab):
    stage = lab()
    _with_items(stage)
    stage.move("swap", held_item="swap")
    stage.move("knock", held_item="remove")
    stage.start(mine=("swap",), foe=("knock",), foe_item="claw",
                prepare=lambda pets: setattr(pets[0], "held_item_id", "berry"))  # fmt: skip
    pet = stage.game.pet_of_member(MINE)
    stage.turn("swap")  # it has the claw, then loses it
    assert pet.held_item_id == "" and stage.game.unit_record(FOE).held_item_id == "berry"
    stage.game.leave_battle("ended")
    assert pet.held_item_id == "claw"


# -- later --------------------------------------------------------------------------------------
def test_a_blow_foreseen_lands_on_whoever_stands_there_then(lab):
    stage = lab()
    stage.move("doom", 30, tags=["far"])
    stage.move("foresee", later_ability="doom", later_rounds=2)
    stage.start(mine=("wait",), foe=("foresee",), bench=[("cc", ("wait",))])
    stage.turn("wait")
    assert said(stage.turn("wait"), "But it failed!")  # one is on its way already
    lines = stage.turn(("switch", "pet:cc#1"))
    assert said(lines, "Doom took effect")
    assert (stage.hp(MINE), stage.hp("pet:cc#1")) == (100, 70)


def test_a_wish_is_for_the_place_not_for_the_wisher(lab):
    stage = lab()
    heal = {"mode": "selected", "effect": change(HP, f'source.maximum("{HP}") / 2')}
    stage.move("granted", aims="self", effects=[heal])
    stage.move("wish", aims="self", later_ability="granted", later_rounds=1)
    stage.start(mine=("wish",), bench=[("cc", ("wait",))],
                prepare=lambda pets: [p.resources.update({HP: 20.0}) for p in pets])  # fmt: skip
    stage.turn("wish")
    stage.turn(("switch", "pet:cc#1"))
    assert (stage.hp(MINE), stage.hp("pet:cc#1")) == (20, 70)


# -- traits, held items, triggers ---------------------------------------------------------------
def _trait(stage, trait_id, **fields):
    stage.db.passives[trait_id] = PassiveDefinition(trait_id, **fields)


def test_a_trait_answers_to_coming_in(lab):
    stage = lab(counters={"stage.attack": (-6, 6, 0)},
                settings={"counters": {"stage.attack": "attack"}})  # fmt: skip
    _trait(stage, "menace")
    lower = {"mode": "selected", "effect": change("stage.attack", -1)}
    stage.move("menacing", effects=[lower])
    stage.react("menace", "entered", target_selector="opponents_of_reactor",
                ability_id="menacing", reactor_tags=["trait.menace"],
                message="{name} glares!")  # fmt: skip
    stage.start(foe_trait="menace", bench=[("cc", ("wait",))])
    assert said(stage.opening, "BB glares!") and said(stage.opening, "fell!")
    assert not said(stage.opening, "used Menacing")
    assert stage.value(MINE, "stage.attack") == -1
    stage.turn(("switch", "pet:cc#1"))
    assert stage.value("pet:cc#1", "stage.attack") == 0  # it answers to its own coming only


def test_a_berry_is_eaten_once_when_low(lab):
    stage = lab()
    _with_items(stage)
    heal = {"mode": "selected", "effect": change(HP, 30)}
    stage.move("eat", aims="self", effects=[heal])
    stage.react("berry", "turn_settled", ability_id="eat", reactor_tags=["held.berry"],
                condition=f'source.ratio("{HP}") <= 0.5', uses_held_item=True,
                message="{name} ate its {item}!")  # fmt: skip
    stage.move("smash", 60)
    stage.start(foe=("smash",), prepare=lambda pets: setattr(pets[0], "held_item_id", "berry"))
    lines = stage.turn("hit")
    assert said(lines, "AA ate its Berry!")
    assert stage.hp(MINE) == 70 and stage.game.unit_record(MINE).held_item_id == ""


def test_an_answer_to_being_struck_gives_its_state_and_needs_no_move_of_its_own(lab):
    stage = lab()
    _trait(stage, "spark")
    stage.state("numb")
    stage.move("sparking", **gives("numb"))
    stage.react("spark", "after_action", "event_targets", ability_id="sparking",
                reactor_tags=["trait.spark"], require_can_act=False)  # fmt: skip
    stage.start(foe_trait="spark")
    stage.turn("hit")
    assert stage.states(MINE) == ["numb"]


def test_an_answer_that_did_not_roll_its_chance_does_not_come(lab):
    stage = lab()
    stage.state("numb")
    stage.move("sparking", **gives("numb"))
    stage.react("spark", "after_action", "event_targets", ability_id="sparking", chance=0.0)
    stage.start()
    stage.turn("hit")
    assert stage.states(MINE) == []


def test_the_end_of_a_round_a_state_and_a_fall_can_be_answered(lab):
    stage = lab()
    _trait(stage, "leftovers")
    heal = {"mode": "selected", "effect": change(HP, 6)}
    stage.state("burnt")
    stage.move("mend", aims="self", effects=[heal])
    stage.move("scald", **gives("burnt"))
    stage.move("revenge", 25)
    stage.react("mend", "round_settled", ability_id="mend", reactor_tags=["trait.leftovers"])
    stage.react("share", "state_applied", target_selector="event_targets", ability_id="scald",
                required_tags=["state.burnt"], allow_self=True)  # fmt: skip
    stage.react("last", "fell", target_selector="event_targets", ability_id="revenge",
                require_can_act=False)  # fmt: skip
    stage.start(mine=("scald", "hit"), foe_trait="leftovers", foe_bench=[("cc", ("wait",))])
    stage.game.battle.member(FOE).subject.resources.set_current(HP, 50)
    stage.turn("scald")
    assert stage.hp(FOE) == 56 and stage.states(MINE) == ["burnt"]  # shared with who gave it
    stage.game.battle.member(FOE).subject.resources.set_current(HP, 1)
    stage.turn("hit")
    assert stage.hp(MINE) == 75


def test_a_passive_s_own_trigger_fires(lab):
    stage = lab()
    loss = Effect("thorns", [EffectOperation("resource_delta", HP, -7)])
    _trait(stage, "thorny", triggers=[GameplayTrigger("thorns", "on_damaged", effects=[loss])])
    stage.start(foe_trait="thorny")
    stage.turn("hit")
    assert (stage.hp(MINE), stage.hp(FOE)) == (93, 90)


# -- obeying, running, the stand-in -------------------------------------------------------------
def test_a_creature_above_what_the_player_may_lead_does_as_it_likes(lab):
    stage = lab(obedience=[{"switch": "", "level": 5}], obey_outsiders_only=False,
                disobey_chance=1.0)  # fmt: skip
    stage.start(mine=("hit", "wait"))
    for _ in range(6):
        lines = stage.turn("hit")
        assert said(lines, "ignored") or said(lines, "won't obey")
        assert not said(lines, "AA used Hit")
    assert stage.hp(FOE) == 100


def test_a_wild_foe_may_run_on_its_turn(lab):
    stage = lab()
    stage.start(foe_flee="choose(rounds >= 2, 1, 0)")
    stage.turn("hit")
    assert stage.game.battle is not None
    assert said(stage.turn("hit"), "fled!")
    assert stage.game.battle is None and stage.game.last_battle_outcome == "foe_fled"


def test_a_stand_in_fights_in_the_player_s_place_with_the_items_at_hand(lab):
    from asteria.rpg.characters.pets import PetMove

    stage = lab(species={"dd": {"learnset": [PetMove("bait", 1)]}})
    stage.move("bait")
    inventory = stage.game.save.rpg_state.inventory
    inventory.add("pet_ball", 2)
    inventory.add("great_ball", 2)
    stage.start(foe=("wait",), stand_in_species_id="dd", usable_items=["great_ball"])
    game = stage.game
    assert game.stage_ids("heroes") == ("stand_in:dd",)
    screen = stage.screen.screen
    screen.pocket = 1
    assert [item for item, _count in screen._bag_items()] == ["great_ball"]
    assert said(stage.turn("bait"), "used Bait")
    owned = len(game.pets())
    game.leave_battle("ran")
    assert len(game.pets()) == owned


# -- what is won --------------------------------------------------------------------------------
def test_the_points_of_a_foe_go_to_those_who_stood_against_it(lab, monkeypatch):
    stage = lab(exp_per_foe=True, exp_fainted=False, exp_divisor=1.0)
    stage.move("smash", 200)
    stage.start(mine=("smash",), bench=[("cc", ("smash",))], foe_bench=[("cc", ("wait",))])
    stage.turn("smash")
    stage.turn(("switch", "pet:cc#1"))
    points = {}
    game = stage.game
    gains = game._pet_gains

    def noted(pet, species, amount):
        points[pet.instance_id] = amount
        return gains(pet, species, amount)

    monkeypatch.setattr(game, "_pet_gains", noted)
    stage.turn("smash")
    # 50 x level 10 a foe: the first foe's all for aa, the second one's halved
    assert points == {"aa#1": 750, "cc#1": 250}


def test_a_move_s_command_takes_a_number_from_its_user(lab):
    stage = lab()
    stage.move("payday", 5, commands=[{"command": "CHANGE_CURRENCY",
                                       "args": {"currency_id": "gold",
                                                "amount": "=source.level * 5"}}])  # fmt: skip
    stage.start(mine=("payday",))
    purse = stage.game.save.rpg_state.currencies
    before = purse.get("gold", 0)
    stage.turn("payday")
    assert purse.get("gold", 0) == before + 50


def test_weather_set_for_some_rounds_ends_without_any_screen_settings(lab):
    stage = lab()
    stage.start()
    stage.game.set_battle_weather("rain", turns=2)
    stage.turn("hit")
    assert stage.game.battle_weather() is not None
    stage.turn("hit")
    assert stage.game.battle_weather() is None


def test_side_state_copies_never_run_out_by_themselves(lab):
    stage = lab()
    stage.state("screen", 5)
    stage.move("raise", aims="self", **gives("screen", "own_side"))
    stage.start(mine=("raise",))
    stage.turn("raise")
    copy = stage.game.battle.member(MINE).subject.states.get("screen")
    assert copy.remaining > 1e6


# -- two a side ---------------------------------------------------------------------------------
def test_two_a_side_a_move_sends_its_user_back_and_the_round_goes_on(lab):
    stage = lab()
    stage.move("dash", 10, switches="user")
    stage.start(
        mine=("dash",),
        bench=[("cc", ("hit",)), ("dd", ("hit",))],
        foe_bench=[("cc", ("wait",))],
        hero_slots=2,
        foe_slots=2,
    )
    game, screen = stage.game, stage.screen
    assert game.stage_ids("heroes") == (MINE, "pet:cc#1")
    screen.screen.choose(("move", "dash", ("enemies", 0)))
    screen.read()
    screen.screen.choose(("move", "hit", ("enemies", 0)))
    screen.read()
    assert screen.screen.phase == "party"
    screen.press("move_down", "move_down", "confirm")
    screen.read()
    assert game.stage_places("heroes") == ("pet:dd#1", "pet:cc#1")
    assert stage.hp(FOE) == 80  # the partner's blow came after the change


def test_two_a_side_a_rampage_asks_only_the_other_one(lab):
    stage = lab()
    stage.state("rampaging", 3, policy={"move_limit": "goes_on", "battle_only": True,
                                        "tick_trigger": "rpg.battle.turn_ended"})  # fmt: skip
    stage.move("thrash", 5, **gives("rampaging", "self"))
    stage.start(mine=("thrash",), bench=[("cc", ("wait",))], foe_bench=[("cc", ("wait",))],
                hero_slots=2, foe_slots=2)  # fmt: skip
    screen = stage.screen
    screen.screen.choose(("move", "thrash", ("enemies", 0)))
    screen.read()
    screen.screen.choose(("move", "wait", ("enemies", 0)))
    screen.read()
    assert screen.screen._actor() == "pet:cc#1"
    assert screen.screen.choices[MINE] == ("move", "thrash")


def test_two_a_side_a_screen_is_on_both(lab):
    stage = lab()
    stage.state("screen", 3)
    stage.move("raise", aims="self", **gives("screen", "own_side"))
    stage.start(mine=("raise",), bench=[("cc", ("wait",))], foe_bench=[("cc", ("wait",))],
                hero_slots=2, foe_slots=2)  # fmt: skip
    stage.game.use_ability(MINE, "raise")
    assert stage.states(MINE) == stage.states("pet:cc#1") == ["screen"]
    assert stage.states(FOE) == []
