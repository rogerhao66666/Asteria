"""The names a field setting may pick from, gathered from the project: switches and variables
its events use, the Properties its tiles carry, its sounds, and the animations of its figures."""

from __future__ import annotations

import json

from asteria.editor.records.vocabulary import vocabulary_for, words

WAYS = ("down", "up", "left", "right")
SOUND_COMMANDS = ("PLAY_SE", "PLAY_ME", "PLAY_BGM")
SWITCH_KEYS = ("switch", "unless_switch", "done_switch", "reverse_switch", "run_switch")
VARIABLE_KEYS = (
    "variable", "variable_name", "way_variable", "unless", "pet_variable", "move_variable",
)  # fmt: skip


def _walk(value):
    """Every table inside ``value``."""
    if isinstance(value, dict):
        yield value
        value = value.values()
    elif not isinstance(value, (list, tuple)):
        return
    for item in value:
        yield from _walk(item)


def _instructions(document):
    project = getattr(document, "project", None)
    programs = getattr(project, "event_programs", None)
    for key in programs.ids() if programs is not None else ():
        yield from programs.require(key).instructions


def state_names(document, *extra):
    """``(switches, variables)`` named by the project's events, and in ``extra`` tables."""
    found = {"switch": set(), "variable": set()}
    tables = list(extra)
    for instruction in _instructions(document):
        kind = {"SET_SWITCH": "switch", "SET_VARIABLE": "variable"}.get(instruction.opcode)
        if kind and instruction.args.get("name"):
            found[kind].add(str(instruction.args["name"]))
        tables.append(instruction.args)
    for table in tables:
        for part in _walk(table):
            if part.get("source") in found and part.get("name"):  # a condition
                found[part["source"]].add(str(part["name"]))
            for kind, keys in (("switch", SWITCH_KEYS), ("variable", VARIABLE_KEYS)):
                found[kind].update(str(part[k]) for k in keys if isinstance(part.get(k), str))
    return tuple(tuple(sorted(n for n in names if n)) for names in found.values())


def argument_names(document, key):
    """Every name the project's events write under ``key``."""
    found = set()
    for instruction in _instructions(document):
        found.update(str(t[key]) for t in _walk(instruction.args) if isinstance(t.get(key), str))
    return tuple(sorted(n for n in found if n))


def tile_properties(document):
    """Every Property the project's tiles carry, by name."""
    views = getattr(document, "asset_views", None)
    found = set()
    for key in views.tileset_ids() if views is not None else ():
        for tile in views.tileset(key).tiles.values():
            found.update(tile.tags)
    return tuple(sorted(found))


def river_names(tags):
    """The names of which each tile says its own way: ``river_right``, ``river_down`` ->
    ``river``."""
    stems = {tag.rsplit("_", 1)[0] for tag in tags if tag.rsplit("_", 1)[-1] in WAYS}
    return tuple(sorted(s for s in stems if s))


def manifest_of(document):
    """The game folder's settings file as a table, or {}."""
    from asteria.editor.assets.image_tools import project_root

    try:
        path = project_root(document) / "playable_test_manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def sound_pairs(document):
    """``(id, name)`` of the sounds a game has: those its settings file names, its sound
    assets, and those its events play."""
    found = dict.fromkeys(manifest_of(document).get("audio") or ())
    if document is not None and getattr(document, "project", None) is not None:
        vocabulary = vocabulary_for(document)
        for kind in ("audio", "sound", "music"):
            found.update((c.value, c.label) for c in vocabulary.choices(f"assets:{kind}"))
    for instruction in _instructions(document):
        if instruction.args.get("command") in SOUND_COMMANDS:
            asset = (instruction.args.get("args") or {}).get("asset_id")
            if asset:
                found.setdefault(str(asset), None)
    return [(str(key), name or words(str(key))) for key, name in found.items()]


def clip_names(document):
    """The animations every way of which exists (``fish_down``, ``fish_up``... -> ``fish``)."""
    views = getattr(document, "asset_views", None)
    found = set()
    for key in views.clip_set_ids() if views is not None else ():
        names = set(getattr(views.clip_set(key), "clips", None) or ())
        stems = {name.rsplit("_", 1)[0] for name in names if name.endswith("_down")}
        found.update(s for s in stems if all(f"{s}_{way}" in names for way in WAYS))
    return tuple(sorted(found))


__all__ = [
    "clip_names",
    "manifest_of",
    "river_names",
    "sound_pairs",
    "state_names",
    "tile_properties",
]
