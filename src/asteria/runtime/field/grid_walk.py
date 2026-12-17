"""Grid walking for the field: the player moves a whole cell at a time, as in tile-based handheld
RPGs.

Standing still, a short press of a direction only turns the player to face it; holding it (or
pressing the direction already faced) starts a step to the next cell when that cell is free.
A step always ends on the centre of a cell, and the next direction is read only there, so the
player never stands between cells. Holding the run action steps at ``run_speed``.

A project turns it on with the playtest manifest's ``field.movement: "grid"`` and may set
``field.grid_size`` (16), ``field.walk_speed`` (60 world units a second: one 16-unit cell in
16 frames), ``field.run_speed`` (120), ``field.run_action`` ("run") and ``field.turn_time``
(seconds a press must last before a standing player walks instead of only turning, 0.1).

A ledge: when the cell ahead cannot be entered but ``ledge(x, y, facing)`` says it is a ledge
that may be jumped that way, the player hops over it to the cell beyond (when that one is free),
at walking pace, rising up to ``field.jump_height`` (12) world units; ``lift`` is the height
above the ground at the moment, for the view to draw the player raised.

A floor that carries: ``carried(x, y, came)`` gives the push of the cell the player stands on
(``runtime/field/forced_movement.py``), else None. It decides the next step instead of the keys
(``steer``: after them) until it lets go or nothing lets it through; ``carrying`` is that push
while it moves the player.
"""

from __future__ import annotations

from math import pi, sin

FACING_STEP = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}


class GridWalker:
    def __init__(self, settings=None):
        settings = dict(settings or {})
        self.size = float(settings.get("grid_size", 16.0))
        self.walk_speed = float(settings.get("walk_speed", 60.0))
        self.run_speed = float(settings.get("run_speed", 120.0))
        self.run_action = str(settings.get("run_action", "run"))
        self.turn_time = float(settings.get("turn_time", 0.1))
        self.jump_height = float(settings.get("jump_height", 12.0))
        self.jump = None  # (start x, start y, length) while hopping a ledge
        self.lift = 0.0  # height above the ground now (a ledge hop)
        self.target = None  # the cell centre being walked to
        self.held = 0.0  # how long the current direction has been held while standing
        self.held_direction = None
        self.pressed_facing = None  # the facing when that direction was first pressed
        self.way = "down"  # the way of the step under way
        self.came = None  # the way of the step that just ended (a slippery floor goes on that way)
        self.carrying = None  # the push (``Carry``) behind the step under way
        self.left_at = None  # where the last step left the player: moved since, it begins anew

    def centre(self, x, y):
        """The centre of the cell holding ``(x, y)``."""
        size = self.size
        return (int(x // size) * size + size / 2, int(y // size) * size + size / 2)

    @staticmethod
    def direction(dx, dy):
        if not dx and not dy:
            return None
        if abs(dx) > abs(dy):
            return "right" if dx > 0 else "left"
        return "down" if dy > 0 else "up"

    def _set_off(self, x, y, way, blocked, ledge):
        """Begin a step (or a hop over a ledge) ``way`` from the cell centred at ``(x, y)``;
        False when the cell there cannot be entered."""
        ox, oy = FACING_STEP[way]
        tx, ty = x + ox * self.size, y + oy * self.size
        if blocked(tx, ty):
            beyond = (tx + ox * self.size, ty + oy * self.size)
            if ledge is None or not ledge(tx, ty, way) or blocked(*beyond):
                return False
            self.jump = (x, y, 2 * self.size)  # a ledge: hop over it
            tx, ty = beyond
        self.target, self.way = (tx, ty), way
        return True

    def _carry_on(self, x, y, wanted, blocked, ledge, carried):
        """Let the floor decide the step from ``(x, y)``: the push (or the held direction it
        lets through, ``steer``) that began one, as ``(facing or None,)``; None when it holds
        nobody or cannot push on."""
        push = carried(x, y, self.came) if carried is not None else None
        if push is None:
            return None
        if push.steer and wanted is not None and self._set_off(x, y, wanted, blocked, ledge):
            return (wanted,)
        self.carrying = push  # (``blocked`` may ask whether the player wants this)
        if self._set_off(x, y, push.way, blocked, ledge):
            return (push.way if push.turn else None,)
        self.carrying = None
        return None

    def step(self, transform, facing, dx, dy, dt, blocked, *, running=False, ledge=None,
             carried=None, _rest=False):  # fmt: skip
        """Advance by ``dt``; returns ``(facing, moving)``. ``blocked(x, y)`` says whether the
        cell centred at a point cannot be entered; ``ledge(x, y, facing)`` whether that cell is
        a ledge that may be jumped going ``facing``; ``carried(x, y, came)`` the push of the
        floor there."""
        wanted = self.direction(dx, dy)
        if self.target is None:
            cx, cy = self.centre(transform.x, transform.y)
            transform.x, transform.y = cx, cy  # a player never rests between cells
            self.carrying = None
            pushed = self._carry_on(cx, cy, wanted, blocked, ledge, carried)
            if pushed is not None:
                facing = pushed[0] or facing
                self.held, self.held_direction, self.pressed_facing = 0.0, None, None
            else:
                self.came = None  # at rest: a floor turned to ice now carries nobody off
                if wanted is None:
                    self.held, self.held_direction, self.pressed_facing = 0.0, None, None
                    return facing, False
                if wanted != self.held_direction:
                    self.held_direction, self.held, self.pressed_facing = wanted, 0.0, facing
                else:
                    self.held += dt
                if wanted != self.pressed_facing and self.held < self.turn_time:
                    return wanted, False  # a press away from the facing: a tap turns on the spot
                if not self._set_off(cx, cy, wanted, blocked, ledge):
                    return wanted, False  # walking into a wall: the player only faces it
                facing = wanted
        speed = self.walk_speed if self.jump or not running else self.run_speed
        if self.carrying is not None and not self.jump:
            speed = self.carrying.speed
        tx, ty = self.target
        left = speed * dt
        distance = abs(tx - transform.x) + abs(ty - transform.y)
        if _rest:  # what is left of a frame never ends a second step: each cell gets its say
            left = min(left, distance * 0.99)
        if distance <= left:
            transform.x, transform.y = tx, ty
            self.target = None
            self.lift = 0.0
            self.came = self.way
            if self.jump is not None:  # landed: a hop always ends standing
                self.jump = None
                return facing, True
            # still holding a direction: carry the rest of this frame into the next step
            goes_on = carried is not None and carried(tx, ty, self.came) is not None
            if wanted is not None or goes_on:
                spare = (left - distance) / speed if speed else 0.0
                if wanted is not None:
                    self.held = self.turn_time
                    self.held_direction, self.pressed_facing = wanted, wanted
                if spare > 0:
                    return self.step(transform, facing, dx, dy, spare, blocked, running=running,
                                     ledge=ledge if carried is not None else None,
                                     carried=carried, _rest=True)  # fmt: skip
            return facing, True
        ox, oy = FACING_STEP[self.way]
        transform.x += ox * left
        transform.y += oy * left
        if self.jump is not None:
            sx, sy, length = self.jump
            done = (abs(transform.x - sx) + abs(transform.y - sy)) / length
            self.lift = self.jump_height * sin(pi * min(1.0, done))
        return facing, True


__all__ = ["GridWalker", "FACING_STEP"]
