"""Casting a line at the tile ahead (manifest ``field.fishing``), in a game with a map of tiles.

Each row is a place to fish and what it gives. The conditions of ``runtime/field/tile_rows.py``
say where and when (``tag`` is the Property of the tile faced). ``item`` is the rod that must be
in the bag: rows are tried in order, so the best rod goes first. ``key`` is the control that
casts (``interact`` when left out; ``none``: only the ``FISH`` command does). Then:

* ``wait``: ``[shortest, longest]`` seconds until a bite; ``bite_chance``: 0 to 1, how often
  there is one at all;
* ``react``: the seconds one has to press the key; ``bites``: how many in a row it takes;
* ``early``: a key pressed before the bite is ignored (``ignore``) or loses it (``miss``);
* ``catches``: what is on the line, one picked by ``weight`` among the rows whose own
  conditions fit: ``encounter`` (a battle), ``item`` and ``quantity``, or ``program`` (an
  event); with none of them nothing bites;
* ``clip``: the player's animation ``<clip>_<facing>`` meanwhile; ``line``: false leaves out the
  drawn line and float; ``bite_emote``: the mark of ``field.emotes`` over the player at a bite
  (``exclamation`` when left out; a drawn one when there is no such picture); ``cast_sound``,
  ``bite_sound``, ``catch_sound``, ``miss_sound``.

The cancel key takes the line in. Events read how it went from the condition source ``rpg``:
``fishing`` (``open`` while the line is out) and ``fishing_result`` (``caught``, ``missed``,
``nothing``, ``stopped``, or ``no_place`` when a ``FISH`` command found nowhere to cast).
"""

from __future__ import annotations

from math import sin

from asteria.core import Transform
from asteria.runtime.field.grid_walk import FACING_STEP
from asteria.runtime.field.tile_rows import row_fits

CAST, WAIT, BITE, HOOKED = "cast", "wait", "bite", "hooked"
CAST_SECONDS = 0.4  # the line flies out
HOOK_SECONDS = 0.6  # from the key to what was on the line
EARLY = ("ignore", "miss")
RESULTS = ("encounter", "item", "program")


def wait_seconds(row, rng):
    """How long until the bite: somewhere in ``wait`` (one number: always that)."""
    wait = row.get("wait")
    if wait is None or wait == "" or wait == []:
        wait = (1.0, 4.0)
    if not isinstance(wait, (list, tuple)):
        wait = (wait,)
    low, high = float(wait[0]), float(wait[-1])
    return max(0.0, rng.uniform(min(low, high), max(low, high)))


def pick_catch(row, keys, scene_name, context, rng):
    """One of the row's ``catches`` by weight among those that fit, or None: nothing bites."""
    fitting = [
        (max(0.0, float(catch.get("weight", 1) or 0)), catch)
        for catch in row.get("catches") or ()
        if isinstance(catch, dict) and row_fits(catch, keys, scene_name, context)
    ]
    weights = [weight for weight, _ in fitting]
    if sum(weights) <= 0:
        return None
    catch = rng.choices([catch for _, catch in fitting], weights)[0]
    return catch if any(catch.get(key) for key in RESULTS) else None


class Line:
    """One cast: ``row`` at the tile centred on ``spot``; ``update`` moves it on."""

    def __init__(self, row, spot, catch, rng):
        self.row, self.spot, self.catch, self.rng = row, spot, catch, rng
        self.phase, self.time = CAST, 0.0
        self.length = CAST_SECONDS
        self.bites = max(1, int(row.get("bites", 1) or 1))
        self.result = ""  # caught, missed or nothing, once it is over

    def _enter(self, phase, seconds):
        self.phase, self.time, self.length = phase, 0.0, seconds

    def update(self, dt, pressed):
        """Advance by ``dt``; ``pressed``: the key went down this frame. Returns what just
        happened (``bite``, ``hooked``, ``missed``, ``nothing``, ``caught``) or ""."""
        self.time += dt
        if pressed and self.phase == BITE:
            self.bites -= 1
            if self.bites > 0:  # it still fights
                self._enter(WAIT, wait_seconds(self.row, self.rng) / 2)
                return "tug"
            self._enter(HOOKED, HOOK_SECONDS)
            return "hooked"
        if pressed and self.phase in (CAST, WAIT) and self.row.get("early") == "miss":
            self.result = "missed"
            return "missed"
        if self.time < self.length:
            return ""
        if self.phase == CAST:
            self._enter(WAIT, wait_seconds(self.row, self.rng))
        elif self.phase == WAIT:
            if self.catch is None:
                self.result = "nothing"
                return "nothing"
            self._enter(BITE, max(0.05, float(self.row.get("react", 0.8) or 0.8)))
            return "bite"
        else:
            self.result = "missed" if self.phase == BITE else "caught"
            return self.result
        return ""


class FishingMixin:
    """The play-test host's side: casting, the keys, the words and the picture of it."""

    _line = None
    _line_clip = ""

    def _cast_line(self, key="interact", item=None):
        """Cast at the tile ahead with the first row that fits; ``item``: the rod a ``FISH``
        command names ("" for any), whatever the key. True when the line is out."""
        rows = self.manifest.get("field", {}).get("fishing") or ()
        game = self.game
        keys_at = self._tile_keys() if rows else None
        if keys_at is None or game.mode != "field" or self._line is not None:
            return False
        if item is None and game.event_busy:
            return False
        size = float(self.manifest["field"].get("grid_size", 16.0))
        here = game.player.get(Transform)
        ox, oy = FACING_STEP.get(game.facing, (0, 0))
        spot = (here.x + ox * size, here.y + oy * size)
        keys, scene, context = keys_at(*spot), game.scene.name, game.save.event_context
        for row in rows:
            if not isinstance(row, dict) or not row_fits(row, keys, scene, context):
                continue
            if not row.get("tag") and not row.get("region"):
                continue  # names no water: a row just added in the editor
            if item is None and str(row.get("key") or "interact") != key:
                continue
            rod = str(row.get("item") or "")
            if item and rod != item or rod and not game.save.rpg_state.inventory.count(rod):
                continue
            rng = game._step_rng
            catch = None
            if rng.random() < float(row.get("bite_chance", 1.0)):
                catch = pick_catch(row, keys, scene, context, rng)
            if catch is not None and catch.get("encounter") and not game.can_start_wild():
                catch = None  # nobody could fight it
            self._line = Line(row, spot, catch, rng)
            game.fishing_state = "open"
            game.fishing_result = ""
            self._click_path = None
            self._show_line_clip(str(row.get("clip") or ""))
            self._sound(row.get("cast_sound"))
            return True
        return False

    def _show_line_clip(self, clip):
        clips, player = self.game.route_clips, self.game.player.id
        if clip:
            clips[player] = clip
        elif self._line_clip and clips.get(player) == self._line_clip:
            del clips[player]
        self._line_clip = clip

    def _fishing_input(self, dt):
        """Run the line that is out, or answer a ``FISH`` command; True while it has the keys."""
        game = self.game
        asked, game.fishing_request = game.fishing_request, None
        if asked is not None and not self._cast_line(item=asked):
            game.notify(game.tr("fishing.no_place", "There is nowhere to fish here"))
            self._end_line("no_place")
        line = self._line
        if line is None:
            return False
        if game.mode != "field" or game.pending_dialogue is not None or game.sighting is not None:
            self._end_line("stopped")  # something else wants the player
            return False
        game.set_field_input(None)
        if self.input.just_pressed("cancel"):
            self._end_line("stopped")
            return True
        key = str(line.row.get("key") or "interact")
        pressed = self.input.just_pressed("interact") or self.input.just_pressed("confirm")
        if key not in ("interact", "none"):
            pressed = pressed or self.input.just_pressed(key)
        happened = line.update(dt, pressed)
        if happened == "bite":
            self._sound(line.row.get("bite_sound"))
            mark = str(line.row.get("bite_emote") or "exclamation")
            if mark in (self.manifest["field"].get("emotes") or {}):
                game.emotes[game.player.id] = (mark, line.length)
        elif happened in ("tug", "hooked"):
            game.emotes.pop(game.player.id, None)
            if happened == "hooked":
                self._sound(line.row.get("catch_sound"))
                game.notify(game.tr("fishing.hooked", "Got one!"))
            else:
                game.notify(game.tr("fishing.tug", "It pulls! Hold on..."))
        elif happened == "missed":
            self._sound(line.row.get("miss_sound"))
            game.notify(game.tr("fishing.missed", "It got away"))
        elif happened == "nothing":
            game.notify(game.tr("fishing.nothing", "Nothing bites"))
        if line.result:
            self._end_line(line.result)
            if line.result == "caught":
                self._land(line.catch)
        return True

    def _end_line(self, result):
        line, self._line = self._line, None
        self._show_line_clip("")
        if line is not None and line.phase == BITE:
            self.game.emotes.pop(self.game.player.id, None)
        self.game.fishing_state = ""
        self.game.fishing_result = result

    def _land(self, catch):
        """What was on the line: a battle, an item or an event."""
        game = self.game
        if catch.get("encounter"):
            game.start_encounter(str(catch["encounter"]))
            game.hooked_battle = True
        elif catch.get("item"):
            from asteria.events import WorldCommand

            args = {"item_id": str(catch["item"]), "quantity": int(catch.get("quantity", 1) or 1)}
            game.world_commands.dispatch(WorldCommand("GIVE_ITEM", args))
        elif game.event_busy:  # the event that cast goes on first
            game.pending_followups.append(str(catch["program"]))
        else:
            game.events.start(str(catch["program"]))
            game.update_events(0.0)

    # -- the picture ------------------------------------------------------------------------------
    def _draw_fishing(self):
        """The line from the player's hands to a float on the water (``line``: false: none) and,
        with no emote picture for it, a mark over the player while something bites."""
        line = self._line
        view = self.tile_view
        if line is None or view is None:
            return
        draw, zoom = self.pg.draw, view.camera.zoom
        thin = max(1, round(zoom / 3))
        player = self.game.player.get(Transform)
        if line.row.get("line", True) is not False:
            ox, oy = FACING_STEP.get(self.game.facing, (0, 0))
            hand = view.world_to_screen(player.x + ox * 7, player.y - 8 + oy * 3)
            out = min(1.0, line.time / CAST_SECONDS) if line.phase == CAST else 1.0
            fx = player.x + (line.spot[0] - player.x) * out
            fy = player.y + (line.spot[1] - player.y) * out - 14.0 * 4 * out * (1 - out)
            if line.phase == BITE:
                fy += 2.0 + sin(line.time * 40.0)  # pulled under
            elif line.phase == WAIT:
                fy += 0.8 * sin(line.time * 3.0)
            at = view.world_to_screen(fx, fy)
            if line.phase != CAST:  # rings on the water, quick ones while it bites
                pace = 3.0 if line.phase == BITE else 0.8
                ring = line.time * pace % 1.0
                width = round((4 + 10 * ring) * zoom)
                box = self.pg.Rect(0, 0, width, max(2, width // 2))
                box.center = view.world_to_screen(*line.spot)
                shade = round(255 - 110 * ring)
                draw.ellipse(self.screen, (shade - 30, shade, shade), box, thin)
            slack = 0 if line.phase == BITE else 4 * zoom
            sag = (hand[0] + at[0]) / 2, (hand[1] + at[1]) / 2 + slack
            draw.lines(self.screen, (236, 236, 228), False, [hand, sag, at], thin)
            r = max(2, round(2.2 * zoom))
            middle = (round(at[0]), round(at[1]))
            draw.circle(self.screen, (40, 32, 36), middle, r + 1)
            draw.circle(self.screen, (244, 240, 232), middle, r)
            top = {"draw_top_left": True, "draw_top_right": True}
            draw.circle(self.screen, (214, 66, 54), middle, r, **top)
        if line.phase == BITE and self.game.player.id not in self.game.emotes:
            x, y = view.world_to_screen(player.x, player.y - 30)
            w, h = round(3 * zoom), round(7 * zoom)
            for grow, colour in ((max(1, round(zoom / 2)), (40, 32, 36)), (0, (250, 214, 74))):
                bar = self.pg.Rect(0, 0, w + 2 * grow, h + 2 * grow)
                bar.midbottom = (round(x), round(y + grow))
                draw.rect(self.screen, colour, bar, border_radius=grow + 1)
                dot = self.pg.Rect(0, 0, w + 2 * grow, w + 2 * grow)
                dot.midtop = (round(x), round(y + 1.5 * zoom - grow))
                draw.rect(self.screen, colour, dot, border_radius=grow + 1)


__all__ = ["EARLY", "FishingMixin", "Line", "pick_catch", "wait_seconds"]
