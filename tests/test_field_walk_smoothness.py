"""Regression tests for 4-way field movement, sticky diagonal facing, and TileSceneView
smoothness."""

from __future__ import annotations

from pathlib import Path

import pytest

from asteria.core import Transform
from asteria.project import Project
from asteria.runtime.component_registry import default_component_registry
from asteria.runtime.playable_test_runtime import PlayableTestRuntime

STARTER = Path(__file__).resolve().parents[1] / "reference_projects" / "starter_template"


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


def test_starter_template_uses_4way_latest_key_priority_and_immediate_stride(starter_runtime):
    rt = starter_runtime
    pg = rt.pg
    pt = rt.game.player.get(Transform)
    tv = rt.tile_view
    state = tv._animated[rt.game.player.id]

    assert rt.manifest["field"]["movement"] == "4way"
    # Move player to open road area
    pt.x, pt.y = 560.0, 152.0
    tv.follow(0.0)
    rt.step(1 / 60.0, events=[])

    # Press D (right): immediate stride frame 9 (not idle frame 8), moves strictly right
    x0, y0 = pt.x, pt.y
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_d)])
    assert pt.x > x0 and pt.y == y0
    assert rt.game.facing == "right"
    assert state.clip == "walk_right"
    assert state.frame() == 9  # immediate Step A, zero idle lag

    # While still holding D, press S (down): switches cleanly to pure downward movement
    x1, y1 = pt.x, pt.y
    for _ in range(4):
        rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_s)] if _ == 0 else [])
    assert pt.x == pytest.approx(x1)
    assert pt.y > y1
    assert rt.game.facing == "down"
    assert state.clip == "walk_down"

    # Release S while still holding D: resumes moving right without releasing D
    x2, y2 = pt.x, pt.y
    for _ in range(4):
        rt.step(1 / 60.0, events=[_key(pg, pg.KEYUP, pg.K_s)] if _ == 0 else [])
    assert pt.x > x2
    assert pt.y == pytest.approx(y2)
    assert rt.game.facing == "right"


def test_free_movement_keeps_active_facing_on_diagonal_tie(starter_runtime):
    rt = starter_runtime
    pg = rt.pg
    pt = rt.game.player.get(Transform)
    rt.manifest["field"]["movement"] = "free"
    pt.x, pt.y = 560.0, 152.0

    # Walk right, then add down -> moves diagonally while keeping right facing
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_d)])
    assert rt.game.facing == "right"
    rt.step(1 / 60.0, events=[_key(pg, pg.KEYDOWN, pg.K_s)])
    assert rt.game.facing == "right"

    # Release both, walk down, then add right -> moves diagonally while keeping down facing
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
    # Set fractional camera position
    tv.camera.x = 210.42
    tv.camera.y = 77.77
    tv.draw(rt.screen)
    # Original float camera coordinates are preserved after draw
    assert tv.camera.x == pytest.approx(210.42)
    assert tv.camera.y == pytest.approx(77.77)
    # Layer cache populated and reused on identical integer camera cell
    assert "below" in tv._layer_cache
    first_surface = tv._layer_cache["below"][2]
    tv.camera.x = 210.75  # same floor(cam.x) == 210, different sub-pixel offset
    tv.draw(rt.screen)
    assert tv._layer_cache["below"][2] is first_surface
