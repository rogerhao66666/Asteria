"""What a creature screen's setting is picked from: the project's own switches, variables, tile
and item Properties, scenes, events, species and items, so nothing has to be typed from memory.
A name of the author's own can still be written in the same box."""

from __future__ import annotations

from asteria.editor.events.field_names import state_names, tile_properties
from asteria.editor.records.vocabulary import vocabulary_for, words

PAGES = (  # what a start menu row opens
    ("party", "Party"),
    ("bag", "Bag of Items"),
    ("card", "Player Card"),
    ("dex", "Species List"),
    ("region", "Region Map"),
    ("navigator", "List of Pages"),
    ("save", "Save"),
    ("options", "Options"),
    ("close", "Close the Menu"),
)
SWITCHES = ("switch", "unless_switch", "dex_switch")
VARIABLES = ("variable",)


def _project(document):
    return getattr(document, "project", None)


def _tags(records):
    found = sorted({str(tag) for record in records for tag in getattr(record, "tags", ()) or ()})
    return [(tag, tag) for tag in found]


def _same(names):
    return [(name, name) for name in names]


def scene_names(document):
    project = _project(document)
    return [scene.name for scene in project.scenes()] if project is not None else []


def picks(document, path, data):  # noqa: C901 - one branch per kind of setting
    """``(pairs, words of the empty value, stem of a new name)`` for the setting at ``path`` of
    a screen whose settings are ``data``, or None when it is written."""
    key, table = path[-1], path[0]
    if isinstance(key, int):
        if len(path) > 1 and path[-2] == "badge_switches":
            key = "switch"
        else:
            return None
    if key in SWITCHES:
        return _same(state_names(document, data)[0]), "None", "switch"
    if key in VARIABLES:
        return _same(state_names(document, data)[1]), "None", "variable"
    project = _project(document)
    if key == "screen":
        return list(PAGES), None, None
    if key in ("tag", "unless_tag") and table == "backgrounds":
        return _same(tile_properties(document)), "Any Tile" if key == "tag" else "None", None
    if key == "weather" and table == "backgrounds":
        from asteria.runtime.scene.environment import WEATHER_KINDS

        return [(k, words(k)) for k in WEATHER_KINDS if k != "none"], "Any Weather", None
    if project is None:
        return None
    db = project.rpg_database
    if key == "encounter_tag":
        return _tags(db.encounters.values()), "Any Encounter", None
    if key == "tag" and "pockets" in path:
        pairs = [("capture", "Everything That Captures"), *_tags(db.items.values())]
        return list(dict(pairs).items()), "Everything Else", None
    if key == "species" and table != "strips":
        species = db.pet_species
        return [(k, r.display_name or k) for k, r in species.items()], None, None
    if key in ("item", "gift") and table == "bonus":
        found = vocabulary_for(document).choices("items")
        return [(c.value, c.label) for c in found], "None", None
    if key == "program":
        return [(k, words(k)) for k in project.event_programs.ids()], "None", None
    return None


__all__ = ["PAGES", "picks", "scene_names"]
