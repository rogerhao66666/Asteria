"""Animated tiles that run back, stand still or change their pace (``field.tile_animations``),
the plain choice window's pages, and a called event that ends by itself."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import json  # noqa: E402

import pygame  # noqa: E402
import small_field as field  # noqa: E402

from asteria.events import EventProgram, EventRunner  # noqa: E402
from asteria.events.program import EventInstruction  # noqa: E402
from asteria.events.registry import EventProgramRegistry  # noqa: E402

ROWS = ["######", "#....#", "#.><~#", "######"]


def river(tmp_path, rows):
    """A game whose river and water tiles each have four pictures of 100 ms."""
    field.build(tmp_path, {"Bank": ROWS}, field={"tile_animations": rows})
    path = tmp_path / "art" / "tileset.json"
    data = json.loads(path.read_text())
    for tile in data["tiles"].values():
        if set(tile["tags"]) & {"river", "water"}:
            tile["animation"], tile["frame_ms"] = [0, 1, 2, 3], 100
    path.write_text(json.dumps(data))
    from asteria.project import Project
    from asteria.runtime.component_registry import default_component_registry
    from asteria.runtime.playable_test_runtime import PlayableTestRuntime

    project = Project.load_json(tmp_path / "project.asteria.json", default_component_registry())
    game = project.game_start.instantiate(project)
    rt = PlayableTestRuntime(project, game, tmp_path, width=480, height=320)
    rt.open()
    rt._ui_mode = "field"
    field.run(rt, 0.02)
    return rt


def shown(rt, tag):
    """Which picture of its animation the tiles with ``tag`` are on."""
    view = rt._tile_view
    tile = next(k for k, t in view.tileset.tiles.items() if tag in t.tags)
    return view.tile_sheet.frames.index(
        next(f for f in view.tile_sheet.frames if f.x == view._tile_rect(tile).x)
    )


def test_a_river_runs_back_while_its_switch_is_on(tmp_path):
    rt = river(tmp_path, [{"tag": "river", "play": "backward", "switch": "tide"},
                          {"tag": "water", "play": "still"}])  # fmt: skip
    view = rt._tile_view
    view._advance_tiles(0.25)
    before = shown(rt, "river")
    assert shown(rt, "water") == 0  # its row holds it still
    rt.game.save.event_context.set_switch("tide", True)
    view._advance_tiles(0.1)
    assert shown(rt, "river") == (before - 1) % 4  # back by one picture, without a jump
    view._advance_tiles(0.3)
    assert shown(rt, "river") == (before - 4) % 4
    rt.game.save.event_context.set_switch("tide", False)
    view._advance_tiles(0.2)
    assert shown(rt, "river") == (before - 2) % 4


def test_a_pace_and_tiles_no_row_speaks_of(tmp_path):
    rt = river(tmp_path, [{"tag": "river", "pace": 2}])
    start = shown(rt, "river"), shown(rt, "water")
    rt._tile_view._advance_tiles(0.1)
    assert shown(rt, "river") == (start[0] + 2) % 4
    assert shown(rt, "water") == (start[1] + 1) % 4


def test_more_than_nine_options_are_shown_a_page_at_a_time(tmp_path):
    options = [{"text": f"Floor {n}", "value": n} for n in range(1, 13)]
    ask = EventInstruction(
        "CHOICE", {"prompt": "Where to?", "choices": options, "variable_name": "floor"}
    )
    rt = field.build(tmp_path, {"Bank": ROWS}, programs={"ask": [ask]})
    said = []
    text = rt.text
    rt.text = lambda words, *a, **k: (said.append(str(words)), text(words, *a, **k))[1]
    rt.game.events.start("ask")
    field.run(rt, 0.1)
    assert any("9. Floor 9" in w for w in said) and not any("Floor 10" in w for w in said)
    assert "1/2" in said
    rt._choice_cursor = 10
    said.clear()
    field.run(rt, 0.1)
    assert any("> 2. Floor 11" in w for w in said) and "2/2" in said
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3, mod=0, unicode="3"))
    field.run(rt, 0.1)
    assert rt.game.save.event_context.get_variable("floor") == 12


def test_a_called_event_without_an_end_goes_back_to_its_caller():
    registry = EventProgramRegistry()
    line = EventInstruction("DIALOGUE", {"text": "Hello."})
    mark = EventInstruction("SET_SWITCH", {"name": "after", "value": True})
    call = EventInstruction("CALL", {"program_id": "talk"})
    registry.register("talk", EventProgram((line,), name="talk"))
    registry.register("main", EventProgram((call, mark), name="main"))
    runner = EventRunner(registry)
    runner.start("main")
    runner.update()
    assert runner.dialogue.blocked and not runner.context.get_switch("after")
    runner.dialogue.clear()
    assert runner.busy  # the caller still has something to do: no other event may start
    runner.update()
    assert runner.context.get_switch("after") and not runner.busy


def test_a_place_beside_a_wall_is_fine_on_a_grid(tmp_path):
    """On a grid only the cell counts; the map warned as if the player's body stuck out."""
    import pytest

    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from asteria.editor import EditorDocument
    from asteria.editor.assets.resource_resolver import resolve_project_resources
    from asteria.editor.events.map_point_picker import MapPointPicker
    from asteria.editor.project.storage import load_document

    app = QApplication.instance() or QApplication([])
    field.build(tmp_path, {"Bank": ROWS})
    document = EditorDocument()
    load_document(document, tmp_path / "project.asteria.json")
    resolve_project_resources(document)
    shown = MapPointPicker(document)
    shown.show_place("", field.centre((1, 1)), "down")  # the corner, walls on two sides
    assert shown.warning.text() == ""
    shown.show_place("", field.centre((0, 1)), "down")  # in the wall itself
    assert shown.warning.text() != ""
    assert app is not None
