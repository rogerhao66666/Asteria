"""The conditions a manifest row about tiles may carry (``field.tile_actions``,
``field.slides``, ``field.currents``, ``field.fishing``): which tile, where and when.

* ``tag``: the tile has this Property; ``unless_tag``: it has not; ``region``: the number
  painted there on the map's region layer;
* ``scenes``: only in the scenes of these names;
* ``switch``: only while this switch is on; ``unless_switch``: only while this one is off;
* ``variable`` and ``value``: only while the variable has that value (a ride of
  ``field.rides`` is one: "only while on the boat"); ``unless`` and ``unless_value``: only
  while it has another.

Each may be left out, or left empty, and then does not matter.
"""

from __future__ import annotations


def same_value(held, wanted):
    """Whether a variable holds ``wanted`` (1 and "1" are the same value: an editor's field
    may have written either)."""
    return held == wanted or str(held) == str(wanted)


def row_fits(row, keys, scene_name, context, *, tag=True):
    """Whether ``row`` speaks of a tile whose area keys are ``keys``, in the scene
    ``scene_name``, now. ``tag`` False leaves its ``tag`` to the caller."""
    if tag and row.get("tag") and f"tag:{row['tag']}" not in keys:
        return False
    if row.get("unless_tag") and f"tag:{row['unless_tag']}" in keys:
        return False
    if row.get("region") not in (None, "", 0) and f"region:{row['region']}" not in keys:
        return False
    if row.get("scenes") and scene_name not in row["scenes"]:
        return False
    if row.get("switch") and not context.get_switch(str(row["switch"])):
        return False
    if row.get("unless_switch") and context.get_switch(str(row["unless_switch"])):
        return False
    if row.get("variable"):
        held = context.get_variable(str(row["variable"]), 0)
        if not same_value(held, row.get("value", 0)):
            return False
    if row.get("unless"):
        if same_value(context.get_variable(str(row["unless"]), 0), row.get("unless_value", 0)):
            return False
    return True


__all__ = ["row_fits", "same_value"]
