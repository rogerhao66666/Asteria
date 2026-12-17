"""Floors that carry whoever stands on them, on a grid field (``field.movement: "grid"``).

``field.slides``: rows of floors that slide (ice, oil, polished stone). Whoever steps onto one
is carried on the way they came, cell after cell, until a floor that does not slide, or
something in the way, stops them.

``field.currents``: rows of floors that push one way (a river, a conveyor belt, a gust of
wind), whether one stepped onto them or only stands there. ``way`` is the way it pushes
(``up``, ``down``, ``left``, ``right``); left out, each tile says its own with the Property
``<tag>_<way>`` (``river_right``, ``river_down``...), so one row does a river with bends.
While switch ``reverse_switch`` is on the whole current runs backwards, round its bends too;
``way_variable`` names a variable that holds the way instead (``still``: it does not push).

Every row takes the conditions of ``runtime/field/tile_rows.py`` (``tag``, ``unless_tag``,
``region``, ``scenes``, ``switch``, ``unless_switch``, ``variable`` / ``value``, ``unless`` /
``unless_value``) and:

* ``speed``: world units a second (the field's ``walk_speed`` when left out);
* ``steer``: true lets the player's keys decide at each cell; with none held the floor carries
  them. Without it the keys (walking, the action key) do nothing until it lets go;
* ``turn``: true turns whoever is carried the way they go (a current only: a slide goes the way
  one faces already);
* ``animate``: true plays the walk while carried (else the standing picture); ``clip``: the
  animation clip ``<clip>_<facing>`` instead;
* ``encounters``: false starts no random encounter on the cells passed;
* ``sound``: played as it takes hold of the player;
* ``carries``: ``everyone`` (the player, the map's grid characters and what is pushed), or only
  the ``player`` or the ``others``.

Nothing is carried into a wall, a person, a cell of another height or over a one-way edge; a
ledge is hopped when it may be jumped that way. A current that cannot push on lets the player
walk. The first row that fits a cell counts, currents before slides.
"""

from __future__ import annotations

from dataclasses import dataclass

from asteria.runtime.field.tile_rows import row_fits

STEP = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}
OPPOSITE = {"down": "up", "up": "down", "left": "right", "right": "left"}
CARRIES = ("everyone", "player", "others")
STILL = "still"


@dataclass(frozen=True, slots=True)
class Carry:
    """One cell's push: the way, the pace and the row it came from."""

    way: str
    speed: float
    row: dict

    @property
    def steer(self):
        return bool(self.row.get("steer"))

    @property
    def turn(self):
        return bool(self.row.get("turn"))

    @property
    def animate(self):
        return bool(self.row.get("animate"))


class ForcedFloors:
    """``field`` is the manifest's ``field`` table; ``session`` answers ``tile_keys_at(x, y)``
    (None with no tile map), ``scene`` and ``save.event_context``."""

    def __init__(self, field, session):
        self.slides = [r for r in field.get("slides") or () if isinstance(r, dict)]
        self.currents = [r for r in field.get("currents") or () if isinstance(r, dict)]
        self.size = float(field.get("grid_size", 16.0))
        self.walk_speed = float(field.get("walk_speed", 60.0) or 60.0)
        self.session = session

    def __bool__(self):
        return bool(self.slides or self.currents)

    def _keys(self, cell):
        keys_at = self.session.tile_keys_at
        if keys_at is None:
            return ()
        return keys_at((cell[0] + 0.5) * self.size, (cell[1] + 0.5) * self.size)

    def _speed(self, row):
        return max(1.0, float(row.get("speed") or self.walk_speed))

    def flow(self, cell, who="player"):
        """``(way, row)`` of the current on ``cell`` as it is laid out (not reversed), or
        None."""
        if not self.currents:
            return None
        keys = self._keys(cell)
        if not keys:
            return None
        scene, context = self.session.scene.name, self.session.save.event_context
        for row in self.currents:
            if str(row.get("carries") or CARRIES[0]) not in (CARRIES[0], who):
                continue
            way = str(row.get("way") or "")
            if not row_fits(row, keys, scene, context, tag=way in STEP):
                continue
            if way not in STEP:  # the tile says which way
                tag = row.get("tag", "")
                way = next((w for w in STEP if f"tag:{tag}_{w}" in keys), "")
                if not way and not (row.get("way_variable") and f"tag:{tag}" in keys):
                    continue
            if row.get("way_variable"):
                told = context.get_variable(str(row["way_variable"]), "")
                way = told if told in STEP else "" if told == STILL else way
            return way, row
        return None

    def _backwards(self, cell, way, who):
        """The way of a reversed current: to the cell that flows into this one (straight back
        when it does, else round the bend), or plainly back at its source."""
        back = OPPOSITE[way]
        for side in (back, *(w for w in STEP if w not in (back, way))):
            ox, oy = STEP[side]
            feeder = self.flow((cell[0] + ox, cell[1] + oy), who)
            if feeder is not None and feeder[0] == OPPOSITE[side]:
                return side
        return back

    def at(self, cell, came=None, who="player"):
        """The ``Carry`` of ``cell`` for ``who`` (``player`` / ``others``) standing on it who
        came there going ``came`` (None: did not just step onto it), or None."""
        found = self.flow(cell, who)
        if found is not None:
            way, row = found
            if not way:
                return None  # a current that stands still
            switch = row.get("reverse_switch")
            if switch and self.session.save.event_context.get_switch(str(switch)):
                way = self._backwards(cell, way, who)
            return Carry(way, self._speed(row), row)
        if came not in STEP or not self.slides:
            return None
        keys = self._keys(cell)
        scene, context = self.session.scene.name, self.session.save.event_context
        for row in self.slides:
            if not row.get("tag") and not row.get("region"):
                continue  # names no floor: a row just added in the editor
            if str(row.get("carries") or CARRIES[0]) not in (CARRIES[0], who):
                continue
            if row_fits(row, keys, scene, context):
                return Carry(came, self._speed(row), row)
        return None


__all__ = ["CARRIES", "Carry", "ForcedFloors"]
