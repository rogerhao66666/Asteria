"""Several creatures a side: the encounter's own number of places, guests, aiming, moves that
land on several, replacements, changes, the catch, and the screen's keys."""

from __future__ import annotations

import pytest
from creature_stage import HP, Screen, add_move, health, load, no_dice, pool, set_health, tougher

from asteria.rpg.battle.targeting import BattleTargetingDefinition
from asteria.rpg.enemies.definitions import EncounterDefinition, EncounterMember


def _foe(species="cub", **fields):
    fields.setdefault("level", 5)
    return EncounterMember(pet_species_id=species, **fields)


def _encounter(project, encounter_id, members, **fields):
    project.rpg_database.encounters.pop(encounter_id, None)
    project.rpg_database.add_encounter(
        EncounterDefinition(encounter_id, members=members, **fields)
    )
    assert project.rpg_database.reference_errors() == []
    return encounter_id


@pytest.fixture
def trial(monkeypatch):
    project, game = load(monkeypatch)
    for species, level in (("cub", 10), ("wolf", 10), ("cub", 9)):
        game.add_pet(species, level=level)
    return project, game


def _mine(game):
    return [m for m in game.stage_places("heroes") if m and not game.is_guest(m)]


# -- the data ----------------------------------------------------------------------------------
def test_an_encounter_writes_only_what_it_sets():
    plain = EncounterDefinition("a", members=[EncounterMember("slime")])
    assert set(plain.to_data()) == {"schema", "version", "encounter_id", "members", "tags"}
    full = EncounterDefinition(
        "b",
        members=[_foe()],
        hero_slots=2,
        foe_slots=1,
        guests=[_foe(nickname="Fen", reserve=True)],
    )
    assert EncounterDefinition.from_data(full.to_data()) == full
    assert full.to_data()["guests"][0]["nickname"] == "Fen"
    with pytest.raises(ValueError):
        EncounterDefinition("c", members=[_foe()], guests=[EncounterMember("slime")])
    with pytest.raises(ValueError):
        EncounterDefinition("c", members=[_foe()], hero_slots=-1)


def test_targeting_says_everyone_around_and_how_strong_on_several():
    plain = BattleTargetingDefinition("a")
    assert "exclude_actor" not in plain.to_data() and "spread_power" not in plain.to_data()
    around = BattleTargetingDefinition(
        "a", relation="any", selection_mode="all", maximum_targets=9, exclude_actor=True,
        spread_power=0.75,
    )  # fmt: skip
    assert BattleTargetingDefinition.from_data(around.to_data()) == around


def test_a_guest_or_an_item_the_project_lacks_is_a_reference_error(trial):
    project, _game = trial
    db = project.rpg_database
    db.add_encounter(EncounterDefinition("x", members=[_foe()], guests=[_foe("nobody")]))
    assert any("nobody" in error for error in db.reference_errors())


# -- the stage ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("hero_slots", "foe_slots", "mine", "foes"), [(2, 2, 2, 2), (1, 2, 1, 2), (2, 1, 2, 1)]
)
def test_an_encounter_sets_how_many_fight_on_each_side(trial, hero_slots, foe_slots, mine, foes):
    project, game = trial
    _encounter(project, "pair", [_foe(), _foe("wolf"), _foe()],
               hero_slots=hero_slots, foe_slots=foe_slots)  # fmt: skip
    game.start_encounter("pair")
    assert len(game.stage_ids("heroes")) == mine and len(game.stage_ids("enemies")) == foes
    assert len(game.bench_ids("enemies")) == 3 - foes
    game.leave_battle("ended")
    game.start_encounter("wild_cubs")  # the next one goes by the rules again: one each
    assert len(game.stage_ids("heroes")) == 1 and len(game.stage_ids("enemies")) == 1


def test_the_first_ones_able_to_fight_take_the_places(trial):
    project, game = trial
    _encounter(project, "pair", [_foe(), _foe()], hero_slots=2, foe_slots=2)
    game.party_pets()[0].resources = {HP: 0.0}
    game.start_encounter("pair")
    assert game.stage_places("heroes") == ("pet:wolf#1", "pet:cub#2")


def test_whoever_comes_in_takes_the_empty_place_and_a_change_takes_over_its_own(trial):
    project, game = trial
    _encounter(project, "pair", [_foe(), _foe("wolf"), _foe()], hero_slots=2, foe_slots=2)
    game.start_encounter("pair")
    first, second, third = "cub:1", "wolf:2", "cub:3"
    set_health(game, first, 0)
    game.end_turn()
    assert game.stage_places("enemies") == (third, second)
    a, b = game.stage_places("heroes")
    game.switch_pet(b, "pet:cub#2")
    assert game.stage_places("heroes") == (a, "pet:cub#2")


# -- guests ------------------------------------------------------------------------------------
def test_a_guest_fights_beside_the_player_for_this_battle_only(trial):
    project, game = trial
    _encounter(project, "helped", [_foe(), _foe()], foe_slots=2,
               guests=[_foe("wolf", level=8, nickname="Fen")])  # fmt: skip
    owned = len(game.pets())
    game.start_encounter("helped")
    assert game.stage_places("heroes") == ("pet:cub#1", "guest:wolf:1")
    assert game.stage_ids("heroes") == ("pet:cub#1",)  # the player's own only
    guest = game.unit_record("guest:wolf:1")
    assert guest.nickname == "Fen" and guest.level == 8
    tougher(game)
    game.plan_round({"pet:cub#1": None})
    before = health(game, "cub:1") + health(game, "cub:2")
    for _ in range(4):
        actor = game.current_turn_actor(new_round=False)
        if actor is None:
            break
        if game.game_plays(actor):
            game.enemy_act(actor)
        game.end_turn()
    assert health(game, "cub:1") + health(game, "cub:2") < before  # it struck a foe
    for foe in ("cub:1", "cub:2"):
        set_health(game, foe, 0)
    game.finish_victory()
    assert len(game.pets()) == owned


def test_the_battle_goes_on_while_a_guest_stands_and_a_waiting_one_takes_its_place(trial):
    project, game = trial
    _encounter(project, "helped", [_foe(), _foe()], hero_slots=2, foe_slots=2,
               guests=[_foe("wolf", level=8), _foe("cub", level=8, reserve=True)])  # fmt: skip
    game.start_encounter("helped")
    assert game.stage_places("heroes") == ("pet:cub#1", "guest:wolf:1")
    set_health(game, "guest:wolf:1", 0)
    game.end_turn()
    assert game.stage_places("heroes") == ("pet:cub#1", "guest:cub:2")
    assert not game.switch_needed("heroes")


# -- who a move lands on -----------------------------------------------------------------------
def _pair(project, game, **fields):
    _encounter(project, "pair", [_foe(), _foe("wolf")], hero_slots=2, foe_slots=2, **fields)
    game.start_encounter("pair")
    tougher(game)
    return (*_mine(game), "cub:1", "wolf:2")


def _hurt(game, members):
    return {m for m in members if health(game, m) < 500}


def test_a_move_lands_where_it_is_aimed_and_goes_to_the_next_when_that_one_is_gone(trial):
    project, game = trial
    a, b, first, second = _pair(project, game)
    assert game.target_choices(a, "pet_shot") == (first, second)
    assert game.aim(a, "pet_shot", ("enemies", 1)) == ((second,), False)
    set_health(game, second, 0)
    assert game.aim(a, "pet_shot", ("enemies", 1)) == ((first,), False)
    assert game.target_choices(a, "pet_shot") == ()  # one left: nothing to choose


def test_an_ally_can_be_aimed_at(trial):
    project, game = trial
    add_move(project, "lift", aims="ally")
    a, b, *_foes = _pair(project, game)
    assert set(game.target_choices(a, "lift")) == {a, b}
    assert game.aim(a, "lift", ("heroes", 1))[0] == (b,)


def test_a_blow_on_all_foes_or_everyone_around(trial, monkeypatch):
    project, game = trial
    no_dice(monkeypatch, game)
    everyone = _pair(project, game)
    a, b, first, second = everyone
    game.battle.set_member_abilities(a, ("pet_shot", "sweep", "quake", "scatter"))
    assert game.target_choices(a, "sweep") == () and game.target_choices(a, "quake") == ()
    game.use_ability(a, "sweep", game.aim(a, "sweep")[0])
    assert _hurt(game, everyone) == {first, second}
    whole = 500 - health(game, first)
    tougher(game)
    targets, _settled = game.aim(a, "quake")
    assert set(targets) == {b, first, second}
    game.use_ability(a, "quake", targets)
    assert _hurt(game, everyone) == {b, first, second}
    assert 500 - health(game, first) == pytest.approx(whole * 0.5, rel=0.2)  # spread


def test_a_move_that_picks_its_own_target_strikes_the_one_it_picked(trial, monkeypatch):
    project, game = trial
    no_dice(monkeypatch, game)
    everyone = _pair(project, game)
    a = everyone[0]
    game.battle.set_member_abilities(a, ("scatter",))
    for _ in range(6):
        tougher(game)
        targets, settled = game.aim(a, "scatter")
        assert settled and len(targets) == 1
        game.use_ability(a, "scatter", targets, settled=settled)
        assert _hurt(game, everyone) == set(targets)


def test_each_target_of_a_spread_blow_is_hit_or_missed_on_its_own(trial, monkeypatch):
    project, game = trial
    _a, _b, first, second = everyone = _pair(project, game)
    a = everyone[0]
    game.battle.set_member_abilities(a, ("sweep",))
    definition = game.battle.ability_runtime.registry.get("sweep")
    object.__setattr__(
        definition, "hits", ({"tags": [], "power": 1.0, "checks": ["aim"]},)
    )  # fmt: skip
    from asteria.rpg.battle.interactions import InteractionRule

    game.battle.interactions.rules["missed"] = InteractionRule(
        "missed", source_tags_all=("outcome.miss",), disposition="nullify"
    )
    monkeypatch.setattr(
        game, "_roll_hit_checks",
        lambda actor, checks, target, action_tags=(): (
            ["outcome.miss"] if target == first else []
        ),
    )  # fmt: skip
    game.drain_battle_log()
    game.use_ability(a, "sweep", game.aim(a, "sweep")[0])
    assert _hurt(game, everyone) == {second}
    checks = [e for e in game.drain_battle_log() if e.kind == "hit_check"]
    assert [e.target_ids for e in checks] == [(first,)] and checks[0].data["spread"]


def test_the_round_goes_by_speed_across_all_and_priority_first(trial):
    project, game = trial
    _a, b, *_foes = everyone = _pair(project, game)
    game.battle.set_member_abilities(b, ("quick", "pet_shot"))
    game.plan_round({everyone[0]: "pet_shot", b: "quick"})
    order = []
    while (actor := game.current_turn_actor(new_round=False)) is not None:
        order.append(actor)
        game.end_turn()
    assert order[0] == b and sorted(order) == sorted(everyone)
    speeds = [game.battle.member(m).current_initiative for m in order[1:]]
    assert speeds == sorted(speeds, reverse=True)


def test_foes_pick_a_target_by_the_battles_dice_the_same_way_twice(trial):
    project, game = trial

    def planned():
        _pair(project, game, tags=("move_ai.finish",))
        picks = []
        for _ in range(4):
            game.plan_round({m: None for m in _mine(game)})
            picks.append((dict(game._planned), dict(game._planned_targets)))
        game.leave_battle("ended")
        return picks

    once = planned()
    assert once == planned()
    aimed = {aims[m] for moves, aims in once for m in moves if moves[m] == "pet_shot"}
    assert aimed and {side for side, _place in aimed} == {"heroes"}


def test_a_trained_foe_finishes_the_one_it_can_fell(trial):
    project, game = trial
    _a, b, first, _second = _pair(project, game, tags=("move_ai.finish",))
    set_health(game, b, 1)
    game.plan_round({})
    assert game._planned_targets[first] == ("heroes", 1)


def test_everyone_who_was_out_shares_the_experience(trial):
    project, game = trial
    _a, _b, first, second = _pair(project, game)
    before = [p.experience + p.level * 1000 for p in game.party_pets()]
    for foe in (first, second):
        set_health(game, foe, 0)
    game.finish_victory()
    after = [p.experience + p.level * 1000 for p in game.party_pets()]
    assert after[0] > before[0] and after[1] > before[1] and after[2] == before[2]


# -- the screen --------------------------------------------------------------------------------
@pytest.fixture
def play(trial):
    project, game = trial
    opened = []

    def begin(encounter_id, settings=None):
        stage = Screen(project, game, settings)
        opened.append(stage)
        stage.start(encounter_id)
        return stage

    yield project, game, begin
    for stage in opened:
        stage.close()


def test_the_screen_asks_each_creature_goes_back_and_aims(play):
    project, game, begin = play
    _encounter(project, "pair", [_foe(), _foe("wolf")], hero_slots=2, foe_slots=2)
    stage = begin("pair")
    lines = stage.read()
    assert lines[0] == "Wild Cub and Wolf appeared!" and "Go! Cub and Wolf!" in lines
    screen, game = stage.screen, stage.game
    tougher(game)
    a, b = screen.choosers()
    assert screen.counts == {"heroes": 2, "enemies": 2} and screen.chooser == a
    stage.press("confirm", "confirm")  # FIGHT, the first move
    assert screen.phase == "target" and screen.aiming["targets"] == ("cub:1", "wolf:2")
    stage.press("cancel")
    assert screen.phase == "fight"
    stage.press("confirm", "move_right", "confirm")  # the second foe
    stage.read()
    assert screen.chooser == b and "Wolf" in screen.message
    stage.press("cancel")  # the one before chooses again
    stage.read()
    assert screen.chooser == a and not screen.choices
    stage.press("confirm", "confirm", "move_right", "confirm")
    stage.read()
    stage.press("confirm", "confirm", "move_right", "confirm")
    lines = stage.read()
    assert sum("used" in line for line in lines) == 4
    assert health(game, "wolf:2") < 500 and health(game, "cub:1") == 500
    assert screen.phase == "command" and screen.chooser == a


def test_a_fallen_one_is_replaced_at_the_rounds_end_by_one_not_out_already(play):
    project, game, begin = play
    _encounter(project, "pair", [_foe(moves=("pet_bandage",)), _foe("wolf"), _foe()],
               hero_slots=2, foe_slots=2)  # fmt: skip
    stage = begin("pair")
    stage.read()
    screen, game = stage.screen, stage.game
    a, b = screen.choosers()
    tougher(game)
    set_health(game, "cub:1", 1)
    set_health(game, b, 1)
    pool(game, b).get(HP).set_maximum(1)
    for _ in range(8):
        stage.read()
        if screen.phase == "party" or game.stage_places("enemies")[0] != "cub:1":
            break
        stage.press("confirm", "confirm", "confirm")
    lines = []
    for _ in range(8):
        if screen.phase == "party":
            break
        stage.press("confirm", "confirm")
        if screen.phase == "target":
            stage.press("confirm")
        lines += stage.read()
    assert game.stage_places("enemies")[0] == "cub:3"
    assert screen.phase == "party" and screen.forced_switch
    stage.press("confirm")  # the first in the list is out already
    assert "already in battle" in screen.party_note
    stage.press("move_down", "move_down", "confirm")
    stage.read()
    assert game.stage_places("heroes") == (a, "pet:cub#2")
    assert screen.phase == "command"


def test_two_cannot_both_change_for_the_same_one(play):
    project, game, begin = play
    _encounter(project, "pair", [_foe(), _foe()], hero_slots=2, foe_slots=2)
    stage = begin("pair")
    stage.read()
    screen, game = stage.screen, stage.game
    tougher(game)
    stage.press("move_down", "confirm", "move_down", "move_down", "confirm")
    stage.read()
    assert screen.choices == {"pet:cub#1": ("switch", "pet:cub#2")}
    stage.press("confirm", "move_down", "move_down", "confirm")
    assert screen.phase == "party" and "already been chosen" in screen.party_note.replace(
        "\n", " "
    )
    stage.press("cancel", "move_up", "confirm", "confirm", "confirm")
    stage.read()
    assert game.stage_places("heroes")[0] == "pet:cub#2"


def test_a_ball_waits_until_one_wild_foe_is_left_unless_the_encounter_allows_it(play):
    project, game, begin = play
    game.save.rpg_state.inventory.add("pet_ball", 3)
    _encounter(project, "pair", [_foe(), _foe("wolf")], hero_slots=1, foe_slots=2)
    stage = begin("pair")
    stage.read()
    screen, game = stage.screen, stage.game
    stage.press("move_right", "confirm", "move_right", "confirm")
    assert any("no aiming a ball" in line for line in stage.read())
    assert game.save.rpg_state.inventory.count("pet_ball") == 3
    screen.tags |= {"capture_any", "sure_capture"}
    object.__setattr__(
        project.rpg_database.encounters["pair"], "tags", ("capture_any", "sure_capture")
    )
    stage.press("confirm", "move_right", "confirm")
    assert screen.phase == "target"
    stage.press("move_right", "confirm")
    lines = stage.read()
    assert any("Wolf was caught" in line for line in lines)
    assert game.stage_places("enemies")[0] == "cub:1" and not screen.done
    assert screen.visible["enemies2"] is None
    stage.press("confirm", "confirm", "confirm")  # it is the only one left: straight on
    assert screen.phase != "target"


def test_one_on_one_keeps_its_places_and_words(play):
    _project, _game, begin = play
    stage = begin("wild_cubs")
    lines = stage.read()
    screen = stage.screen
    assert not screen.several() and set(screen.visible) == {"heroes", "enemies"}
    assert lines == ["Wild Cub appeared!", "Go! Cub!"]
    stage.press("confirm", "confirm")  # no aiming
    assert screen.phase == "story"


def test_running_is_the_whole_sides_try(play):
    project, game, begin = play
    _encounter(project, "pair", [_foe(), _foe()], hero_slots=2, foe_slots=2)
    stage = begin("pair")
    stage.read()
    game = stage.game
    for _ in range(30):
        if stage.screen.done:
            break
        tougher(game)
        stage.press("move_right", "move_down", "confirm")
        stage.read()
    assert stage.screen.done and game.last_battle_outcome == "ran"


def test_the_round_plays_itself_when_only_a_guest_is_left(play):
    project, game, begin = play
    for pet in game.party_pets()[1:]:
        pet.resources = {HP: 0.0}
    _encounter(project, "helped", [_foe(moves=("pet_shot",))],
               guests=[_foe("wolf", level=30)], guest_name="Ranger Oda")  # fmt: skip
    stage = begin("helped")
    lines = stage.read()
    assert "Ranger Oda sent out Wolf!" in lines
    game = stage.game
    set_health(game, "pet:cub#1", 0)
    stage.press("confirm", "confirm")
    stage.read()
    assert stage.screen.done and game.last_battle_outcome == "won"


def test_layout_points_for_several_can_be_moved(play):
    project, _game, begin = play
    from asteria.runtime.creature.battle import LAYOUT

    _encounter(project, "pair", [_foe(), _foe()], hero_slots=2, foe_slots=2)
    assert LAYOUT["foe_at"] == (176, 40) and LAYOUT["mine_at"] == (72, 80)
    stage = begin("pair", {"layout": {"foe2of2_at": [190, 50], "mine1of2_box": [100, 60]}})
    screen = stage.screen
    assert screen._spot("enemies2") == (190, 50) and screen._point("heroes", "box") == (100, 60)
    assert screen._spot("enemies") == LAYOUT["foe1of2_at"]


def test_a_picture_can_be_a_strip_that_moves(play, tmp_path):
    import pygame

    _project, _game, begin = play
    strip = pygame.Surface((40 * 4, 30), pygame.SRCALPHA)
    for i in range(4):
        strip.fill((50 * i + 10, 0, 0, 255), (i * 40, 0, 40, 30))
    pygame.image.save(strip, str(tmp_path / "cub.png"))
    still = pygame.Surface((32, 32), pygame.SRCALPHA)
    still.fill((0, 90, 0, 255))
    pygame.image.save(still, str(tmp_path / "wolf.png"))
    rows = [{"species": "cub", "side": "front", "frames": 4, "seconds": 0.1, "scale": 2}]
    stage = begin(
        "wild_cubs", {"front": str(tmp_path / "{species}.png"), "strips": rows, "back": ""}
    )
    screen = stage.screen
    frames = screen._strip_frames("front", "cub")
    assert [f.get_size() for f in frames] == [(80, 60)] * 4
    screen.time = 0.25
    assert screen._creature_picture("cub:1", "enemies").get_at((5, 5))[0] == 110  # the third
    assert screen._strip_frames("front", "wolf") is None
    assert screen._creature_picture("wolf:2", "enemies").get_size() == (64, 64)  # as before


# -- the editor --------------------------------------------------------------------------------
def test_the_editor_form_holds_every_part_of_an_encounter(trial):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.records.form import RecordForm
    from asteria.editor.records.hub import with_optional_fields
    from asteria.editor.rpg.enemy_encounter_authoring import (
        RpgEnemyEncounterAuthoringController,
        RpgEnemyEncounterAuthoringError,
    )

    QApplication.instance() or QApplication([])
    project, _game = trial
    document = EditorDocument(project)
    plain = project.rpg_database.encounters["wild_cubs"]
    form = RecordForm(document=document)
    form.set_record(with_optional_fields(plain.to_data(), plain), "Wild", category="encounters")
    form.show()
    for part in ("guests", "foe_items", "battle_phases", "battle_phases"):
        form.add_entry((part,))  # a new entry is complete: nothing to type
    data = form.record()
    assert data["guests"][0]["pet_species_id"] in project.rpg_database.pet_species
    assert [p["phase_id"] for p in data["battle_phases"]] == ["phase1", "phase2"]
    offered = {c.value for c in form.vocabulary_tags()}
    assert {"move_ai.switch_hurt", "capture_any"} <= offered
    controller = RpgEnemyEncounterAuthoringController(document)
    saved = controller.edit_encounter("wild_cubs", {**data, "hero_slots": 2})
    assert saved.hero_slots == 2 and len(saved.battle_phases) == 2
    assert project.rpg_database.encounters["wild_cubs"] == saved  # species members are fine
    wrong = {**data, "battle_phases": [{**data["battle_phases"][0], "moves": ["no_such"]}]}
    with pytest.raises(RpgEnemyEncounterAuthoringError, match="moves: no_such"):
        controller.edit_encounter("wild_cubs", wrong)
    form.deleteLater()


def test_the_screens_editor_draws_several_a_side_for_their_places(trial):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.menus.creature_screens_dialog import CreatureScreensDialog, help_for
    from asteria.presentation.screens.creature import CreatureScreenSettings

    QApplication.instance() or QApplication([])
    project, _game = trial
    asked = []
    dialog = CreatureScreensDialog(
        EditorDocument(project),
        {"battle.creature_screen": CreatureScreenSettings("battle.creature_screen", {})},
        render=lambda *args, **more: asked.append(more),
    )
    shown = lambda: {str(p[0][-1]) for p in dialog.canvas.points}  # noqa: E731
    assert "foe_box" in shown() and "foe1of2_at" not in shown()
    dialog.tree.setCurrentItem(dialog.tree.item_of(("layout", "mine2of2_at")))
    assert {"foe1of2_at", "mine2of2_box"} <= shown() and "foe_box" not in shown()
    dialog._draw_screen()
    assert asked[-1] == {"sides": 2}
    dialog.tree._add_row(("strips",))
    species = dialog.tree.fields[("strips", 0, "species")]
    species.setCurrentIndex(species.findData("cub"))
    species.activated.emit(species.currentIndex())
    dialog._accept()
    kept = dialog.changes()["battle.creature_screen"].data
    assert kept["strips"][0]["species"] == "cub" and set(kept) == {"strips"}
    assert "three a side" in help_for("battle.creature_screen", ("layout", "foe1of2_at"))


def test_the_preview_draws_two_a_side(trial):
    from creature_stage import DEMO

    from asteria.presentation.screens.creature import CreatureScreenSettings
    from asteria.runtime.menus.preview import MenuPreview

    project, _game = trial
    preview = MenuPreview(project, DEMO)
    preview.runtime.manifest.setdefault("battle", {})["style"] = "creature"
    try:
        plain = CreatureScreenSettings("battle.creature_screen", {})
        one = preview.render_creature("battle.creature_screen", plain)
        two = preview.render_creature("battle.creature_screen", plain, sides=2)
        moved = CreatureScreenSettings(
            "battle.creature_screen", {"layout": {"foe2of2_at": [120, 60]}}
        )
        other = preview.render_creature("battle.creature_screen", moved, sides=2)
        pictures = {s.get_view("2").raw for s in (one, two, other)}
        assert len(pictures) == 3
        assert "preview.several" not in project.rpg_database.encounters
    finally:
        preview.close()


# -- places a project moves --------------------------------------------------------------------
MIRRORED = {"foe_at": [64, 58], "mine_at": [174, 58], "foe_box": [126, 4], "mine_box": [12, 4]}


def _drawn_at(monkeypatch, screen):
    """Every word drawn in one frame: ``{word: (x, y)}``."""
    words = {}
    text = screen._text

    def noted(value, x, y, *args, **kwargs):
        words[str(value)] = (x, y)
        return text(value, x, y, *args, **kwargs)

    monkeypatch.setattr(screen, "_text", noted)
    screen.draw()
    return words


def test_each_side_leaves_and_comes_in_by_its_nearer_edge(trial):
    project, game = trial
    encounter = _encounter(project, "wild", [_foe()])
    plain, mirrored = Screen(project, game), Screen(project, game, {"layout": MIRRORED})
    try:
        screen = plain.start(encounter)
        assert screen._way_out(screen.layout["foe_at"][0], 120) == 120  # as it always was
        assert screen._way_out(screen.layout["mine_at"][0], 110) == -110
        assert (screen._box_sign("enemies"), screen._box_sign("heroes")) == (-1, 1)
        for name, (x, _y) in screen.layout.items():  # the engine's places of several a side
            if "of2" in name and name.endswith("_box"):
                assert screen._edge_sign(x + 52) == (-1 if name.startswith("foe") else 1), name
        screen = mirrored.start(encounter)
        assert screen._way_out(64, 120) == -120 and screen._way_out(174, 110) == 110
        assert (screen._box_sign("enemies"), screen._box_sign("heroes")) == (1, -1)
        assert screen._way_out(110, 110) == -142  # near the middle: far enough to be gone
    finally:
        plain.close()
        mirrored.close()


def test_balls_start_at_their_own_places(trial, monkeypatch):
    project, game = trial
    places = {**MIRRORED, "ball_from_mine": [210, 60], "ball_from_foe": [8, 30]}
    stage = Screen(project, game, {"layout": {**places, "throw_from": [200, 70]}})
    try:
        screen = stage.start(_encounter(project, "wild", [_foe()]))
        stage.read()
        balls = []
        drawn = lambda centre, angle=0.0: balls.append((centre, angle))  # noqa: E731
        monkeypatch.setattr(screen, "_drawn_ball", drawn)
        for side in ("heroes", "enemies"):
            screen.ball = {"start": screen.time, "side": side}
            screen.draw()
        screen.ball = None
        throw = {"shakes": 0, "caught": False, "member": None, "side": "enemies"}
        screen.throw = {"start": screen.time, **throw}
        screen.draw()
        assert [centre for centre, _ in balls] == [(210, 60), (8, 30), (200, 70)]
        screen.throw["start"] = screen.time - 0.3
        screen.draw()
        assert balls[-1][1] > 0  # thrown to the left it turns the other way
        screen.throw["start"] = screen.time - 0.5999
        screen.draw()
        assert abs(balls[-1][0][0] - 64) <= 1  # and it lands on the foe
    finally:
        stage.close()


def test_moved_words_take_the_mouse_with_them(trial, monkeypatch):
    project, game = trial
    places = {
        "commands_box": [80, 112],
        "command1_at": [92, 121],
        "command2_at": [170, 121],
        "command3_at": [92, 137],
        "command4_at": [170, 137],
        "move1_at": [10, 121],
        "move2_at": [104, 121],
        "move3_at": [10, 137],
        "move4_at": [104, 137],
        "move_info_box": [190, 112],
        "pp_at": [194, 121],
        "pp_count_at": [236, 121],
        "type_at": [194, 137],
        "message1_at": [8, 121],
        "message2_at": [8, 137],
    }
    encounter = _encounter(project, "wild", [_foe()])
    plain, moved = Screen(project, game), Screen(project, game, {"layout": places})
    try:
        screen = plain.start(encounter)
        plain.read()
        assert [rect for rect, *_ in screen._pointer_spots()] == [
            (135, 118, 56, 16), (191, 118, 56, 16), (135, 134, 56, 16), (191, 134, 56, 16)
        ]  # fmt: skip
        assert screen._message_width() == 208
        screen = moved.start(encounter)
        moved.read()
        words = _drawn_at(monkeypatch, screen)
        assert words["FIGHT"] == (92, 121) and words["RUN"] == (170, 137)
        spots = screen._pointer_spots()
        assert [rect for rect, *_ in spots] == [
            (83, 118, 78, 16), (161, 118, 78, 16), (83, 134, 78, 16), (161, 134, 78, 16)
        ]  # fmt: skip
        spots[3][1]()
        assert screen.cursor == 3
        assert screen._message_width() == 224
        screen._open_fight()
        words = _drawn_at(monkeypatch, screen)
        first = screen.move_name(screen._moves()[0])
        assert words[first] == (10, 121) and words["PP"] == (194, 121)
        rects = [rect for rect, *_ in screen._pointer_spots()]
        assert rects[0] == (1, 118, 94, 16) and len(rects) == len(screen._moves())
    finally:
        plain.close()
        moved.close()


def test_the_editor_draws_the_moment_a_place_is_seen_in(trial):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.menus.creature_screens_dialog import CreatureScreensDialog, help_for
    from asteria.presentation.screens.creature import CreatureScreenSettings
    from asteria.runtime.creature.battle_places import WINDOW_LAYOUT

    QApplication.instance() or QApplication([])
    project, _game = trial
    asked = []
    dialog = CreatureScreensDialog(
        EditorDocument(project),
        {"battle.creature_screen": CreatureScreenSettings("battle.creature_screen", {})},
        render=lambda *args, **more: asked.append(more),
    )
    shown = lambda: {str(p[0][-1]) for p in dialog.canvas.points}  # noqa: E731
    assert "command1_at" in shown() and "move1_at" not in shown()
    for key, moment in (("move2_at", "fight"), ("yes_no", "yesno"), ("throw_from", "throw_from")):
        dialog.tree.setCurrentItem(dialog.tree.item_of(("layout", key)))
        dialog._draw_screen()
        assert asked[-1] == {"show": moment} and key in shown() and "command1_at" not in shown()
    dialog.tree.set_point(("layout", "move2_at"), [100, 121])
    assert dialog.tree.get(("layout", "move2_at")) == [100, 121]
    general = help_for("battle.creature_screen", ("layout",))
    for key in WINDOW_LAYOUT:  # each place is explained by a sentence of its own
        assert help_for("battle.creature_screen", ("layout", key)) not in ("", general), key
    dialog.deleteLater()


def test_the_preview_draws_each_moment(trial):
    from creature_stage import DEMO

    from asteria.presentation.screens.creature import CreatureScreenSettings
    from asteria.runtime.menus.preview import MenuPreview

    project, _game = trial
    preview = MenuPreview(project, DEMO)
    preview.runtime.manifest.setdefault("battle", {})["style"] = "creature"
    plain = CreatureScreenSettings("battle.creature_screen", {})
    moments = ("command", "fight", "yesno", "ball_from_mine", "ball_from_foe", "throw_from")
    try:
        pictures = {
            preview.render_creature("battle.creature_screen", plain, show=moment).get_view("2").raw
            for moment in moments
        }
        assert len(pictures) == len(moments)
    finally:
        preview.close()


def test_three_a_side_hides_nobody_behind_the_info_boxes():
    """Each creature's middle stands clear of every info box, and no two boxes overlap."""
    import pygame

    from asteria.runtime.creature.battle_doubles import NARROW_BOX, small_places

    spots, boxes = [], []
    for side in ("enemies", "heroes"):
        for centre, corner in small_places(side, 3):
            boxes.append(pygame.Rect(corner, NARROW_BOX))
            spots.append(pygame.Rect(0, 0, 24, 40).move(centre[0] - 12, centre[1] - 20))
    assert all(pygame.Rect(0, 0, 240, 112).contains(box) for box in boxes)
    assert all(box.collidelist(boxes[:i] + boxes[i + 1 :]) < 0 for i, box in enumerate(boxes))
    assert all(spot.collidelist(boxes) < 0 for spot in spots)
