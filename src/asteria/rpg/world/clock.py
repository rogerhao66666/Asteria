"""The game's clock (Game Systems > Clock): parts of the day, their light, and whether time is
the player's own clock or runs with play.

Without a record there is no clock: the part of the day is "" and nothing waits for one.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

CLOCK_MODES = ("real", "game")
DAY = 24 * 60  # minutes


@dataclass(frozen=True, slots=True)
class DayPart:
    """``part_id`` from ``start`` (an hour, 6.5 = half past six) until the next part starts;
    the map is seen through ``color`` (r, g, b; white = as it is)."""

    part_id: str
    start: float = 0.0
    color: tuple = (255, 255, 255)

    def __post_init__(self):
        s = object.__setattr__
        part_id = str(self.part_id or "").strip()
        if not part_id:
            raise ValueError("a part of the day needs a name")
        s(self, "part_id", part_id)
        start = float(self.start)
        if not 0.0 <= start < 24.0:
            raise ValueError("a part of the day starts between 0 and 24")
        s(self, "start", start)
        color = tuple(max(0, min(255, int(c))) for c in self.color or (255, 255, 255))
        if len(color) != 3:
            raise ValueError("a colour is r, g, b")
        s(self, "color", color)

    def to_data(self):
        return {"part_id": self.part_id, "start": self.start, "color": list(self.color)}


@dataclass(frozen=True, slots=True)
class ClockRules:
    """``mode`` ``real``: the time of the device the game is played on; ``game``: it starts at
    ``start_hour`` and ``minutes_per_second`` pass for every second in the field.
    ``blend_minutes``: how long one part's light takes to turn into the next one's.
    ``indoor_scenes``: scenes (by id) the day's light does not reach."""

    rules_id: str
    mode: str = "real"
    start_hour: float = 8.0
    minutes_per_second: float = 1.0
    parts: tuple = ()
    blend_minutes: float = 30.0
    indoor_scenes: tuple = ()

    def __post_init__(self):
        s = object.__setattr__
        rules_id = str(self.rules_id or "").strip()
        if not rules_id:
            raise ValueError("rules_id is required")
        s(self, "rules_id", rules_id)
        if self.mode not in CLOCK_MODES:
            raise ValueError(f"mode must be one of {CLOCK_MODES}")
        for name in ("start_hour", "minutes_per_second", "blend_minutes"):
            value = float(getattr(self, name))
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be >= 0")
            s(self, name, value)
        if self.start_hour >= 24:
            raise ValueError("start_hour must be below 24")
        parts = tuple(p if isinstance(p, DayPart) else DayPart(**p) for p in self.parts or ())
        if len({p.part_id for p in parts}) != len(parts):
            raise ValueError("two parts of the day have the same name")
        s(self, "parts", tuple(sorted(parts, key=lambda p: p.start)))
        s(self, "indoor_scenes", tuple(str(x) for x in self.indoor_scenes or () if str(x)))

    def part_at(self, minutes):
        """The :class:`DayPart` at ``minutes`` (since some midnight), or None without parts.
        Before the first one starts it is still the last one of the day before."""
        if not self.parts:
            return None
        hour = (minutes % DAY) / 60.0
        return next((p for p in reversed(self.parts) if p.start <= hour), self.parts[-1])

    def color_at(self, minutes):
        """The light at ``minutes``: the part's colour, turning from the one before."""
        part = self.part_at(minutes)
        if part is None:
            return (255, 255, 255)
        since = (minutes - part.start * 60.0) % DAY
        if not self.blend_minutes or since >= self.blend_minutes or len(self.parts) < 2:
            return part.color
        before = self.parts[self.parts.index(part) - 1].color
        share = since / self.blend_minutes
        return tuple(round(a + (b - a) * share) for a, b in zip(before, part.color, strict=True))

    def to_data(self):
        return {
            "schema": "asteria.rpg.clock_rules",
            "version": 1,
            "rules_id": self.rules_id,
            "mode": self.mode,
            "start_hour": self.start_hour,
            "minutes_per_second": self.minutes_per_second,
            "parts": [p.to_data() for p in self.parts],
            "blend_minutes": self.blend_minutes,
            "indoor_scenes": list(self.indoor_scenes),
        }

    @classmethod
    def from_data(cls, data):
        if data.get("schema") != "asteria.rpg.clock_rules" or data.get("version") != 1:
            raise ValueError("unsupported clock rules")
        values = {k: v for k, v in data.items() if k not in ("schema", "version")}
        return cls(**values)


__all__ = ["CLOCK_MODES", "ClockRules", "DAY", "DayPart"]
