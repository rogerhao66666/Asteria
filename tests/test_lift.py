"""The lift (``LIFT``): the floors offered, the mark on the current one, the ride, the way out."""

import json

import pytest
import small_field as field

from asteria.events.program import EventInstruction
from asteria.runtime.field.lift import ANSWER, floor_here, open_floors

HALL = ["......", "......", "......"]
AT = {"B1": (1, 1), "1F": (3, 1), "2F": (4, 2)}


def floor(label, scene=None, **more):
    x, y = field.centre(AT[label])
    return {"label": label, "scene_id": field.scene_id(scene or label), "x": x, "y": y, **more}


@pytest.fixture
def play(tmp_path):
    def build(args, *, maps=None, start=(1, 0), programs=None, **more):
        ride = [field.world("LIFT", **args), EventInstruction("SET_SWITCH", {"name": "after"})]
        maps = maps or {name: HALL for name in ("1F", "B1", "2F")}
        programs = {"lift": ride, **(programs or {})}
        return field.build(tmp_path, maps, start=start, programs=programs, **more)

    return build


THREE = {"floors": [floor("B1"), floor("1F"), floor("2F", facing="up")], "duration": 0.6}


def ask(rt):
    rt.game.events.start("lift")
    field.run(rt, 0.1)
    return rt.game.events.dialogue.choice


def words(request):
    return [c.text for c in request.choices]


def test_the_floors_are_offered_with_the_one_we_are_on_marked(play):
    rt = play(THREE)
    request = ask(rt)
    assert request.prompt == "Which floor?" and words(request) == ["B1", "1F (here)", "2F"]
    assert request.cursor == 1


def test_choosing_rides_there_and_the_event_goes_on(play):
    rt = play(THREE)
    ask(rt)
    field.tap(rt, "down")
    field.tap(rt, "ok")
    shaken = []
    field.run(rt, 0.4, each=lambda r: shaken.append(r.tile_view.shake) and False)
    assert rt.game.scene.name == "1F" and any(abs(x) + abs(y) > 0.5 for x, y in shaken)
    field.run(rt, 0.6)
    assert rt.game.scene.name == "2F" and field.cell(rt) == AT["2F"] and rt.game.facing == "up"
    field.run(rt, 0.2)
    assert rt.tile_view.shake == (0.0, 0.0)
    context = rt.game.save.event_context
    assert context.get_switch("after") and not rt.game.event_busy
    assert context.get_variable(ANSWER, None) == 0


@pytest.mark.parametrize("key", ["ok", "back"])
def test_the_current_floor_and_cancel_lead_nowhere(play, key):
    rt = play(THREE)
    ask(rt)
    field.tap(rt, key)
    field.run(rt, 1.0)
    assert rt.game.scene.name == "1F" and field.cell(rt) == (1, 0)
    assert rt.game.save.event_context.get_switch("after") and not rt.game.event_busy


def test_cancel_can_be_refused(play):
    rt = play({**THREE, "cancel": False})
    ask(rt)
    field.tap(rt, "back")
    field.run(rt, 0.2)
    assert rt.game.events.dialogue.choice is not None


def test_a_floor_waits_for_its_switch(play):
    floors = [floor("B1", switch="key"), floor("1F"), floor("2F", unless_switch="fire")]
    rt = play({"floors": floors})
    assert words(ask(rt)) == ["1F (here)", "2F"]
    field.tap(rt, "back")
    field.run(rt, 0.2)
    for name in ("key", "fire"):
        rt.game.save.event_context.set_switch(name, True)
    assert words(ask(rt)) == ["B1", "1F (here)"]


def test_a_cabin_remembers_its_floor_in_a_variable(play):
    floors = [{"label": "Cellar"}, {"label": "Hall"}, {"label": "Roof", "value": "top"}]
    args = {"floors": floors, "variable": "lift.floor", "duration": 0.2}
    rt = play(args, maps={"Cabin": HALL})
    context = rt.game.save.event_context
    assert words(ask(rt)) == ["Cellar", "Hall", "Roof"]
    field.tap(rt, "down")
    field.tap(rt, "ok")
    field.run(rt, 0.6)
    assert context.get_variable("lift.floor") == 2 and rt.game.scene.name == "Cabin"
    assert words(ask(rt)) == ["Cellar", "Hall (here)", "Roof"]
    field.tap(rt, "down")
    field.tap(rt, "ok")
    field.run(rt, 0.6)
    assert context.get_variable("lift.floor") == "top"


def test_two_floors_of_one_map_are_told_apart_by_their_place(play):
    floors = [floor("B1", "1F"), floor("2F", "1F")]
    rt = play({"floors": floors, "duration": 0.2}, start=(4, 1))
    assert words(ask(rt)) == ["B1", "2F (here)"]
    field.tap(rt, "up")
    field.tap(rt, "ok")
    field.run(rt, 0.6)
    assert field.cell(rt) == AT["B1"]


def test_sounds_and_the_dark(play):
    args = {**THREE, "sound": "hum", "arrive_sound": "ding", "fade": True, "duration": 0.8}
    rt = play(args)
    played, dark = [], []
    rt.audio.play_effect = lambda asset, **k: played.append(asset)
    rt.audio.handle_world_request = lambda c: played.append(c.args.get("asset_id"))
    ask(rt)
    field.tap(rt, "up")
    field.tap(rt, "ok")
    field.run(rt, 1.6, each=lambda r: dark.append(r.field_effects.fade_alpha) and False)
    assert played == ["hum", "ding"] and rt.game.scene.name == "B1"
    assert max(dark) > 0.95 and rt.field_effects.fade_alpha == 0.0


def test_no_shake_and_no_time(play):
    rt = play({**THREE, "duration": 0, "intensity": 0})
    ask(rt)
    field.tap(rt, "up")
    field.tap(rt, "ok")
    field.run(rt, 0.1)
    assert rt.game.scene.name == "B1" and rt.tile_view.shake == (0.0, 0.0)


def test_a_save_made_at_the_choice_goes_on(play):
    rt = play(THREE)
    ask(rt)
    events = rt.game.events
    saved = json.loads(json.dumps(events.snapshot()))
    assert list(saved["inline"]) and saved["program_id"].startswith("@LIFT")
    events.stop()
    events.restore(saved)
    field.tap(rt, "down")
    field.tap(rt, "ok")
    field.run(rt, 1.0)
    assert rt.game.scene.name == "2F" and rt.game.save.event_context.get_switch("after")


def test_a_called_lift_returns_to_the_event_that_called_it(play):
    done = EventInstruction("SET_SWITCH", {"name": "outer"})
    rt = play(THREE, programs={"outer": [EventInstruction("CALL", {"program_id": "lift"}), done]})
    rt.game.events.start("outer")
    field.run(rt, 0.1)
    field.tap(rt, "back")
    field.run(rt, 0.2)
    switch = rt.game.save.event_context.get_switch
    assert switch("after") and switch("outer")


def test_labels_follow_the_players_language(play):
    from asteria.rpg.text.localization import LocaleTable, MessageSettings

    def translated(project):
        table = LocaleTable("en", {"floor.one": "Lobby", "lift.here": "* {floor}", "go": "Up?"})
        project.rpg_database.locale_tables["en"] = table
        settings = MessageSettings("words", default_locale="en")
        project.rpg_database.message_settings["words"] = settings

    floors = [floor("1F", label_key="floor.one"), floor("2F")]
    rt = play({"floors": floors, "prompt": "Where to?", "prompt_key": "go"}, change=translated)
    request = ask(rt)
    assert request.prompt == "Up?" and words(request) == ["* Lobby", "2F"]


def test_a_lift_with_nowhere_to_go_is_the_programs_mistake(play):
    rt = play({"floors": [floor("B1", switch="never")]})
    with pytest.raises(Exception, match="needs a floor"):
        rt.game.events.start("lift")
        rt.game.events.update(0.0)


def test_the_rules_alone():
    class Context:
        def get_switch(self, name):
            return name == "on"

    rows = [{"label": "a", "switch": "off"}, {"label": "b", "switch": "on"}, {"label": "c"}]
    found = open_floors(rows, Context())
    assert [(f["label"], f["value"]) for f in found] == [("b", 2), ("c", 3)]
    assert floor_here(found, "x", (0, 0), "3") == 1
    assert floor_here(found, "x", (0, 0), None) is None
