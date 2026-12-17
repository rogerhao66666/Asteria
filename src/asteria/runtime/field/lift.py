"""A lift (world command ``LIFT``): the floors it goes to, the ride and the way out.

``floors`` is a list of ``{"label", "scene_id", "x", "y", "facing"}``, in the order shown;
``label_key`` is the label's line in the locale tables. ``switch`` / ``unless_switch`` hide a
floor until (or once) that switch is on. Choosing one shakes the view (``intensity``) and plays
``sound`` for ``duration`` seconds, then puts the player at the floor's place and plays
``arrive_sound``; ``fade`` darkens the map on the way. ``variable`` remembers the floor: its
``value``, or its number in the list from 1. A floor with no scene only does that: a cabin with
a map of its own, whose door asks the variable where it opens.

The floor the player is on is marked and nothing happens on choosing it: the floor on this map
(the nearest place, with several), else the one the variable holds.

``LIFT`` is a program in itself: ``lift_program`` writes it out of plain event commands, and the
event runner runs it where the command stands. The event goes on after the ride, and after a
choice that led nowhere.
"""

from __future__ import annotations

from asteria.events.program import EventInstruction, EventProgram
from asteria.rpg.text import data_text
from asteria.runtime.field.tile_rows import same_value

ANSWER = "@lift"  # the variable that holds the answer while the lift is asked
PLACE = ("scene_id", "x", "y", "facing")  # what a floor hands to TRANSFER
NOWHERE = 0  # the answer of a cancelled choice, and of the floor one is on already
FADE_SHARE = 0.25  # the part of the ride each fade takes


def open_floors(floors, context):
    """The floors one may choose now, each with its ``value`` filled in."""
    found = []
    for number, floor in enumerate(floors or (), 1):
        if not isinstance(floor, dict):
            raise ValueError("a lift's floor must be a table")
        if floor.get("switch") and not context.get_switch(str(floor["switch"])):
            continue
        if floor.get("unless_switch") and context.get_switch(str(floor["unless_switch"])):
            continue
        value = floor.get("value")
        found.append({**floor, "value": number if value in (None, "") else value})
    return found


def floor_here(floors, scene_id, at, held):
    """The index of the floor the player is on at ``at`` in ``scene_id``, else the one whose
    value is ``held`` (the lift's variable), else None."""
    best = None
    for index, floor in enumerate(floors):
        if str(floor.get("scene_id") or "") != scene_id:
            continue
        x, y = (float(floor.get(axis) or 0.0) for axis in ("x", "y"))
        far = abs(x - at[0]) + abs(y - at[1])
        if best is None or far < best[0]:
            best = (far, index)
    if best is not None:
        return best[1]
    if held in (None, "", 0):
        return None
    return next((i for i, floor in enumerate(floors) if same_value(held, floor["value"])), None)


def _world(command, **args):
    return EventInstruction("WORLD", {"command": command, "args": args})


def _ride(floor, args):
    """The instructions of one floor's ride."""
    seconds = max(0.0, float(args.get("duration", 1.5)))
    dark = seconds * FADE_SHARE if args.get("fade") else 0.0
    if args.get("sound"):
        yield _world("PLAY_SE", asset_id=args["sound"])
    intensity = float(args.get("intensity", 2.0))
    if intensity > 0 and seconds > 0:
        yield _world("CAMERA_SHAKE", intensity=intensity, duration=seconds)
    yield EventInstruction("WAIT", {"seconds": seconds - dark})
    if dark:
        yield _world("SCREEN_FADE", to=1.0, duration=dark)
        yield EventInstruction("WAIT", {"seconds": dark})
    if args.get("variable"):
        yield EventInstruction(
            "SET_VARIABLE", {"name": str(args["variable"]), "value": floor["value"]}
        )
    if floor.get("scene_id"):
        place = {k: floor[k] for k in PLACE if floor.get(k) not in (None, "")}
        yield _world("TRANSFER", **place)
    if args.get("arrive_sound"):
        yield _world("PLAY_SE", asset_id=args["arrive_sound"])
    if dark:
        yield _world("SCREEN_FADE", to=0.0, duration=dark)
        yield EventInstruction("WAIT", {"seconds": dark})


def lift_program(session, args):
    """The ``EventProgram`` of one use of the lift ``args``, for where the player is now."""
    context = session.save.event_context
    floors = open_floors(args.get("floors"), context)
    if not floors:
        raise ValueError("a lift needs a floor to go to")
    held = context.get_variable(str(args["variable"]), None) if args.get("variable") else None
    here = floor_here(floors, session.scene.id, session.save.player_position, held)
    lookup = session.data_lookup
    choices = []
    for index, floor in enumerate(floors):
        label = str(floor.get("label") or floor["value"])
        label = data_text.text_by_key(lookup, str(floor.get("label_key") or ""), label)
        if index == here:
            label = session.tr("lift.here", "{floor} (here)", floor=label)
        choices.append({"text": label, "value": NOWHERE if index == here else index + 1})
    prompt = data_text.text_by_key(
        lookup, str(args.get("prompt_key") or ""), str(args.get("prompt") or "")
    )
    ask = {
        "prompt": prompt or session.tr("lift.prompt", "Which floor?"),
        "choices": choices,
        "variable_name": ANSWER,
        "cursor": here or 0,
    }
    if args.get("cancel", True):
        ask["cancel"] = NOWHERE
    program = [EventInstruction("CHOICE", ask)]
    for index, floor in enumerate(floors):
        if index == here:
            continue
        ride = [*_ride(floor, args), EventInstruction("JUMP", {"label": "out"})]
        asked = {"source": "variable", "name": ANSWER, "operator": "==", "value": index + 1,
                 "scope_id": None}  # fmt: skip
        program.append(EventInstruction("IF_FALSE_SKIP", {"condition": asked, "count": len(ride)}))
        program += ride
    program.append(EventInstruction("LABEL", {"name": "out"}))
    program.append(EventInstruction("SET_VARIABLE", {"name": ANSWER, "value": NOWHERE}))
    program.append(EventInstruction("END"))
    return EventProgram(program, name="LIFT")


__all__ = ["ANSWER", "floor_here", "lift_program", "open_floors"]
