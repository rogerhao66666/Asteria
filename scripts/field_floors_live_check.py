"""D113 in a real window, with posted key events: floors that slide, currents and their bends,
a boat carried along, fishing, and a lift of three and of fourteen floors.

    ASTERIA_MUTE=1 .venv/bin/python scripts/field_floors_live_check.py OUT
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
os.environ.setdefault("ASTERIA_MUTE", "1")

import pygame  # noqa: E402
import small_field as field  # noqa: E402

ICE = [
    "##############",
    "#...iiiiii...#",
    "#...iiiiii...#",
    "#...iii#ii...#",
    "#............#",
    "##############",
]
HALL = ["##########", "#........#", "#........#", "#........#", "##########"]


class Check:
    def __init__(self, out, made):
        self.out, self.made = out, made
        self.steps, self.driver = [], ""

    def build(self, name, maps, **more):
        rt = field.build(self.made / name, maps, size=(960, 640), zoom=4.0, **more)
        self.driver = pygame.display.get_driver()
        return rt

    def shot(self, name):
        pygame.image.save(pygame.display.get_surface(), str(self.out / f"{name}.png"))

    def want(self, name, ok, **facts):
        self.steps.append({"step": name, "ok": bool(ok), **facts})
        print(json.dumps(self.steps[-1], default=str), flush=True)


def slide(check):
    rt = check.build("slide", {"Ice": ICE}, start=(2, 1), facing="right",
                     field={"slides": [{"tag": "ice", "speed": 110}]})  # fmt: skip
    field.walk(rt, "right", 0.75)
    check.shot("slide_mid")
    middle = field.cell(rt)
    field.run(rt, 1.5)
    check.want("slides_to_the_far_side", field.cell(rt) == (10, 1), middle=middle)
    return rt


def boulder(check):
    rt = check.build(
        "boulder", {"Ice": ICE}, start=(2, 2), facing="right",
        field={"slides": [{"tag": "ice", "speed": 110}],
               "push": {"switch": "strength", "names": ["Boulder"]}},
        people=[("Boulder", "Ice", (3, 2), {"behaviour": "still"}, "")],
    )  # fmt: skip
    rt.game.save.event_context.set_switch("strength", True)
    field.walk(rt, "right", 0.6)
    field.run(rt, 0.15)
    check.shot("boulder_mid")
    field.run(rt, 1.5)
    at = field.cell(rt, "Boulder")
    check.want("a_pushed_boulder_slides_on", at == (10, 2), boulder=at, player=field.cell(rt))
    return rt


def river(check):
    rows = ["..............", "..>>>>>v......", ".......v......", ".......v......",
            ".......>>>>...", ".............."]  # fmt: skip
    current = {"tag": "river", "speed": 70, "reverse_switch": "turned"}
    rt = check.build("river", {"River": rows}, start=(2, 0), facing="down",
                     field={"currents": [current]})  # fmt: skip
    field.walk(rt, "down", 0.3)
    field.run(rt, 1.3)
    check.shot("river_mid")
    field.run(rt, 3.5)
    check.shot("river_end")
    check.want("carried_round_the_bends", field.cell(rt) == (11, 4), at=field.cell(rt))
    rt.game.save.event_context.set_switch("turned", True)
    field.run(rt, 0.3)
    field.walk(rt, "left", 0.3)
    field.run(rt, 5.5)
    check.shot("river_reversed_end")
    at = field.cell(rt)
    check.want("carried_back_while_the_switch_is_on", at[1] == 1 and at[0] <= 2, at=at)
    return rt


def boat(check):
    rows = ["..........", ".~~~~~~~~.", "..........", ".........."]
    rt = check.build(
        "boat", {"Lake": rows}, start=(1, 0), facing="down",
        field={"currents": [{"tag": "water", "way": "right", "speed": 60, "variable": "ride",
                             "value": "boat"}],
               "rides": [{"variable": "ride", "value": "boat", "tag": "water"}]},
    )  # fmt: skip
    field.walk(rt, "down", 0.4)
    check.want("on_foot_the_water_blocks", field.cell(rt) == (1, 0))
    rt.game.save.event_context.set_variable("ride", "boat")
    field.walk(rt, "down", 0.3)
    field.run(rt, 1.0)
    check.shot("boat_mid")
    field.run(rt, 2.5)
    check.want("the_boat_is_carried_along", field.cell(rt) == (8, 1), at=field.cell(rt))
    return rt


def obstacles(check):
    """A slide meets a ledge, another height, a one-way edge, a bridge and a door."""
    # the cell with the one-way edge slides too: only its edge can stop anybody there
    ice = {"slides": [{"tag": tag, "speed": 110} for tag in ("ice", "block_right")]}

    def slid(name, rows, ended, start=(0, 0), **more):
        rt = check.build(name, rows if isinstance(rows, dict) else {"Map": rows}, start=start,
                         facing="right", field=ice, **more)  # fmt: skip
        lifted = []
        field.walk(rt, "right", 0.7, each=lambda r: lifted.append(r.game.player_lift) and False)
        check.shot(name)
        field.run(rt, 2.5, each=lambda r: lifted.append(r.game.player_lift) and False)
        check.want(name, field.cell(rt) == ended, at=field.cell(rt), lifted=max(lifted))
        return rt

    slid("slide_hops_a_ledge", ["..iijii.."], (7, 0)).close()
    slid("slide_stops_at_another_height", ["suiib.."], (3, 0)).close()
    slid("slide_stops_at_a_one_way_edge", ["..iiif.."], (5, 0)).close()
    above = [("Guard", "Map", (3, 0), {"behaviour": "still", "height": 4}, "")]
    slid("slide_passes_under_a_bridge", ["uuiiiuu"], (5, 0), people=above).close()
    doors = [("Map", (4, 0), "Room", (1, 0))]
    maps = {"Map": ["..iidii.."], "Room": ["....."]}
    rt = slid("slide_goes_through_a_door", maps, (1, 0), doors=doors)
    check.want("the_door_leads_to_the_room", rt.game.scene.name == "Room")
    return rt


def fishing_battle(check):
    """A real battle on the line, with a hero and a fish made for it."""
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
        state = dict(
            project.game_start.rpg_state_data,
            party_actor_ids=["hero"],
            party_active_actor_ids=["hero"],
        )
        project.game_start = replace(project.game_start, rpg_state_data=state)

    row = {"tag": "water", "wait": 0.5, "react": 1.0, "catches": [{"encounter": "wild_pike"}]}
    rt = check.build("fishing_battle", {"Lake": ["....", "....", "~~~~"]}, start=(1, 1),
                     facing="down", change=fighters, field={"fishing": [row]})  # fmt: skip
    field.tap(rt, "act")
    field.run(rt, 3.0, each=lambda r: r._line is not None and r._line.phase == "bite")
    field.tap(rt, "act")
    field.run(rt, 3.0)
    check.shot("fishing_battle")
    check.want("a_battle_on_the_line", rt.game.mode == "battle", mode=rt.game.mode)
    return rt


def fishing(check):
    from asteria.rpg import ItemDefinition

    def carp(project):
        project.rpg_database.items["carp"] = ItemDefinition("carp", "Silver Carp")

    rows = ["............", "............", "...~~~~~~...", "...~~~~~~...", "............"]
    row = {"tag": "water", "wait": [1.2, 1.2], "react": 1.0, "clip": "fish",
           "catches": [{"item": "carp"}]}  # fmt: skip
    rt = check.build("fishing", {"Lake": rows}, start=(5, 1), facing="down", change=carp,
                     field={"fishing": [row]})  # fmt: skip

    def have():
        return rt.game.save.rpg_state.inventory.count("carp")

    field.tap(rt, "act")
    field.run(rt, 0.9)
    check.shot("fishing_wait")
    field.run(rt, 3.0, each=lambda r: r._line is not None and r._line.phase == "bite")
    field.run(rt, 0.1)
    check.shot("fishing_bite")
    field.tap(rt, "act")
    field.run(rt, 0.3)
    check.shot("fishing_hooked")
    field.run(rt, 0.9)
    check.shot("fishing_caught")
    check.want("a_bite_answered_is_a_catch", rt.game.fishing_result == "caught" and have() == 1)
    for _ in range(2):
        field.tap(rt, "ok")
        field.run(rt, 0.4)
    field.tap(rt, "act")
    field.run(rt, 3.2)
    check.shot("fishing_missed")
    check.want("a_bite_left_alone_is_lost", rt.game.fishing_result == "missed" and have() == 1)
    return rt


def lift(check, count, down, name):
    names = ["B1", "1F", *(f"{n}F" for n in range(2, count))]
    maps = {"1F": HALL, **{n: HALL for n in names if n != "1F"}}
    x, y = field.centre((4, 2))
    floors = [{"label": n, "scene_id": field.scene_id(n), "x": x, "y": y, "facing": "down"}
              for n in names]  # fmt: skip
    ride = field.world("LIFT", floors=floors, duration=1.2, intensity=3.0, fade=True)
    rt = check.build(name, maps, start=(1, 1), facing="right", programs={"lift": [ride]},
                     people=[("Panel", "1F", (2, 1), {}, "lift")])  # fmt: skip
    field.tap(rt, "act")
    field.run(rt, 0.4)
    for _ in range(down):
        field.tap(rt, "down")
        field.run(rt, 0.05)
    check.shot(f"{name}_choice")
    choice = rt.game.events.dialogue.choice
    picked = choice.choices[rt._choice_index(choice)].text
    field.tap(rt, "ok")
    field.run(rt, 0.5)
    check.shot(f"{name}_ride")
    field.run(rt, 2.0)
    check.shot(f"{name}_out")
    check.want(f"{name}_rides_to_the_floor_picked", rt.game.scene.name == picked, floor=picked)
    return rt


CASES = (slide, boulder, river, boat, obstacles, fishing, fishing_battle)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as made:
        check = Check(out, Path(made))
        for case in CASES:
            case(check).close()
        lift(check, 3, 1, "lift").close()
        lift(check, 14, 11, "lift_many").close()
    failed = [s["step"] for s in check.steps if not s["ok"]]
    result = {"check": "D113 floors that carry, fishing and lifts in a real window",
              "driver": check.driver, "steps": check.steps, "failed": failed,
              "pass": not failed and check.driver == "cocoa"}  # fmt: skip
    (out / "floors_results.json").write_text(
        json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({"driver": check.driver, "failed": failed}))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
