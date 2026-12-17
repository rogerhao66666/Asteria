"""Casting a line at the tile ahead: ``field.fishing`` and the ``FISH`` command."""

import random
from types import SimpleNamespace

import pytest
import small_field as field

from asteria.events.program import EventInstruction
from asteria.rpg import ItemDefinition
from asteria.runtime.field.fishing import Line, pick_catch, wait_seconds

POND = ["......", ".~~~~.", ".~~~~."]
FISH = {"tag": "water", "wait": 0.5, "react": 0.5, "catches": [{"item": "carp"}]}


def _items(project):
    for item in ("carp", "boot", "old_rod", "good_rod"):
        project.rpg_database.items[item] = ItemDefinition(item, item.replace("_", " ").title())


@pytest.fixture
def play(tmp_path):
    def build(rows, *, maps=None, start=(1, 0), facing="down", rods=(), change=_items, **more):
        settings = {"fishing": rows, **more.pop("field", {})}
        rt = field.build(tmp_path, maps or {"Lake": POND}, start=start, facing=facing,
                         field=settings, change=change, **more)  # fmt: skip
        for rod in rods:
            rt.game.save.rpg_state.inventory.add(rod, 1)
        rt.notes = []
        tell = rt.game.notify
        rt.game.notify = lambda text, **k: (rt.notes.append(text), tell(text, **k))
        return rt

    return build


def count(rt, item):
    return rt.game.save.rpg_state.inventory.count(item)


def until(rt, phase, seconds=6.0):
    return field.run(rt, seconds, each=lambda r: r._line is not None and r._line.phase == phase)


# -- the rules ------------------------------------------------------------------------------------
def _context(**switches):
    return SimpleNamespace(
        get_switch=lambda name: switches.get(name, False), get_variable=lambda name, d=None: d
    )


def test_the_catch_is_picked_by_weight_among_the_rows_that_fit():
    row = {
        "catches": [
            {"item": "carp", "weight": 3},
            {"item": "eel", "weight": 1},
            {"item": "ghost", "weight": 99, "switch": "night"},
            {"item": "crab", "weight": 99, "scenes": ["Shore"]},
            {"item": "never", "weight": 0},
        ]
    }
    rng = random.Random(4)
    got = [pick_catch(row, (), "Lake", _context(), rng)["item"] for _ in range(800)]
    assert set(got) == {"carp", "eel"} and 2.2 < got.count("carp") / got.count("eel") < 4.2
    assert pick_catch(row, (), "Lake", _context(night=True), rng)["item"] in {"ghost", "carp"}
    assert pick_catch({"catches": [{"weight": 5}]}, (), "Lake", _context(), rng) is None
    assert pick_catch({}, (), "Lake", _context(), rng) is None


def test_the_wait_is_a_range_or_one_number():
    rng = random.Random(1)
    assert all(2 <= wait_seconds({"wait": [2, 3]}, rng) <= 3 for _ in range(50))
    assert wait_seconds({"wait": 1.5}, rng) == 1.5 and wait_seconds({"wait": [2]}, rng) == 2
    assert 1 <= wait_seconds({}, rng) <= 4


def test_several_bites_in_a_row_and_a_key_pressed_too_early():
    line = Line({"wait": 1, "bites": 2}, (0, 0), {"item": "x"}, random.Random(1))
    line.update(0.5, False)
    line.update(0.1, True)  # before the bite: ignored
    assert line.phase == "wait" and not line.result
    assert line.update(1.0, False) == "bite" and line.update(0.1, True) == "tug"
    assert line.update(0.6, False) == "bite" and line.update(0.1, True) == "hooked"
    assert line.update(1.0, False) == "caught"
    line = Line({"wait": 1, "early": "miss"}, (0, 0), {"item": "x"}, random.Random(1))
    line.update(0.5, False)
    assert line.update(0.1, True) == "missed" == line.result


# -- in the game ----------------------------------------------------------------------------------
def test_cast_bite_and_catch_with_the_action_key(play):
    rt = play([FISH])
    field.tap(rt, "act")
    assert rt._line is not None and rt.game._rpg_value("fishing") == "open"
    field.walk(rt, "right", 0.2)
    assert field.cell(rt) == (1, 0)  # the keys are the line's
    assert until(rt, "bite")
    field.tap(rt, "act")
    field.run(rt, 1.0)
    assert count(rt, "carp") == 1 and rt._line is None
    assert rt.game._rpg_value("fishing") == "" and rt.game.fishing_result == "caught"
    assert rt.notes[0] == "Got one!"
    field.walk(rt, "right", 0.5)
    assert field.cell(rt) != (1, 0)


def test_a_bite_not_answered_gets_away(play):
    rt = play([FISH])
    field.tap(rt, "act")
    assert until(rt, "bite")
    field.run(rt, 1.0)
    assert count(rt, "carp") == 0 and rt.game.fishing_result == "missed"
    assert rt.notes == ["It got away"]


def test_nothing_bites_and_cancel_takes_the_line_in(play):
    rt = play([{**FISH, "bite_chance": 0}])
    field.tap(rt, "act")
    field.run(rt, 2.0)
    assert rt.notes == ["Nothing bites"] and rt.game.fishing_result == "nothing"
    field.tap(rt, "act")
    field.run(rt, 0.2)
    field.tap(rt, "back")
    assert rt._line is None and rt._ui_mode == "field" and rt.game.fishing_result == "stopped"


def test_the_rod_in_the_bag_decides_the_row(play):
    rows = [
        {**FISH, "item": "good_rod", "catches": [{"item": "carp"}]},
        {**FISH, "item": "old_rod", "catches": [{"item": "boot"}]},
    ]
    rt = play(rows)
    field.tap(rt, "act")
    assert rt._line is None  # no rod
    rt.game.save.rpg_state.inventory.add("old_rod", 1)
    field.tap(rt, "act")
    assert rt._line.row is not None and rt._line.catch == {"item": "boot"}
    field.tap(rt, "back")
    rt.game.save.rpg_state.inventory.add("good_rod", 1)
    field.tap(rt, "act")
    assert rt._line.catch == {"item": "carp"}


def test_only_at_water_in_its_scenes_and_on_its_key(play):
    rt = play([{**FISH, "scenes": ["Sea"]}])
    field.tap(rt, "act")
    assert rt._line is None
    rt = play([FISH], facing="right")
    field.tap(rt, "act")
    assert rt._line is None  # faces the grass
    rt = play([{**FISH, "key": "none"}])
    field.tap(rt, "act")
    assert rt._line is None


def test_somebody_at_the_water_is_talked_to_instead(play):
    people = [("Angler", "Lake", (1, 1), {"behaviour": "still"}, "hi")]
    talk = {"hi": [EventInstruction("DIALOGUE", {"speaker": "Angler", "text": "Quiet!"})]}
    rt = play([FISH], people=people, programs=talk)
    field.tap(rt, "act")
    assert rt.game.pending_dialogue is not None and rt._line is None


def test_a_battle_on_the_line(play, monkeypatch):
    rt = play([{**FISH, "catches": [{"encounter": "wild_pike"}]}])
    began = []
    monkeypatch.setattr(rt.game, "can_start_wild", lambda: True)
    monkeypatch.setattr(rt.game, "start_encounter", lambda key, **k: began.append(key))
    field.tap(rt, "act")
    assert until(rt, "bite")
    field.tap(rt, "ok")  # the confirm key answers too
    field.run(rt, 1.0)
    assert began == ["wild_pike"]


def test_nothing_bites_when_no_creature_could_fight_it(play, monkeypatch):
    rt = play([{**FISH, "catches": [{"encounter": "wild_pike"}]}])
    monkeypatch.setattr(rt.game, "can_meet_wild", lambda: False)
    field.tap(rt, "act")
    field.run(rt, 2.0)
    assert rt.game.fishing_result == "nothing"


def test_nothing_bites_for_an_empty_party(play):
    """Nobody to fight it: the game said so by stopping with an error."""
    rt = play([{**FISH, "catches": [{"encounter": "wild_pike"}]}])
    assert not rt.game.save.rpg_state.party_active_actor_ids and not rt.game.can_start_wild()
    field.tap(rt, "act")
    field.run(rt, 2.0)
    assert rt.game.fishing_result == "nothing" and rt.game.mode == "field"


def test_an_event_casts_and_waits_for_the_line(play):
    result = {"source": "rpg", "name": "fishing_result", "operator": "==", "value": "caught",
              "scope_id": None}  # fmt: skip
    programs = {
        "cast": [
            field.world("FISH", item_id="old_rod"),
            EventInstruction("IF_FALSE_SKIP", {"condition": result, "count": 1}),
            EventInstruction("SET_SWITCH", {"name": "dinner", "value": True}),
        ],
        "bottle": [EventInstruction("SET_SWITCH", {"name": "letter", "value": True})],
    }
    rows = [{**FISH, "key": "none", "item": "old_rod", "catches": [{"program": "bottle"}]}]
    rt = play(rows, rods=["old_rod"], programs=programs)
    rt.game.events.start("cast")
    field.run(rt, 0.1)
    assert rt._line is not None and rt.game.event_busy
    assert until(rt, "bite")
    field.tap(rt, "act")
    field.run(rt, 1.5)
    switch = rt.game.save.event_context.get_switch
    assert switch("dinner") and switch("letter") and not rt.game.event_busy


def test_an_event_with_nowhere_to_cast_goes_on(play):
    programs = {"cast": [field.world("FISH"), EventInstruction("SET_SWITCH", {"name": "on"})]}
    rt = play([{**FISH, "item": "good_rod"}], programs=programs)
    rt.game.events.start("cast")
    field.run(rt, 0.3)
    assert rt.game.save.event_context.get_switch("on")
    assert rt.notes == ["There is nowhere to fish here"]
    assert rt.game._rpg_value("fishing_result") == "no_place"


def test_the_clip_and_the_mark_show_only_while_fishing(play):
    rt = play([{**FISH, "clip": "fish"}], field={"emotes": {"exclamation": "art/player.png"}})
    field.tap(rt, "act")
    player = rt.game.player.id
    assert rt.game.route_clips[player] == "fish"
    assert until(rt, "bite") and rt.game.emotes[player][0] == "exclamation"
    field.tap(rt, "act")
    assert player not in rt.game.emotes
    field.run(rt, 1.0)
    assert player not in rt.game.route_clips


def test_a_guard_who_notices_the_angler_ends_the_cast(play):
    rt = play([{**FISH, "wait": 5}])
    field.tap(rt, "act")
    rt.game.sighting = {"entity": "nobody", "phase": "emote", "time": 0.0}
    field.run(rt, 0.1)
    assert rt._line is None and rt.game.fishing_result == "stopped"


def test_a_caught_battle_opens_in_a_project_with_no_battle_records(play):
    """No battle theme and no turn scheduler of its own: the plain ones do."""
    from dataclasses import replace

    from asteria.rpg import (
        ActorDefinition,
        EncounterDefinition,
        EncounterMember,
        EnemyDefinition,
    )

    def fighters(project):
        db = project.rpg_database
        db.add_actor(ActorDefinition("hero", "Angler", base_resources={"hp": 60}))
        db.add_enemy(EnemyDefinition("pike", resources={"hp": 30}))
        db.add_encounter(EncounterDefinition("wild_pike", members=[EncounterMember("pike")]))
        party = {"party_actor_ids": ["hero"], "party_active_actor_ids": ["hero"]}
        state = {**project.game_start.rpg_state_data, **party}
        project.game_start = replace(project.game_start, rpg_state_data=state)

    rt = play([{**FISH, "catches": [{"encounter": "wild_pike"}]}], change=fighters)
    field.tap(rt, "act")
    assert until(rt, "bite")
    field.tap(rt, "act")
    field.run(rt, 2.0)
    assert rt.game.mode == "battle" and rt.game.battle.members.keys() == {"hero", "pike:1"}
