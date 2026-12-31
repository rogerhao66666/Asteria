"""Regression tests for 8-direction movement/animation, 4-way mode, sticky diagonal facing,
SpriteSheet render_scale, and TileSceneView smoothness."""

from __future__ import annotations

from pathlib import Path

import pytest

from asteria.core import Transform
from asteria.project import Project
from asteria.reference_data import load_sprite_sheet
from asteria.runtime.component_registry import default_component_registry
from asteria.runtime.playable_test_runtime import PlayableTestRuntime

STARTER = Path(__file__).resolve().parents[1] / "reference_projects" / "starter_template"
ARPG = Path(__file__).resolve().parents[1] / "reference_projects" / "arpg_demo"


@pytest.fixture
def starter_runtime(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    project = Project.load_json(STARTER / "project.asteria.json", default_component_registry())
    save = project.game_start.instantiate(project)
    rt = PlayableTestRuntime(project, save, STARTER, width=960, height=540)
    rt.open()
    rt._ui_mode = "field"
    rt.step(1 / 60.0, events=[])
    yield rt
    rt.close()


def _key(pg, event_type, key):
    return pg.event.Event(event_type, key=key)


def test_starter_template_8way_walk_and_diagonal_idle_and_actions(starter_runtime):
    rt = starter_runtime
    pg = rt.pg
    pt = rt.game.player.get(Transform)
    tv = rt.tile_view
    state = tv._animated[rt.game.player.id]

    assert rt.manifest["field"]["movement"] == "free"
    assert state.eight_dir is True
    # Move player to open road area
    pt.x, pt.y = 560.0, 152.0
    tv.follow(0.0)
    rt.step(1 / 60.0, events=[])

    # Walk straight right -> walk_right, immediate stride frame (col 1 of row 6 = 6*28 + 1 = 169)
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_d)])
    assert state.clip == "walk_right"
    assert state.frame() == 169

    # Add S (down) while holding D -> true diagonal movement & walk_down_right clip!
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_s)])
    assert state.clip == "walk_down_right"
    assert state.facing == "down_right"

    # Release both keys -> stays in idle_down_right instead of snapping to cardinal!
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYUP, pg.K_d), _key(pg, pg.KEYUP, pg.K_s)])
    assert state.clip == "idle_down_right"
    assert state.facing == "down_right"

    # Walk up-left (W + A) -> walk_up_left!
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_w), _key(pg, pg.KEYDOWN, pg.K_a)])
    assert state.clip == "walk_up_left"
    assert state.facing == "up_left"


def test_4way_mode_uses_latest_key_priority(starter_runtime):
    rt = starter_runtime
    pg = rt.pg
    pt = rt.game.player.get(Transform)
    tv = rt.tile_view
    rt.manifest["field"]["movement"] = "4way"
    pt.x, pt.y = 560.0, 152.0
    tv.follow(0.0)
    rt.step(1 / 60.0, events=[])

    # Press D (right): moves strictly right
    x0, y0 = pt.x, pt.y
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_d)])
    assert pt.x > x0 and pt.y == y0
    assert rt.game.facing == "right"

    # While holding D, press S (down): switches cleanly to pure downward movement
    x1, y1 = pt.x, pt.y
    for i in range(4):
        rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_s)] if i == 0 else [])
    assert pt.x == pytest.approx(x1)
    assert pt.y > y1
    assert rt.game.facing == "down"

    # Release S while still holding D: resumes moving right without releasing D
    x2, y2 = pt.x, pt.y
    for i in range(4):
        rt.step(1 / 60.0, events=[_key(pg, pg.KEYUP, pg.K_s)] if i == 0 else [])
    assert pt.x > x2
    assert pt.y == pytest.approx(y2)
    assert rt.game.facing == "right"


def test_free_movement_keeps_active_facing_on_diagonal_tie(starter_runtime):
    rt = starter_runtime
    pg = rt.pg
    pt = rt.game.player.get(Transform)
    rt.manifest["field"]["movement"] = "free"
    pt.x, pt.y = 560.0, 152.0

    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_d)])
    assert rt.game.facing == "right"
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_s)])
    assert rt.game.facing == "right"

    rt.step(
        1 / 60.0,
        events=[_key(pg, pg.KEYUP, pg.K_d), _key(pg, pg.KEYUP, pg.K_s)],
    )
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_s)])
    assert rt.game.facing == "down"
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_d)])
    assert rt.game.facing == "down"


def test_tile_scene_view_snaps_camera_during_draw_and_caches_layers(starter_runtime):
    rt = starter_runtime
    tv = rt.tile_view
    tv.camera.x = 210.42
    tv.camera.y = 77.77
    tv.draw(rt.screen)
    assert tv.camera.x == pytest.approx(210.42)
    assert tv.camera.y == pytest.approx(77.77)
    assert "below" in tv._layer_cache
    first_surface = tv._layer_cache["below"][2]
    tv.camera.x = 210.75
    tv.draw(rt.screen)
    assert tv._layer_cache["below"][2] is first_surface


def test_arpg_demo_black_dragon_sheet_has_8dir_render_scale():
    import json

    sheet = load_sprite_sheet(ARPG / "playable_assets/characters/hero_sheet.json")
    assert len(sheet.frames) == 224
    assert sheet.smooth is True
    assert sheet.render_scale == pytest.approx(0.44)
    clips = json.loads((ARPG / "playable_assets/characters/hero_clips.json").read_text())["clips"]
    prefixes = (
        "idle",
        "walk",
        "attack",
        "attack3",
        "jump",
        "hurt",
        "stagger",
        "dodge",
        "cast",
        "transform",
        "skill",
    )
    for prefix in prefixes:
        assert f"{prefix}_down" in clips
        assert f"{prefix}_up_left" in clips
    assert [kf["frame_index"] for kf in clips["walk_down"]["keyframes"]] == [1, 2, 3, 0]
    assert "attack2_down" not in clips
