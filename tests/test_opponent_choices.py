"""What trained foes do besides their moves: calling a creature back (``move_ai.switch_*``) and
using the items an encounter gives them."""

from __future__ import annotations

import pytest
from creature_stage import HP, Screen, health, load, pool, set_health, tougher

from asteria.gameplay.effects import Effect
from asteria.rpg.battle.opponent_choice import switch_rules_of
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
from asteria.rpg.enemies.encounter_parts import EncounterItem
from asteria.rpg.items.definitions import ItemDefinition

MINE = "pet:cub#1"


def _foe(species="cub", **fields):
    fields.setdefault("level", 5)
    return EncounterMember(pet_species_id=species, **fields)


@pytest.fixture
def trial(monkeypatch):
    project, game = load(monkeypatch)
    for species in ("cub", "wolf"):
        game.add_pet(species, level=10)
    heal = {
        "schema": "asteria.effect",
        "version": 1,
        "effect_id": "tonic.use",
        "operations": [{"kind": "resource_delta", "target": HP, "value": 20.0}],
        "required_tags": [],
        "blocked_tags": [],
    }
    project.rpg_database.items["tonic"] = ItemDefinition(
        "tonic", "Tonic", use_effects=[Effect.from_data(heal)]
    )
    return project, game


def _start(project, game, members=None, **fields):
    project.rpg_database.encounters.pop("trained", None)
    project.rpg_database.add_encounter(
        EncounterDefinition("trained", members=members or [_foe(), _foe("wolf", reserve=True)],
                            **fields)
    )  # fmt: skip
    assert project.rpg_database.reference_errors() == []
    game.start_encounter("trained")
    game.drain_battle_log()


def _round(game, mine=None):
    """One round where the player's creature only waits (or uses ``mine``)."""
    game.plan_round({MINE: mine})
    for _ in range(6):
        actor = game.current_turn_actor(new_round=False)
        if actor is None or game.battle is None:
            break
        if game.game_plays(actor):
            game.enemy_act(actor)
        elif mine:
            game.use_ability(actor, mine)
        game.end_turn()
    if game.battle is not None:
        game.close_round()
        game.battle.scheduler.start_next_round()
    return game.drain_battle_log()


def _kinds(log):
    return [e.kind for e in log]


# -- the data ----------------------------------------------------------------------------------
def test_an_item_of_an_encounter_round_trips_and_is_checked(trial):
    project, _game = trial
    item = EncounterItem("tonic", count=2, below=0.25, ailing=True, chance=0.5)
    assert EncounterItem.from_data(item.to_data()) == item
    assert EncounterItem("tonic").to_data() == {"item_id": "tonic", "count": 1, "below": 0.3}
    for wrong in ({"count": 0}, {"below": 2}, {"chance": -1}):
        with pytest.raises(ValueError):
            EncounterItem("tonic", **wrong)
    db = project.rpg_database
    db.add_encounter(
        EncounterDefinition("x", members=[_foe()], foe_items=[EncounterItem("no_such")])
    )
    assert any("no_such" in error for error in db.reference_errors())


def test_the_switch_rules_are_properties_of_the_encounter():
    assert switch_rules_of(()) == (False, False, 3)
    tags = ("move_ai.switch_matchup", "move_ai.switch_hurt", "move_ai.switch_limit:1")
    assert switch_rules_of(tags) == (True, True, 1)


# -- changes -----------------------------------------------------------------------------------
def _about_to_fall(game):
    tougher(game)
    set_health(game, "cub:1", 1)


def test_a_foe_about_to_fall_is_called_back_before_any_move(trial):
    project, game = trial
    _start(project, game, tags=("move_ai.switch_hurt",))
    _about_to_fall(game)
    _round(game)  # it came in this round: it may leave from the next one on
    set_health(game, "cub:1", 1)
    before = game.stage_ids("enemies")
    log = _round(game, "pet_shot")
    assert before == ("cub:1",) and game.stage_ids("enemies") == ("wolf:2",)
    kinds = [k for k in _kinds(log) if k in ("switched", "action")]
    assert kinds[0] == "switched"
    assert health(game, "cub:1") == 1  # the blow fell on the one that came in


def test_a_foe_without_the_rule_stays(trial):
    project, game = trial
    _start(project, game)
    _about_to_fall(game)
    _round(game)
    set_health(game, "cub:1", 1)
    _round(game)
    assert game.stage_ids("enemies") == ("cub:1",)


def test_a_badly_matched_foe_changes_for_a_better_one_and_only_so_often(trial, monkeypatch):
    project, game = trial
    _start(project, game, tags=("move_ai.switch_matchup", "move_ai.switch_limit:1"))
    tougher(game)
    worth = {"cub:1": -0.6, "wolf:2": 0.3}
    monkeypatch.setattr(
        "asteria.rpg.battle.opponent_choice.match_value", lambda _g, m, _o: worth[m]
    )
    _round(game)
    _round(game)
    assert game.stage_ids("enemies") == ("wolf:2",)
    worth.update({"cub:1": 0.3, "wolf:2": -0.6})
    for _ in range(3):
        _round(game)
    assert game.stage_ids("enemies") == ("wolf:2",)  # its one change is spent


def test_a_held_foe_cannot_be_called_back(trial, monkeypatch):
    project, game = trial
    _start(project, game, tags=("move_ai.switch_hurt",))
    _about_to_fall(game)
    _round(game)
    set_health(game, "cub:1", 1)
    monkeypatch.setattr(game, "held_on_stage", lambda member_id: True)
    _round(game)
    assert game.stage_ids("enemies") == ("cub:1",)


# -- items -------------------------------------------------------------------------------------
def test_a_foe_uses_its_item_when_low_and_only_as_many_as_it_has(trial):
    project, game = trial
    _start(project, game, foe_items=[EncounterItem("tonic", count=1, below=0.5)])
    tougher(game, 100.0)
    assert "foe_item" not in _kinds(_round(game))  # in good health it fights
    set_health(game, "cub:1", 30)
    log = _round(game)
    entry = next(e for e in log if e.kind == "foe_item")
    assert entry.member_id == "cub:1" and entry.data == {"item": "tonic"}
    assert health(game, "cub:1") == 50  # and it did not use a move as well
    assert not any(e.kind == "action" and e.member_id == "cub:1" for e in log)
    set_health(game, "cub:1", 30)
    assert "foe_item" not in _kinds(_round(game))
    assert game.save.rpg_state.inventory.count("tonic") == 0  # never the player's bag


def test_an_item_for_ailments_waits_for_one(trial):
    project, game = trial
    _start(project, game, foe_items=[EncounterItem("antidote", below=0.0, ailing=True)])
    tougher(game)
    assert "foe_item" not in _kinds(_round(game))
    game.battle.apply_state("poison", "cub:1", "cub:1")
    states = game.battle.member("cub:1").subject.states
    assert states.get("poison") is not None
    log = _round(game)
    assert next(e for e in log if e.kind == "foe_item_done").data["cured"] == ("poison",)
    assert states.get("poison") is None


def test_the_same_battle_makes_the_same_choices(trial):
    project, game = trial

    def played():
        _start(project, game, foe_items=[EncounterItem("tonic", count=3, below=0.9, chance=0.5)])
        tougher(game, 100.0)
        out = []
        for _ in range(5):
            set_health(game, "cub:1", 40)
            out.append([(e.kind, str(e.member_id)) for e in _round(game)])
        game.leave_battle("ended")
        return out

    assert played() == played()


# -- told on the screen ------------------------------------------------------------------------
def test_the_story_tells_of_the_change_and_the_item(trial):
    project, game = trial
    project.rpg_database.add_encounter(
        EncounterDefinition(
            "trained",
            members=[_foe(), _foe("wolf", reserve=True)],
            tags=("no_capture", "no_escape", "move_ai.switch_hurt"),
            foe_items=[EncounterItem("tonic", below=0.3)],
        )
    )
    title = {"title": "RANGER", "name": "ODA"}
    stage = Screen(project, game, {"trainers": {"trained": title}})
    try:
        stage.start("trained")
        stage.read()
        game = stage.game
        tougher(game, 100.0)
        set_health(game, "cub:1", 25)
        stage.press("confirm", "confirm")
        lines = stage.read()
        assert "RANGER ODA used Tonic!" in lines
        assert "Foe Cub's HP was restored." in lines
        pool(game, "cub:1").get(HP).set_maximum(1000.0)
        set_health(game, "cub:1", 1)
        stage.press("confirm", "confirm")
        lines = stage.read()
        assert "RANGER ODA withdrew Cub!" in lines and "RANGER ODA sent out Wolf!" in lines
        assert stage.screen.visible["enemies"] == "wolf:2"
    finally:
        stage.close()
