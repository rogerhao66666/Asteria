"""The game's clock in play (``rpg.world.clock.ClockRules``) and the alarms events set on it:
a plant that grows, a shop that restocks, someone who comes back tomorrow."""

from __future__ import annotations

import time

from asteria.rpg.world.clock import DAY
from asteria.runtime.session.support import GameSessionError

PLAYED = "clock.minutes"  # minutes gone by in play (mode "game", or no clock record)
SHIFT = "clock.shift"  # what SET_TIME moved the clock by
ALARM = "alarm."


def _local_minutes():
    """Minutes since a fixed midnight by the device's own clock and time zone."""
    now = time.localtime()
    return (now.tm_year * 366 + now.tm_yday) * DAY + now.tm_hour * 60 + now.tm_min


class ClockMixin:
    device_minutes = staticmethod(_local_minutes)

    @property
    def clock_rules(self):
        values = self.project.rpg_database.clock_rules
        return values[sorted(values)[0]] if values else None

    def clock_minutes(self):
        """The clock now, in minutes since a midnight (``% 1440``: the time of the day)."""
        rules, counters = self.clock_rules, self.world.counters
        shift = counters.get(SHIFT, 0.0)
        if rules is not None and rules.mode == "real":
            return self.device_minutes() + shift
        start = rules.start_hour * 60.0 if rules is not None else 0.0
        return start + counters.get(PLAYED, 0.0) + shift

    def _tick_clock(self, dt):
        rules = self.clock_rules
        if rules is None or rules.mode == "game":
            speed = rules.minutes_per_second if rules is not None else 1.0 / 60.0
            counters = self.world.counters
            if rules is not None or any(k.startswith(ALARM) for k in counters):
                counters[PLAYED] = counters.get(PLAYED, 0.0) + dt * speed

    def weekday(self):
        """0 (Monday) to 6, by the clock: the device's day, moved on by SET_TIME; a game clock
        starts on a Monday."""
        rules, shift = self.clock_rules, self.world.counters.get(SHIFT, 0.0)
        if rules is not None and rules.mode == "game":
            return int(self.clock_minutes() // DAY) % 7
        past = self.device_minutes() % DAY + shift
        return (self.device_weekday() + int(past // DAY)) % 7

    device_weekday = staticmethod(lambda: time.localtime().tm_wday)

    def day_part(self):
        """The part of the day now ("" without a clock or parts)."""
        rules = self.clock_rules
        part = rules.part_at(self.clock_minutes()) if rules is not None else None
        return part.part_id if part is not None else ""

    def day_light(self):
        """The colour the scene is seen through now, or None (no clock, indoors, white)."""
        rules = self.clock_rules
        if rules is None or self.scene is None or str(self.scene.id) in rules.indoor_scenes:
            return None
        color = rules.color_at(self.clock_minutes())
        return None if color == (255, 255, 255) else color

    def set_clock(self, hour=None, *, part="", add_minutes=0.0):
        """SET_TIME: go to the next ``hour`` (or the start of a ``part`` of the day), or let
        ``add_minutes`` pass."""
        counters = self.world.counters
        forward = float(add_minutes or 0.0)
        if part:
            rules = self.clock_rules
            hour = next(
                (p.start for p in (rules.parts if rules else ()) if p.part_id == part), None
            )
            if hour is None:
                raise GameSessionError(f"SET_TIME: unknown part of the day {part}")
        if hour is not None:
            forward += (float(hour) * 60.0 - self.clock_minutes()) % DAY
        counters[SHIFT] = counters.get(SHIFT, 0.0) + forward
        return self.clock_minutes()

    def set_alarm(self, alarm_id, minutes):
        """SET_ALARM: ``alarm:<id>`` reads "waiting" until ``minutes`` of the clock have gone
        by, then "done"; below 0 forgets it."""
        key = ALARM + str(alarm_id)
        if float(minutes) < 0:
            self.world.counters.pop(key, None)
            return None
        self.world.counters[key] = self.clock_minutes() + float(minutes)
        return self.world.counters[key]

    def alarm(self, alarm_id):
        due = self.world.counters.get(ALARM + str(alarm_id))
        if due is None:
            return ""
        return "done" if self.clock_minutes() >= due else "waiting"


__all__ = ["ALARM", "ClockMixin", "PLAYED", "SHIFT"]
