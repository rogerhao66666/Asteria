"""Several creatures a side on the creature battle screen: where each stands, a choice for each
of the player's, aiming a move, the round's end, and the encounter's turning points.

A battle of one against one never comes through here: it keeps its own places and its own
words."""

from __future__ import annotations

from asteria.runtime.creature.battle_style import (
    BAR_TRACK,
    BOX_DARK,
    BOX_EDGE,
    BOX_FILL,
    BOX_TOP,
    EXP_BLUE,
    HP_GREEN,
    HP_LABEL,
    HP_RED,
    HP_YELLOW,
    W,
)

SMALL_BOX = (104, 21)  # an info box when a side has several creatures
NARROW_BOX = (76, 21)  # with three or more they lie side by side, clear of the creatures


def box_size(count):
    """The size of the info boxes of a side with ``count`` creatures."""
    return NARROW_BOX if count > 2 else SMALL_BOX


def place_key(side, index):
    """``heroes``, ``heroes2``, ``enemies3``...: how the screen names a place."""
    return side if index == 0 else f"{side}{index + 1}"


def side_of(key):
    return "heroes" if key.startswith("heroes") else "enemies"


def small_places(side, count):
    """The centres of ``count`` creatures of a side and the corners of their info boxes:
    ``[((x, y), (x, y)), ...]`` - the foes at the top right, the player's at the bottom left.
    Two boxes lie one under the other; more form a row, the foes' along the top and the
    player's over the message window."""
    out = []
    if count > 2:
        foes = side == "enemies"
        step = (W - 6 - NARROW_BOX[0]) / (count - 1)
        for i in range(count):
            k = i / (count - 1)
            centre = (round(134 + k * 84), round(46 + k * 6)) if foes else (
                round(24 + k * 84), round(58 + k * 4))  # fmt: skip
            row = 3 if foes else BOX_TOP - 2 - NARROW_BOX[1]
            out.append((centre, (round(3 + i * step), row)))
        return out
    step = SMALL_BOX[1] + 2
    for i in range(count):
        k = i / (count - 1) if count > 1 else 0.0
        if side == "enemies":
            centre = (round(150 + k * 58), round(32 + k * 8))
            out.append((centre, (3, 3 + i * step)))
        else:
            centre = (round(32 + k * 58), round(78 + k * 6))
            out.append((centre, (W - 3 - SMALL_BOX[0], BOX_TOP - 1 - (count - i) * step)))
    return out


def small_layout(counts=(2, 3)):
    """The layout points of sides with several creatures: ``foe1of2_at`` (the picture's
    centre), ``foe1of2_box`` (the info box's corner), ``mine2of3_at``..."""
    out = {}
    for count in counts:
        for side, word in (("enemies", "foe"), ("heroes", "mine")):
            for i, (centre, box) in enumerate(small_places(side, count), 1):
                out[f"{word}{i}of{count}_at"] = centre
                out[f"{word}{i}of{count}_box"] = box
    return out


class BattleDoublesMixin:
    """Two or more creatures a side."""

    # defaults until a battle sets them (a screen that is no battle has none)
    counts = {"heroes": 1, "enemies": 1}
    choices = {}
    chooser = None
    aiming = None
    forms = {}
    fallen = frozenset()
    ended_by_phase = ""

    def _begin_places(self):
        """How many places each side has in this battle."""
        game = self.game
        self.counts = {"heroes": 1, "enemies": 1}
        self.choices, self.chooser = {}, None  # member id -> its choice this round
        self.aiming = None  # {"choice", "targets", "cursor"} while a target is being picked
        self.forms = {}  # member id -> how it looked until the story tells it changed
        self.fallen = set()  # whose fall has been told
        self.ended_by_phase = ""
        if game.battle is None:
            return
        game.asks_switch = True  # the party screen opens when a move sends its user back
        self._count_places()
        if self.several():
            game.hold_stage()

    def _count_places(self):
        for side in ("heroes", "enemies"):
            places = len(self.game.stage_places(side))
            if places > self.counts[side]:
                self.counts = {**self.counts, side: places}
                for index in range(places):
                    key = place_key(side, index)
                    self.visible.setdefault(key, None)
                    self.boxes.setdefault(key, None)

    def several(self):
        """Whether a side has more than one place in this battle."""
        return max(self.counts.values()) > 1

    # -- places ----------------------------------------------------------------------------------
    def _keys(self, side):
        return [place_key(side, i) for i in range(self.counts[side])]

    def _place_key(self, member_id, side):
        """The screen's place of a member: where it is drawn, else where it stands now."""
        for key in self._keys(side):
            if self.visible.get(key) == member_id and member_id is not None:
                return key
        found = self.game.place_of(member_id) if self.game.battle is not None else None
        return place_key(side, found[1]) if found is not None else side

    def _point(self, key, kind):
        """A place's layout point (``at`` / ``box``) when its side has several places."""
        side = side_of(key)
        count = self.counts[side]
        index = self._keys(side).index(key) if key in self._keys(side) else 0
        name = f"{'mine' if side == 'heroes' else 'foe'}{index + 1}of{count}_{kind}"
        if name in self.layout:
            return self.layout[name]
        return small_places(side, count)[index][0 if kind == "at" else 1]

    def _spot(self, key):
        """The centre of the picture drawn at a place."""
        side = side_of(key)
        if self.counts[side] > 1:
            return self._point(key, "at")
        return self.layout["mine_at" if side == "heroes" else "foe_at"]

    def _out(self, side):
        """Who stands on the stage on a side, in the order of the places."""
        if self.game.battle is None:
            return []
        return [m for m in self.game.stage_places(side) if m is not None]

    # -- words -----------------------------------------------------------------------------------
    def _names(self, members, owner=False):
        """``A``, ``A and B``, ``A, B and C``."""
        names = [self.name(m, owner=owner) for m in members]
        if not names:
            return ""
        text = names[0]
        for i, name in enumerate(names[1:], 1):
            if i == len(names) - 1:
                text = self.tr("creature.and", "{first} and {second}", first=text, second=name)
            else:
                text = self.tr("creature.comma", "{first}, {second}", first=text, second=name)
        return text

    def guest_owner(self):
        """Who sends the guests out (the encounter's ``guest_name``), or ""."""
        found = self.game.project.rpg_database.encounters.get(self.game.encounter_id or "")
        name = self.game.encounter_word(getattr(found, "guest_name", ""), "guest_name")
        return self.game.expand_message(str(name), plain=True) if name else ""

    def _guest_line(self, member_id):
        owner = self.guest_owner()
        if owner:
            return self.tr(
                "creature.trainer_sent_out",
                "{trainer} sent out {name}!",
                trainer=owner,
                name=self.name(member_id),
            )
        return self.tr(
            "creature.guest_joined", "{name} fights\nat your side!", name=self.name(member_id)
        )

    # -- a choice for each -----------------------------------------------------------------------
    def choosers(self):
        """The player's own creatures on the stage, in the order they are asked."""
        return [m for m in self._out("heroes") if not self.game.is_guest(m)]

    def _next_chooser(self):
        return next((m for m in self.choosers() if m not in self.choices), None)

    def _actor(self):
        """The creature the menus are about now."""
        if self.several():
            return self.chooser or self._next_chooser()
        return self._stage("heroes")

    def _ask_next(self):
        """The next creature is asked, or, with everyone's choice made, the round is played."""
        self.act("command" if self._next_chooser() is not None else "round")

    def _back_to_previous(self):
        """Cancel in the commands: the creature asked before this one chooses again."""
        chosen = [m for m in self.choosers() if m in self.choices]
        if not chosen:
            return
        self.choices.pop(chosen[-1])
        self.phase = "story"
        self.act("command")

    def _choose_for(self, choice):
        """One creature's choice in a battle of several (``choose``)."""
        game = self.game
        actor = self._actor()
        self.phase = "story"
        kind = choice[0]
        if kind == "run":
            if self._try_to_run(actor):
                return
            self.choices = {m: ("done",) for m in self.choosers()}  # the whole side tried
        elif kind == "switch" and game.held_on_stage(actor):
            self.say(self.tr("creature.cant_switch", "{name} can't be\nswitched out!",
                             name=self.name(actor)))  # fmt: skip
        else:
            self.choices[actor] = tuple(choice)
        self._ask_next()

    def _taken_by_others(self, kind):
        """What the other creatures' choices of this ``kind`` already speak for."""
        return [c[1] for m, c in self.choices.items() if c[0] == kind and len(c) > 1]

    # -- aiming ----------------------------------------------------------------------------------
    def _aim_or_choose(self, choice):
        """A move or an item picked from its menu: straight on when there is nobody to choose
        between, else the player points at one."""
        game = self.game
        if not self.several():
            self.choose(choice)
            return
        kind, what = choice[0], choice[1]
        if kind == "move":
            targets = game.target_choices(self._actor(), what)
        elif kind == "item":
            targets = tuple(self._out("heroes"))
        else:
            targets = tuple(self._out("enemies"))
        if len(targets) < 2:
            self.choose(choice if kind == "move" or not targets else
                        (*choice, game.place_of(targets[0])))  # fmt: skip
            return
        cursor = targets.index(self._actor()) if kind == "item" else 0
        self.aiming = {"choice": tuple(choice), "targets": targets, "cursor": cursor,
                       "from": self.phase}  # fmt: skip
        self.phase = "target"
        self._say_aim()

    def _say_aim(self):
        aim = self.aiming
        member = aim["targets"][aim["cursor"]]
        self.message = self.tr(
            "creature.aim", "At whom?\n{name}", name=self.name(member, owner=True)
        )
        self.shown_chars = len(self.message)

    def _target_input(self):
        aim = self.aiming
        count = len(aim["targets"])
        if self._pressed("cancel"):
            self.phase, self.aiming = aim["from"], None
            return
        step = 0
        if self._pressed("move_right") or self._pressed("move_down"):
            step = 1
        elif self._pressed("move_left") or self._pressed("move_up"):
            step = -1
        if step:
            aim["cursor"] = (aim["cursor"] + step) % count
        self._say_aim()
        if self._pressed("confirm"):
            self.aiming = None
            target = aim["targets"][aim["cursor"]]
            self.choose((*aim["choice"], self.game.place_of(target)))

    # -- the round -------------------------------------------------------------------------------
    def _wanted_place(self, choice):
        """The ``(side, place)`` a choice was aimed at; ``auto_choices`` may name the foe's
        place by number (1 = the first)."""
        wanted = choice[2] if len(choice) > 2 else None
        if isinstance(wanted, (int, float)):
            return "enemies", max(0, int(wanted) - 1)
        return tuple(wanted) if wanted else None

    def _play_round(self):
        """Everyone has chosen: changes, items and balls first (in the order of the places),
        then the moves by their priority and speed."""
        game = self.game
        self.phase = "story"
        self.chooser = None
        for member_id in list(self.choices):
            choice = self.choices[member_id]
            kind = choice[0]
            if kind == "switch":
                if choice[1] in game.bench_ids("heroes"):
                    self._leave_and_switch(member_id, choice[1])
                    if game.battle is None:
                        break
            elif kind == "item":
                wanted = self._wanted_place(choice)
                places = game.stage_places(wanted[0]) if wanted else ()
                target = places[wanted[1]] if wanted and wanted[1] < len(places) else None
                self._use_item(member_id, choice[1], target or member_id)
            elif kind == "ball":
                self._throw_ball(member_id, choice[1], self._ball_target(choice))
                if game.battle is None:
                    return
                if not game.active_enemy_ids():
                    break
            else:
                continue
            self.choices[member_id] = ("done",)
        self._resolve_round()

    def _ball_target(self, choice):
        wanted = self._wanted_place(choice)
        places = self.game.stage_places("enemies")
        if wanted and wanted[1] < len(places) and places[wanted[1]] is not None:
            return places[wanted[1]]
        return None

    def ball_refused(self):
        """Whether the number of wild foes keeps a ball from being aimed: while several stand
        there, unless the encounter has the property ``capture_any``."""
        left = [*self._out("enemies"), *self.game.bench_ids("enemies")]
        return self.several() and len(left) > 1 and "capture_any" not in self.tags

    def _use_move(self, actor, choice):
        """A creature's turn in a battle of several: its move lands where it was aimed, or on
        the next one there when that place is empty now."""
        game = self.game
        if choice[0] == "out_of_uses":
            move = game.out_of_uses_move(actor)
            targets, _settled = game.aim(actor, move)
            game.use_out_of_uses_move(actor, targets)
            return
        targets, settled = game.aim(actor, choice[1], self._wanted_place(choice))
        if not targets:
            self.say(self.tr("creature.used", "{user} used {move}!",
                             user=self.name(actor, owner=True), move=self.move_name(choice[1])),
                     wait=False)  # fmt: skip
            self.say(self.tr("creature.but_it_failed", "But it failed!"))
            return
        game.use_ability(actor, choice[1], targets, settled=settled)

    def _after_several(self):
        """A round of several is over: the game's creatures fill the empty places, the player
        fills theirs, then everyone is asked again."""
        game = self.game
        if not game.side_standing("enemies"):
            self._victory()
            return
        self.choices, self.chooser = {}, None
        if game.switch_needed("heroes"):
            self.act("party", forced=True)
            return
        if not game.active_hero_ids():
            self._defeat()
            return
        self._ask_next()

    # -- the encounter's turning points ----------------------------------------------------------
    def _tell_phase(self, entry, data):
        """A turning point of the fight: its music, its lines, the foe's new form, the end."""
        foe = entry.member_id
        if foe and data.get("becomes"):
            record = self.game.foe_record(foe)
            species = self.game.project.rpg_database.pet_species.get(data.get("from", ""))
            own = record.nickname if record is not None else ""
            self.forms.setdefault(
                foe,
                {
                    "species": data.get("from", ""),
                    "name": own or self.game.name_of(species, data.get("from", "")),
                    "maximum": float(data.get("maximum") or 1.0),
                },
            )
        if data.get("music"):
            tracks = dict(self.settings.get("music") or {})
            self.act("music", track=tracks.get(data["music"], data["music"]))
        for line in data.get("lines", ()):
            text = str(line)
            if foe:
                text = text.replace("{name}", self._shown_name(foe, owner=True))
            self.say(self.game.expand_message(text, plain=True))
        if foe and data.get("becomes"):
            self.act("form", member=foe)
        ending = data.get("ending", "")
        if ending:
            self.ended_by_phase = ending
            if ending != "lost":
                for key in self._keys("enemies"):
                    member = self.visible.get(key)
                    if member is not None and member not in self.fallen:
                        self.act("withdraw", side=key, member=member)

    def _shown_name(self, member_id, *, owner=False):
        """A member's name as the screen shows it now (its old one until a change is told)."""
        old = self.forms.get(member_id)
        if old is None:
            return self.name(member_id, owner=owner)
        if not owner or side_of(self._place_key(member_id, "enemies")) == "heroes":
            return old["name"]
        if self.trainer:
            return self.tr("creature.foe_name", "Foe {name}", name=old["name"])
        return self.tr("creature.wild_name", "Wild {name}", name=old["name"])

    def _take_form(self, member_id):
        """The story reached the change: the new picture, name and top health from now on."""
        old = self.forms.pop(member_id, None)
        if old is None:
            return
        top = self._max_hp(member_id)
        share = self.shown_hp.get(member_id, 0.0) / (old["maximum"] or 1.0)
        self.shown_hp[member_id] = self.target_hp[member_id] = min(top, share * top)
        self.flash[member_id] = 0.6

    # -- drawing ---------------------------------------------------------------------------------
    def _draw_small_boxes(self, side):
        """The info boxes of a side with several creatures, each from the edge nearer to it."""
        asked = self._actor() if self.phase in ("command", "fight", "target") else None
        for key in self._keys(side):
            member = self.visible.get(key)
            start = self.boxes.get(key)
            if member is None or start is None or member in self.drop or self._in_ball(member):
                continue
            x, y = self._point(key, "box")
            width = box_size(self.counts[side])[0]
            sign = self._edge_sign(x + width / 2)
            far = max(130, x + width + 2 if sign < 0 else W - x + 2)  # right off the screen
            x += sign * round((1 - self._box_progress(start)) * far)
            if member == asked and int(self.time * 2.5 + 1) % 2:
                y += 1
            self._draw_small_box(side, member, x, y)

    def _draw_small_box(self, side, member, x, y):
        pg, s = self.pg, self.surface
        letter, shadow = self.colours["box"]
        mine = side == "heroes"
        guest = mine and self.game.is_guest(member)
        word = "mine" if mine else "foe"
        size = box_size(self.counts[side])
        narrow = size == NARROW_BOX
        points = self._small_points(word, narrow)
        picture = self._art(f"healthbox_{word}_{'narrow' if narrow else 'small'}")
        if picture is not None:
            s.blit(picture, (x, y))
        else:
            box = pg.Rect(x, y, *size)
            pg.draw.rect(s, BOX_DARK, box.inflate(2, 2), border_radius=3)
            pg.draw.rect(s, BOX_FILL, box, border_radius=3)
            pg.draw.rect(s, BOX_EDGE, box, 1, border_radius=3)
        level = self.tr("creature.level", "Lv{level}", level=self._level(member))
        at = points["level_at"]
        self._text(level, x + at[0], y + at[1], letter, shadow, size=14, anchor="topright")
        at = points["name_at"]
        room = points["level_at"][0] - self.text_width(level) - at[0] - 2
        record = self.game.unit_record(member)
        room -= 6 if record is not None and record.gender else 0
        self._name_and_gender(member, self._fit(self._shown_name(member), room), x + at[0],
                              y + at[1], colour=letter, shadow=shadow, size=14)  # fmt: skip
        at = points["hp_at"]
        wide = (24 if narrow else 48) if mine and not guest else (48 if narrow else 64)
        self._small_bar(x + at[0], y + at[1], member, wide)
        self._ailment_mark(member, side, at=(x + at[0], y + at[1]), box=(x, y))
        if mine and not guest:
            at = points["hp_text_at"]
            current = max(0, round(self.shown_hp.get(member, 0)))
            self._text(f"{current}/{round(self._max_hp(member))}", x + at[0], y + at[1],
                       letter, None, size=12, anchor="topright")  # fmt: skip
            share = self._exp_share(member)
            width = size[0] - 8
            pg.draw.line(s, BAR_TRACK, (x + 4, y + 19), (x + 3 + width, y + 19))
            if share > 0:
                pg.draw.line(s, EXP_BLUE, (x + 4, y + 19), (x + 3 + round(width * share), y + 19))
        elif not mine and self._caught_before(member):
            pg.draw.circle(s, (232, 64, 56), (x + 7, y + 15), 2)

    SMALL_POINTS = {  # inside a small info box, from its corner; level and numbers: right edges
        "foe": {"name_at": (5, 2), "level_at": (100, 2), "hp_at": (34, 14)},
        "mine": {
            "name_at": (5, 1),
            "level_at": (100, 1),
            "hp_at": (20, 12),
            "hp_text_at": (101, 10),
        },
    }

    NARROW_POINTS = {  # the same inside the narrow boxes of three a side
        "foe": {"name_at": (4, 2), "level_at": (73, 2), "hp_at": (24, 14)},
        "mine": {
            "name_at": (4, 1),
            "level_at": (73, 1),
            "hp_at": (17, 12),
            "hp_text_at": (74, 10),
        },
    }

    def _small_points(self, word, narrow=False):
        kind, places = ("narrow_box", self.NARROW_POINTS) if narrow else (
            "small_box", self.SMALL_POINTS)  # fmt: skip
        own = dict((self.settings.get(kind) or {}).get(word) or {})
        return {**places[word], **{k: tuple(v) for k, v in own.items()}}

    def _fit(self, text, room):
        """``text`` cut to ``room`` pixels."""
        while len(text) > 1 and self.text_width(text) > room:
            text = text[:-1]
        return text

    def _small_bar(self, x, y, member_id, width):
        if self._art("hp_label") is not None:
            self._bar(x, y, member_id, width)
            return
        pg, s = self.pg, self.surface
        top = max(1.0, self._max_hp(member_id))
        share = max(0.0, min(1.0, self.shown_hp.get(member_id, 0.0) / top))
        colour = HP_GREEN if share > 0.5 else HP_YELLOW if share > 0.2 else HP_RED
        pg.draw.rect(s, HP_LABEL, (x - 14, y, 12, 4))
        self._text("HP", x - 13, y - 2, colour=(255, 255, 255), shadow=None, size=9)
        pg.draw.rect(s, BAR_TRACK, (x, y, width, 4))
        if share > 0:
            pg.draw.rect(s, colour, (x, y, max(1, round(width * share)), 3))

    def _draw_aim(self):
        """The arrow over whoever the move would land on."""
        aim = self.aiming
        if aim is None or int(self.time * 4) % 4 == 3:
            return
        member = aim["targets"][aim["cursor"]]
        side = self.game.battle.member(member).side
        x, y = self._spot(self._place_key(member, side))
        y = max(2, y - 34 + (int(self.time * 4) % 2))
        points = ((x - 6, y), (x + 6, y), (x, y + 8))
        self.pg.draw.polygon(self.surface, (248, 96, 56), points)
        self.pg.draw.polygon(self.surface, (64, 32, 32), points, 1)

    def _aim_spots(self):
        """Where the mouse can point at while aiming: each candidate's picture."""
        out = []
        aim = self.aiming or {"targets": ()}
        for index, member in enumerate(aim["targets"]):
            side = self.game.battle.member(member).side
            x, y = self._spot(self._place_key(member, side))
            out.append(((x - 22, max(0, y - 28), 44, 56),
                        lambda i=index: aim.update(cursor=i), "return"))  # fmt: skip
        return out


__all__ = ["BattleDoublesMixin", "place_key", "side_of", "small_layout", "small_places"]
