"""The turning points of an encounter: when they come, what they change, how they can end the
battle, and how the screen tells them."""

from __future__ import annotations

import pytest
from creature_stage import HP, Screen, health, load, no_dice, pool, set_health, tougher

from asteria.gameplay.abilities import AbilityDefinition
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember
from asteria.rpg.enemies.encounter_parts import EncounterPhase, encounter_words

FOE, MINE = "cub:1", "pet:cub#1"


@pytest.fixture
def trial(monkeypatch):
    project, game = load(monkeypatch)
    for species in ("cub", "wolf"):
        game.add_pet(species, level=10)
    return project, game


def _add(project, *phases, members=None, **fields):
    project.rpg_database.encounters.pop("boss", None)
    project.rpg_database.add_encounter(
        EncounterDefinition(
            "boss",
            members=members or [EncounterMember(pet_species_id="cub", level=5)],
            battle_phases=phases,
            **fields,
        )
    )
    assert project.rpg_database.reference_errors() == []


def _start(project, game, *phases, **fields):
    _add(project, *phases, **fields)
    game.start_encounter("boss")
    game.drain_battle_log()


# -- the data ----------------------------------------------------------------------------------
def test_a_phase_writes_only_what_it_sets_and_is_checked(trial):
    project, _game = trial
    assert EncounterPhase("a", below=0.5).to_data() == {
        "phase_id": "a",
        "below": 0.5,
        "lines": [],
    }
    full = EncounterPhase(
        "b", foe=1, below=0.5, hold=True, from_round=2, fallen=1, when_switch="s",
        lines=["Now!"], music="m", pet_species_id="wolf", moves=["pet_shot"],
        gain_states=["haste"], lose_states=["poison"], heal=0.2,
        resource_changes={"technique": 2},
        sets_switch="x", commands=[{"command": "give_item", "args": {"item_id": "elixir"}}],
        ending="won",
    )  # fmt: skip
    assert EncounterPhase.from_data(full.to_data()) == full
    with pytest.raises(ValueError):
        EncounterPhase("c", ending="draw")
    with pytest.raises(ValueError):
        EncounterDefinition(
            "x",
            members=[EncounterMember("slime")],
            battle_phases=[EncounterPhase("a"), EncounterPhase("a")],
        )
    db = project.rpg_database
    db.add_encounter(
        EncounterDefinition(
            "x",
            members=[EncounterMember(pet_species_id="cub")],
            battle_phases=[EncounterPhase("a", pet_species_id="nobody")],
        )
    )
    assert any("nobody" in error for error in db.reference_errors())


# -- when --------------------------------------------------------------------------------------
def _phases_run(game):
    return [e.data["phase_id"] for e in game.drain_battle_log() if e.kind == "phase"]


def test_a_phase_comes_once_at_its_share_of_health(trial):
    project, game = trial
    _start(project, game, EncounterPhase("half", below=0.5, heal=0.25))
    tougher(game, 100.0)
    set_health(game, FOE, 60)
    game.end_turn()
    assert _phases_run(game) == []
    set_health(game, FOE, 50)
    game.end_turn()
    assert _phases_run(game) == ["half"] and health(game, FOE) == 75
    set_health(game, FOE, 10)
    game.end_turn()
    assert _phases_run(game) == [] and health(game, FOE) == 10


def test_held_health_cannot_be_struck_past_the_phase(trial):
    project, game = trial
    _start(project, game, EncounterPhase("half", below=0.5, hold=True))
    top = health(game, FOE)
    pool(game, FOE).change(HP, -1000)
    assert health(game, FOE) == int(top * 0.5)
    game.end_turn()
    assert _phases_run(game) == ["half"]
    pool(game, FOE).change(HP, -1000)  # from now on it can fall
    assert health(game, FOE) == 0


def test_held_health_stops_a_real_blow_too(trial):
    project, game = trial
    data = project.gameplay_library.abilities.require("pet_shot").to_data()
    data["effects"][0]["effect"]["operations"][0]["value"]["terms"][0]["coefficient"] = -50.0
    project.gameplay_library.abilities._definitions["pet_shot"] = AbilityDefinition.from_data(data)
    _start(project, game, EncounterPhase("half", below=0.5, hold=True))
    top = health(game, FOE)
    game.use_ability(MINE, "pet_shot", (FOE,))
    assert health(game, FOE) == int(top * 0.5)
    game.end_turn()
    assert _phases_run(game) == ["half"]
    while game.active_enemy_ids():
        game.use_ability(MINE, "pet_shot", (FOE,))
    assert health(game, FOE) == 0


def test_a_phase_by_round_by_fallen_and_by_switch(trial):
    project, game = trial
    _start(
        project, game,
        EncounterPhase("third", from_round=3),
        EncounterPhase("one_down", fallen=1),
        EncounterPhase("told", when_switch="boss_told"),
        members=[EncounterMember(pet_species_id="cub", level=5, count=2)],
        foe_slots=1,
    )  # fmt: skip
    game.run_battle_phases()
    assert _phases_run(game) == []
    game.plan_round({})
    game.close_round()
    assert _phases_run(game) == []  # round two is being chosen
    game.plan_round({})
    game.close_round()
    assert _phases_run(game) == ["third"]
    game.save.event_context.set_switch("boss_told", True)
    game.run_battle_phases()
    assert _phases_run(game) == ["told"]
    set_health(game, FOE, 0)
    game.end_turn()
    assert _phases_run(game) == ["one_down"]


def test_a_phase_about_one_foe_waits_until_it_is_out(trial):
    project, game = trial
    members = [EncounterMember(pet_species_id="cub", level=5),
               EncounterMember(pet_species_id="wolf", level=5, reserve=True)]  # fmt: skip
    _start(project, game, EncounterPhase("second", foe=2, below=1.0), members=members)
    game.run_battle_phases()
    assert _phases_run(game) == []
    set_health(game, FOE, 0)
    game.end_turn()
    game.run_battle_phases()
    assert _phases_run(game) == ["second"]


# -- what --------------------------------------------------------------------------------------
def test_a_phase_changes_moves_states_and_runs_commands(trial):
    project, game = trial
    _start(
        project, game,
        EncounterPhase(
            "half", below=0.5, moves=("pet_volley",), gain_states=("haste",),
            lose_states=("poison",), sets_switch="angry",
            commands=[{"command": "GIVE_ITEM", "args": {"item_id": "elixir", "quantity": 2}}],
        ),
    )  # fmt: skip
    game.battle.apply_state("poison", FOE, FOE)
    set_health(game, FOE, 1)
    had = game.save.rpg_state.inventory.count("elixir")
    game.run_battle_phases()
    member = game.battle.member(FOE)
    assert tuple(member.ability_ids) == ("pet_volley",)
    assert member.subject.states.get("haste") is not None
    assert member.subject.states.get("poison") is None
    assert game.save.event_context.get_switch("angry")
    assert game.save.rpg_state.inventory.count("elixir") == had + 2


def test_a_foe_takes_another_form_with_its_share_of_health(trial):
    project, game = trial
    _start(project, game, EncounterPhase("turn", below=0.5, pet_species_id="wolf"))
    top = pool(game, FOE).maximum(HP)
    set_health(game, FOE, round(top * 0.5))
    share = health(game, FOE) / top
    game.run_battle_phases()
    assert game.foe_record(FOE).species_id == "wolf"
    new_top = pool(game, FOE).maximum(HP)
    assert new_top != top and health(game, FOE) == round(share * new_top)


# -- the ending --------------------------------------------------------------------------------
def test_a_battle_won_by_a_turning_point_pays_as_usual(trial):
    project, game = trial
    _start(project, game, EncounterPhase("enough", below=0.3, ending="won"))
    before = game.party_pets()[0].experience
    level = game.party_pets()[0].level
    set_health(game, FOE, 1)
    game.run_battle_phases()
    assert not game.side_standing("enemies")
    game.finish_victory()
    pet = game.party_pets()[0]
    assert pet.level > level or pet.experience > before


def test_a_battle_can_just_stop(trial):
    project, game = trial
    _start(project, game, EncounterPhase("enough", from_round=2, ending="ended"))
    game.plan_round({})
    game.close_round()
    assert game.battle is None and game.mode == "field"
    assert game.last_battle_outcome == "ended"


def test_a_battle_can_be_lost_by_a_turning_point(trial):
    project, game = trial
    _start(project, game, EncounterPhase("swept", from_round=2, ending="lost"))
    game.plan_round({})
    game.close_round()
    assert not game.side_standing("heroes") and game.side_standing("enemies")


# -- told on the screen ------------------------------------------------------------------------
@pytest.fixture
def play(trial):
    project, game = trial
    opened = []

    def begin(*phases, settings=None, **fields):
        _add(project, *phases, **fields)
        stage = Screen(project, game, settings)
        opened.append(stage)
        stage.start("boss")
        return stage

    yield begin
    for stage in opened:
        stage.close()


def test_the_lines_come_before_the_next_choice_and_the_new_form_after_them(play, monkeypatch):
    stage = begin = play(
        EncounterPhase("open", from_round=1, lines=["It is watching you."]),
        EncounterPhase("turn", below=0.6, hold=True, lines=["{name} is changing!"],
                       pet_species_id="wolf"),
    )  # fmt: skip
    lines = stage.read()
    assert lines[-1] == "It is watching you."
    screen, game = begin.screen, begin.game
    no_dice(monkeypatch, game)
    set_health(game, FOE, 13)  # the floor is 11: the next blow reaches it
    stage.press("confirm", "confirm")
    names = set()
    for _ in range(4000):
        if screen.phase == "command" and not screen.steps:
            break
        stage.frame("confirm")
        names.add((screen._shown_name(FOE), screen._species_key(FOE)))
    assert "Wild Cub is changing!" in stage.lines
    assert names == {("Cub", "cub"), ("Wolf", "wolf")}  # its old look until then
    assert not screen.forms and screen._shown_name(FOE) == "Wolf"


@pytest.mark.parametrize(
    ("ending", "outcome", "defeated"),
    [("won", "won", False), ("ended", "ended", False), ("lost", "lost", True)],
)
def test_the_screen_closes_when_a_turning_point_ends_the_battle(play, ending, outcome, defeated):
    stage = play(EncounterPhase("end", from_round=2, lines=["Enough!"], ending=ending))
    stage.read()
    tougher(stage.game)
    stage.press("confirm", "confirm")
    lines = stage.read()
    assert "Enough!" in lines and stage.screen.done
    assert stage.screen.defeated is defeated
    assert stage.game.last_battle_outcome == outcome


def test_a_battle_of_several_can_end_by_a_turning_point(play):
    stage = play(
        EncounterPhase("end", from_round=2, lines=["They run off."], ending="won"),
        members=[EncounterMember(pet_species_id="cub", level=5, count=2)],
        hero_slots=2,
        foe_slots=2,
    )
    stage.read()
    tougher(stage.game)
    for _ in range(2):
        stage.press("confirm", "confirm", "confirm")
        lines = stage.read()
    assert "They run off." in lines and stage.screen.done
    assert stage.game.last_battle_outcome == "won"


def test_an_encounters_own_words_are_said_in_the_players_language(monkeypatch):
    project, game = load(monkeypatch)
    game.add_pet("cub", level=10)
    _add(
        project,
        EncounterPhase("late", from_round=1, lines=["Now!", "{name} roars."]),
        members=[EncounterMember(pet_species_id="cub", level=5, nickname="Fang")],
        guests=[EncounterMember(pet_species_id="wolf", level=5, nickname="Boulder")],
        guest_name="Ranger Oda",
        hero_slots=2,
    )
    words = encounter_words(project.rpg_database.encounters["boss"])
    assert words == {
        "data.encounter.boss.guest_name": "Ranger Oda",
        "data.encounter.boss.member1.nickname": "Fang",
        "data.encounter.boss.guest1.nickname": "Boulder",
        "data.encounter.boss.phase.late.line1": "Now!",
        "data.encounter.boss.phase.late.line2": "{name} roars.",
    }
    table = project.rpg_database.locale_tables["zh-TW"]
    said = {key: f"<{text}>" for key, text in words.items()}
    monkeypatch.setitem(
        project.rpg_database.locale_tables,
        "zh-TW",
        type(table)(table.locale, entries={**dict(table.entries), **said}),
    )
    screen = Screen(project, game)
    try:
        screen.game.set_locale("zh-TW")
        screen.start("boss")
        lines = " ".join(screen.read()).replace(" ", "")
        for text in ("<Fang>", "<RangerOda>", "<Boulder>", "<Now!>"):
            assert text in lines
        assert "roars.>" in lines and "{name}" not in lines
        assert screen.game.encounter_word("plain", "nothing") == "plain"
    finally:
        screen.close()
