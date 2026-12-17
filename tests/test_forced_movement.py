"""Floors that carry people on a grid field: ``field.slides`` (ice) and ``field.currents``
(rivers, conveyors), for the player, the map's characters and what is pushed."""

import pytest
import small_field as field

from asteria.core import Transform
from asteria.events.program import EventInstruction

ICE = {"slides": [{"tag": "ice", "speed": 120}]}
RIVER = {"currents": [{"tag": "river", "speed": 96}]}


@pytest.fixture
def play(tmp_path):
    def build(rows, settings, **more):
        maps = rows if isinstance(rows, dict) else {"Map": rows}
        return field.build(tmp_path, maps, field=settings, **more)

    return build


def rest(runtime, seconds=2.5):
    """Wait until nothing moves the player any more; the cell they end on."""
    quiet = []

    def settled(rt):
        walker = rt._grid_walker
        still = walker is not None and walker.target is None and not rt.game.event_busy
        quiet[:] = [*quiet, 1] if still else []
        return len(quiet) > 12

    assert field.run(runtime, seconds, each=settled)
    return field.cell(runtime)


def set_switch(runtime, name, value=True):
    runtime.game.save.event_context.set_switch(name, value)


def set_variable(runtime, name, value):
    runtime.game.save.event_context.set_variable(name, value)


def clip(runtime, name="Player"):
    entity = next(e for e in runtime.game.scene.entities() if e.name == name)
    return runtime.tile_view._animated[entity.id].clip


# -- slides ---------------------------------------------------------------------------------------
def test_ice_carries_on_until_other_ground(play):
    rt = play(["..iiii..."], ICE, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.4)
    assert field.cell(rt)[0] < 6
    assert rest(rt) == (6, 0)


def test_ice_stops_at_a_wall_and_then_the_player_chooses(play):
    rt = play([".....", ".iii#", ".iii.", "....."], ICE, start=(0, 1), facing="right")
    field.walk(rt, "right", 0.4)
    assert rest(rt) == (3, 1)  # against the wall, still on the ice
    field.walk(rt, "down", 0.3)
    assert rest(rt) == (3, 3)  # off down the ice, to the ground below


def test_keys_do_nothing_while_sliding_unless_the_row_lets_them(play):
    rows = [".......", ".iiiii.", ".iiiii.", "......."]
    rt = play(rows, ICE, start=(0, 1), facing="right")
    field.walk(rt, "right", 0.4)
    field.walk(rt, "down", 0.3)
    assert rt.game.facing == "right" and rest(rt) == (6, 1)


def test_steer_lets_the_held_key_choose_at_each_cell(play):
    rows = [".......", ".iiiii.", ".iiiii.", "......."]
    rt = play(rows, {"slides": [{"tag": "ice", "steer": True}]}, start=(0, 1), facing="right")
    field.walk(rt, "right", 0.5)
    field.walk(rt, "down", 0.6)
    assert rest(rt)[1] == 3


def test_sliding_shows_the_standing_picture_or_the_walk_when_asked(play):
    rt = play(["..iiiiiii.."], ICE, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.75)
    assert rt._grid_walker.carrying is not None and clip(rt) == "idle_right"
    rt.manifest["field"]["slides"][0]["animate"] = True
    field.run(rt, 0.2)
    assert clip(rt) == "walk_right"
    rest(rt)
    assert not rt.game.drawn_standing()


def test_a_clip_of_its_own_is_played_only_while_carried(play):
    rows = [{"tag": "ice", "clip": "fish"}]
    rt = play(["..iiiiiii.."], {"slides": rows}, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.75)
    assert clip(rt) == "fish_right"
    rest(rt)
    assert clip(rt) == "idle_right" and not rt.game.route_clips


def test_a_slide_hops_a_ledge_and_goes_on(play):
    rt = play(["..iijii.."], ICE, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.4)
    lifted = []
    field.run(rt, 2.5, each=lambda r: lifted.append(r.game.player_lift) and False)
    assert max(lifted) > 4 and field.cell(rt) == (7, 0)


def test_a_slide_stops_at_another_height_and_at_a_one_way_edge(play):
    heights = {"slides": [{"tag": "ice"}]}
    rt = play(["suiib.."], heights, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.9)
    assert rest(rt) == (3, 0)  # at height 3: the bridge at 4 is a wall
    rt = play(["..iif.."], {"slides": [{"tag": "ice"}, {"tag": "block_right"}]}, start=(0, 0))
    field.walk(rt, "right", 0.6)
    assert rest(rt) == (4, 0)  # onto the fenced cell, not over its fence


def test_a_slide_goes_under_somebody_on_a_bridge(play):
    # ground at height 3, ice that keeps the height one has: the guard stands above, at 4
    people = [("Guard", "Map", (3, 0), {"behaviour": "still", "height": 4}, "")]
    rt = play(["uuiiiuu"], {"slides": [{"tag": "ice"}]}, start=(0, 0), people=people)
    field.walk(rt, "right", 0.7)
    assert rest(rt) == (5, 0) and field.cell(rt, "Guard") == (3, 0)
    people[0][3]["height"] = 3
    rt = play(["uuiiiuu"], {"slides": [{"tag": "ice"}]}, start=(0, 0), people=people)
    field.walk(rt, "right", 0.7)
    assert rest(rt) == (2, 0)  # at the same height: in the way


def test_a_person_in_the_way_stops_a_slide(play):
    people = [("Guard", "Map", (4, 0), {"behaviour": "still"}, "")]
    rt = play(["..iiiii.."], {"slides": [{"tag": "ice", "carries": "player"}]},
              start=(0, 0), facing="right", people=people)  # fmt: skip
    field.walk(rt, "right", 0.4)
    assert rest(rt) == (3, 0)


def test_scenes_and_switches_limit_a_row(play):
    rows = [{"tag": "ice", "scenes": ["Elsewhere"]}]
    rt = play(["..iiii..."], {"slides": rows}, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.6)
    assert rest(rt)[0] < 4
    rows = [{"tag": "ice", "unless_switch": "boots"}]
    rt = play(["..iiii..."], {"slides": rows}, start=(0, 0), facing="right")
    set_switch(rt, "boots")
    field.walk(rt, "right", 0.6)
    assert rest(rt)[0] < 4
    set_switch(rt, "boots", False)
    field.walk(rt, "right", 0.3)
    assert rest(rt) == (6, 0)


def test_a_door_on_the_way_takes_the_slider(play):
    rt = play({"Map": ["..iidii.."], "Room": ["....."]}, {"slides": [{"tag": "ice"}]},
              start=(0, 0), facing="right", doors=[("Map", (4, 0), "Room", (1, 0))])  # fmt: skip
    field.walk(rt, "right", 0.4)
    field.run(rt, 2.5)
    assert rt.game.scene.name == "Room" and field.cell(rt) == (1, 0)
    assert rt._grid_walker.carrying is None and not rt.game.drawn_standing()


def test_a_door_to_the_same_map_ends_the_step_it_interrupts(play):
    rows = ["..iidii..", "#########", "....iii.."]
    rt = play(rows, {"slides": [{"tag": "ice"}]}, start=(0, 0), facing="right",
              doors=[("Map", (4, 0), "Map", (2, 2))])  # fmt: skip
    field.walk(rt, "right", 0.4)
    assert rest(rt) == (2, 2)


def test_an_event_on_the_way_pauses_the_slide(play):
    settings = {
        "slides": [{"tag": "ice"}, {"tag": "river"}],
        "tile_actions": [{"tag": "river_up", "key": "step", "program": "hum"}],
    }
    done = EventInstruction("SET_SWITCH", {"name": "hummed", "value": True})
    programs = {"hum": [EventInstruction("WAIT", {"seconds": 0.5}), done]}
    rt = play(["..ii^ii.."], settings, start=(0, 0), facing="right", programs=programs)
    field.walk(rt, "right", 0.4)
    assert field.run(rt, 2.0, each=lambda r: r.game.event_busy)
    assert field.cell(rt) == (4, 0)
    assert rest(rt) == (7, 0) and rt.game.save.event_context.get_switch("hummed")


def test_encounters_can_be_left_out_of_a_slide(play, monkeypatch):
    rt = play(["..iiii..."], ICE, start=(0, 0), facing="right")
    rolled = []
    monkeypatch.setattr(rt.game, "step_arrived", lambda: rolled.append(field.cell(rt)) and False)
    field.walk(rt, "right", 0.4)
    rest(rt)
    assert len(rolled) == 6
    rt.manifest["field"]["slides"][0]["encounters"] = False
    rolled.clear()
    field.walk(rt, "left", 0.5)
    rest(rt)
    assert len(rolled) < 4


def test_a_slow_frame_never_skips_a_cell(play):
    rows = ["..iiiiiiii#", "..........."]
    rt = play(rows, {"slides": [{"tag": "ice", "speed": 900}]}, start=(0, 0), facing="right")
    seen = set()
    field.press(rt, "right")
    for _ in range(60):
        field.run(rt, 0.05, dt=0.05, each=lambda r: seen.add(field.cell(r)[0]))
    field.press(rt, "right", up=True)
    assert seen >= set(range(2, 10)) and field.cell(rt) == (9, 0)


# -- currents -------------------------------------------------------------------------------------
def test_a_current_pushes_round_its_bends(play):
    rows = [".>>v.", "...v.", ".v<<.", "....."]
    rt = play(rows, RIVER, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.4)
    assert rest(rt, 3.5) == (1, 3)
    assert rt.game.facing == "right"  # carried, not turned


def test_turn_faces_the_flow(play):
    rows = [".>>v.", "...v.", "....."]
    settings = {"currents": [{"tag": "river", "turn": True}]}
    rt = play(rows, settings, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.4)
    assert rest(rt, 3.0) == (3, 2) and rt.game.facing == "down"


def test_a_switch_turns_the_river_round_bends_included(play):
    rows = [".>>v.", "...v.", ".v<<.", "....."]
    settings = {"currents": [{"tag": "river", "reverse_switch": "tide"}]}
    rt = play(rows, settings, start=(1, 3), facing="up")
    set_switch(rt, "tide")
    field.walk(rt, "up", 0.4)
    assert rest(rt, 4.0) == (0, 0)


def test_the_flow_can_turn_while_one_is_in_it(play):
    settings = {"currents": [{"tag": "river", "reverse_switch": "tide"}]}
    rt = play([".>>>>>>."], settings, start=(0, 0), facing="right")
    field.walk(rt, "right", 1.0)
    at = field.cell(rt)[0]
    assert 2 <= at <= 5
    set_switch(rt, "tide")
    assert rest(rt) == (0, 0)


def test_a_fixed_way_and_a_variable_that_holds_it(play):
    row = {"tag": "ice", "way": "right", "way_variable": "wind"}
    rt = play(
        [
            "...",
            "iii",
            "...",
        ],
        {"currents": [row]},
        start=(0, 0),
        facing="down",
    )
    set_variable(rt, "wind", "still")
    field.walk(rt, "down", 0.4)
    assert rest(rt)[0] == 0
    rt = play(["....", "iii.", "...."], {"currents": [row]}, start=(0, 0), facing="down")
    field.walk(rt, "down", 0.2)
    assert rest(rt) == (3, 1)  # nothing in the variable: the row's own way
    set_variable(rt, "wind", "down")
    field.walk(rt, "left", 0.3)
    assert rest(rt) == (2, 2)


def test_a_current_takes_hold_of_somebody_standing_there(play):
    row = {"tag": "river", "switch": "pump"}
    rt = play([">>>>."], {"currents": [row]}, start=(1, 0))
    assert rest(rt, 0.5) == (1, 0)
    set_switch(rt, "pump")
    assert rest(rt) == (4, 0)


def test_a_current_only_for_a_ride(play):
    sea = {"~": ((48, 96, 150), True, ("water",))}
    assert field.TILES["~"] == sea["~"]
    settings = {
        "rides": [{"variable": "boat", "value": 1, "tag": "water"}],
        "currents": [{"tag": "water", "way": "right", "variable": "boat", "value": 1}],
    }
    rt = play([".~~~~.", "......"], settings, start=(1, 0), facing="left")
    field.run(rt, 0.5)
    assert field.cell(rt) == (1, 0)  # not riding: the water leaves them alone
    set_variable(rt, "boat", 1)
    assert rest(rt) == (4, 0)  # carried to the shore and held there, not put ashore
    assert rt.game.save.event_context.get_variable("boat", 0) == 1


def test_a_current_into_a_wall_lets_the_player_walk_off(play):
    rt = play(["....", ".>>#", "...."], RIVER, start=(0, 1), facing="right")
    field.walk(rt, "right", 0.4)
    assert rest(rt) == (2, 1)
    field.walk(rt, "up", 0.4)
    assert rest(rt) == (2, 0)


def test_the_menu_opens_in_an_endless_current(play):
    rt = play([">v", "^<"], RIVER, start=(0, 0))
    field.run(rt, 2.0)
    assert rt._grid_walker.carrying is not None
    field.tap(rt, "back")
    field.run(rt, 0.2)
    assert rt._ui_mode != "field"


# -- characters and pushed things -----------------------------------------------------------------
def test_characters_are_carried_too_unless_the_row_is_the_players(play):
    people = [("Duck", "Map", (1, 0), {"behaviour": "still"}, "")]
    rt = play([".>>>>.", "......"], RIVER, start=(0, 1), people=people)
    field.run(rt, 0.3)
    assert rt.game.drawn_standing() and clip(rt, "Duck").startswith("idle")
    field.run(rt, 2.5)
    assert field.cell(rt, "Duck") == (5, 0) and not rt.game.drawn_standing()
    settings = {"currents": [{"tag": "river", "carries": "player"}]}
    rt = play([".>>>>.", "......"], settings, start=(0, 1), people=people)
    field.run(rt, 1.5)
    assert field.cell(rt, "Duck") == (1, 0)


def test_two_carried_characters_never_share_a_cell(play):
    people = [(f"Duck {n}", "Map", (n, 0), {"behaviour": "still"}, "") for n in (1, 2, 3)]
    rt = play([".>>>>#", "......"], RIVER, start=(0, 1), people=people)
    spots = set()
    for _ in range(30):
        field.run(rt, 0.1)
        now = [field.cell(rt, name) for name, *_ in people]
        assert len(set(now)) == 3
        spots.add(tuple(now))
    assert now == [(2, 0), (3, 0), (4, 0)]


def test_a_boulder_pushed_onto_ice_slides_to_the_end(play):
    people = [("Boulder", "Map", (2, 0), {"behaviour": "still"}, "")]
    settings = {**ICE, "push": {"switch": "strength", "names": ["Boulder"]}}
    rt = play(["...iiii.#"], settings, start=(0, 0), facing="right", people=people)
    set_switch(rt, "strength")
    field.walk(rt, "right", 0.7)
    field.run(rt, 2.0)
    assert field.cell(rt, "Boulder") == (7, 0)


def test_a_boulder_stays_still_on_ice_until_it_is_pushed(play):
    people = [("Boulder", "Map", (4, 0), {"behaviour": "still"}, "")]
    rt = play(["...iiii.#", "........."], ICE, start=(0, 1), people=people)
    field.run(rt, 1.0)
    assert field.cell(rt, "Boulder") == (4, 0)


def test_a_scripted_walk_crosses_ice_as_told(play):
    people = [("Guide", "Map", (2, 0), {"behaviour": "still"}, "")]
    steps = ["walk_right", "walk_right", "walk_down"]
    programs = {"go": [field.world("GRID_ROUTE", entity="Guide", steps=steps)]}
    rt = play(["..iiii..", "........"], ICE, start=(0, 1), people=people, programs=programs)
    rt.game.events.start("go")
    field.run(rt, 2.0)
    assert field.cell(rt, "Guide") == (4, 1)


# -- everything else stays as it was --------------------------------------------------------------
def test_a_project_without_such_floors_is_untouched(play):
    rt = play(["..iiii..."], {}, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.5)
    at = rest(rt)
    assert at[0] < 5 and rt._forced is None and rt.game.forced_floors is None


def test_a_save_made_on_the_ice_loads_standing(play):
    rt = play(["..iiii..."], ICE, start=(0, 0), facing="right")
    field.walk(rt, "right", 0.55)
    x, y = rt.game.save.player_position
    assert 32 < x < 96
    rt._grid_walker = None  # what a loaded game starts with
    rt.game.player.get(Transform).x = x
    field.run(rt, 0.3)
    assert rt._grid_walker.carrying is None and field.cell(rt)[0] < 6


# -- being noticed on the way ---------------------------------------------------------------------
def _watched(play, rows, settings, speed_key=None):
    from asteria.runtime.field.grid_actors import SightTrigger2DComponent

    people = [("Guard", "Map", (4, 2), {"behaviour": "still", "facing": "up"}, "halt")]

    def change(project):
        for entity in project.scenes()[0].entities():
            if entity.name == "Guard":
                sight = SightTrigger2DComponent()
                sight.range = 4
                entity.add_component(sight)

    halt = {"halt": [EventInstruction("SET_SWITCH", {"name": "halted", "value": True})]}
    return play(rows, settings, start=(0, 0), facing="right", people=people, programs=halt,
                change=change)  # fmt: skip


@pytest.mark.parametrize("settings", [{}, {"slides": [{"tag": "ice", "speed": 150}]}])
def test_a_guard_notices_somebody_who_never_stops(play, settings):
    rt = _watched(play, [".iiiiiii..", "..........", ".........."], settings)
    assert field.walk(rt, "right", 2.0, each=lambda r: r.game.sighting is not None)
    assert field.cell(rt) == (4, 0)
    field.run(rt, 2.0)
    assert rt.game.save.event_context.get_switch("halted")
    assert field.cell(rt, "Guard") == (4, 1)


def test_a_tile_that_moves_the_player_away_is_obeyed(play):
    x, y = field.centre((1, 2))
    away = field.world("TRANSFER", scene_id=field.scene_id("Map"), x=x, y=y)
    settings = {**ICE, "tile_actions": [{"tag": "river_up", "key": "step", "program": "away"}]}
    rows = ["..ii^ii.", "########", "........"]
    rt = play(rows, settings, start=(0, 0), facing="right", programs={"away": [away]})
    field.walk(rt, "right", 0.4)
    assert rest(rt) == (1, 2)
