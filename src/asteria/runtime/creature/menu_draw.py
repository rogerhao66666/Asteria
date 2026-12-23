"""Drawing the start menu and each of its screens."""

from __future__ import annotations

from asteria.runtime.creature.battle_style import STAR_COLOURS, STAR_MARK, H, W
from asteria.runtime.creature.menu_style import (
    CARD_PLACES,
    DEX_COLOURS,
    OVERLAY_PHASES,
    PLAY_SECONDS,
    SUMMARY_COLOURS,
    SUMMARY_PLACES,
)
from asteria.runtime.creature.page_places import coloured
from asteria.runtime.pointer import hand_over


class CreatureMenuDrawMixin:
    """Drawing the start menu and each of its screens."""

    # defaults until something sets them (code may read them first)
    teach_ask = ""

    # -- drawing -------------------------------------------------------------------------------
    def draw(self):
        s = self.surface
        overlay = self.phase in OVERLAY_PHASES
        s.fill((0, 0, 0, 0) if overlay else (0, 0, 0, 255))
        self._spots = []  # what the mouse can point at, marked as the phase draws (D85)
        draw = getattr(self, f"_draw_{self.phase}", None)
        if draw is not None:
            draw()
        screen = self.rt.screen
        sw, sh = screen.get_size()
        scale = max(1, min(sw // W, sh // H))
        if not overlay:
            screen.fill((0, 0, 0, 255))
        big = self.pg.transform.scale(s, (W * scale, H * scale))
        left, top = (sw - W * scale) // 2, (sh - H * scale) // 2
        screen.blit(big, (left, top))
        hand_over(self.rt, self._menu_spots() + self._spots, scale, left, top)

    def _spot(self, rect, attr=None, value=0, key="return"):
        """Mark a place the mouse can point at: pointing sets ``attr`` to ``value`` (None:
        nothing), a left click presses ``key``."""
        pick = None if attr is None else (lambda: setattr(self, attr, value))
        self._spots.append((tuple(rect), pick, key))

    def _menu_spots(self):
        """The phase's hotspots that are not marked while drawing: the party slots (the battle
        screen's), else the whole screen for a page a click reads on from."""
        phase = self.phase
        if phase in ("party", "bag_target"):
            count = len(self._party())
            spots = [(self.PARTY_SLOTS[i], self._to("list_cursor", i), "return")
                     for i in range(min(count, len(self.PARTY_SLOTS)))]  # fmt: skip
            return spots + [((*self.PARTY_CANCEL, 56, 24), self._to("list_cursor", count),
                             "return")]  # fmt: skip
        saved = phase == "save" and (self.save_step or ["ask"])[0] == "saved"
        if phase in ("summary", "card", "dex_entry") or saved:
            return [((0, 0, W, H), None, "return")]
        return []

    def _to(self, attr, value):
        return lambda: setattr(self, attr, value)

    def _menu_colours(self):
        colours = self.dialogue.get("colours") or ((98, 98, 98), (213, 213, 205))
        return tuple(colours[0]), tuple(colours[1])

    def _frame(self, inside):
        """A window in the game's border pieces around ``inside`` (x, y, w, h)."""
        pg, s = self.pg, self.surface
        x, y, w, h = inside
        path = self.menu.get("frame") or self.dialogue.get("choice_frame")
        key = ("frame", path)
        if key not in self._images:
            image = None
            if path and self._path(path).is_file():
                image = pg.image.load(str(self._path(path))).convert_alpha()
            self._images[key] = image
        frame = self._images[key]
        fill = tuple(self.menu.get("fill") or self.dialogue.get("choice_fill") or (255,) * 3)
        if frame is None:
            self._window(pg.Rect(x - 4, y - 4, w + 8, h + 8), fill, (72, 72, 96))
            return
        piece = frame.get_width() // 3
        pg.draw.rect(s, fill, (x, y, w, h))
        for col, fx in ((0, x - piece), (2, x + w)):
            for row, fy in ((0, y - piece), (2, y + h)):
                s.blit(frame, (fx, fy), (col * piece, row * piece, piece, piece))
        for fx in range(x, x + w, piece):
            s.blit(frame, (fx, y - piece), (piece, 0, piece, piece))
            s.blit(frame, (fx, y + h), (piece, 2 * piece, piece, piece))
        for fy in range(y, y + h, piece):
            s.blit(frame, (x - piece, fy), (0, piece, piece, piece))
            s.blit(frame, (x + w, fy), (2 * piece, piece, piece, piece))

    def _list_window(self, rows, cursor, right, bottom, width=None):
        """A framed list of ``rows`` (labels) with the pointer at ``cursor``; its outside
        right and bottom edges at ``right`` / ``bottom``."""
        letter, shadow = self._menu_colours()
        width = width or max(self.text_width(r) for r in rows) + 16
        width = (width + 7) // 8 * 8
        height = 16 * len(rows)
        x, y = right - 8 - width, bottom - 8 - height
        self._frame((x, y, width, height))
        for row, label in enumerate(rows):
            self._spot((x, y + row * 16, width, 16), "action_cursor", row)
            self._text(label, x + 8, y + row * 16 + 1, letter, shadow)
            if row == cursor:
                self._cursor(x, y + row * 16 + 3)

    def _message_window(self, text):
        """The field's message window at the bottom with ``text`` (two lines)."""
        path = self.dialogue.get("window")
        key = ("message_window", path)
        if key not in self._images:
            image = None
            if path and self._path(path).is_file():
                image = self.pg.image.load(str(self._path(path))).convert_alpha()
            self._images[key] = image
        window = self._images[key]
        letter, shadow = self._menu_colours()
        if window is not None:
            top = H - window.get_height()
            self.surface.blit(window, ((W - window.get_width()) // 2, top))
            x0, y0, *_rest = self.dialogue.get("text_area", (16, 8, 216, 32))
            step = int(self.dialogue.get("line_height", 16))
        else:
            top, x0, y0, step = H - 48, 12, 8, 16
            self._frame((8, top + 8, W - 16, 32))
        for row, line in enumerate(self.wrap(text, 208)[:2]):
            self._text(line, x0, top + y0 + row * step, letter, shadow)

    def _draw_start(self):
        rows = self.entries()
        letter, shadow = self._menu_colours()
        x, y = self.menu.get("start_at", (176, 8))
        width = int(self.menu.get("start_width", 56))
        self._frame((x, y, width, 16 * len(rows) + 16))
        for row, (_id, label, _screen) in enumerate(rows):
            self._spot((x, y + row * 16 + 7, width, 16), "cursor", row)
            self._text(label, x + 8, y + row * 16 + 9 - 1, letter, shadow)
            if row == self.cursor:
                self._cursor(x, y + row * 16 + 9 + 2)

    def _draw_party(self):
        super()._draw_party()

    def _draw_party_action(self):
        super()._draw_party()
        rows = [label for _id, label in self.actions()]
        self._list_window(rows, self.action_cursor, W - 2, H - 2)

    def _draw_summary(self):
        pg, s = self.pg, self.surface
        pets = self._party()
        if not pets:
            return
        pet = pets[min(self.summary_pet or 0, len(pets) - 1)]
        species = self.game.pet_species(pet)
        pages = self._summary_pages()
        settings = self.menu.get("summary") or {}
        places = {**SUMMARY_PLACES, **{k: (tuple(v) if v is not None else None) for k, v in
                                        (settings.get("places") or {}).items()}}  # fmt: skip
        background = None
        if pages:
            path = pages[min(self.page, len(pages) - 1)]
            key = ("summary", path)
            if key not in self._images:
                image = None
                if self._path(path).is_file():
                    image = pg.image.load(str(self._path(path))).convert_alpha()
                self._images[key] = image
            background = self._images[key]
        if background is not None:
            s.blit(background, (0, 0))
        else:
            s.fill((136, 184, 232))
        colours = coloured(SUMMARY_COLOURS, settings)
        (white, grey), (ink, ink_shadow) = colours["head"], colours["words"]
        titles = (
            self.tr("creature.summary.info", "INFO"),
            self.tr("creature.summary.skills", "SKILLS"),
            self.tr("creature.summary.moves", "MOVES"),
        )
        self._text(titles[min(self.page, 2)], *places["title"], white, grey)
        number = self._dex_number(pet.species_id) if not pet.is_egg else 0
        name_x, name_y = places["name"][:2]
        if number:
            written = self._text(f"No{number:03d}", *places["number"], white, grey)
            if places["number"][1] == name_y and places["number"][0] < name_x < written.right + 3:
                name_x = written.right + 3  # a wide face: the name after the number, not on it
        if self.page in settings.get("name_on_pages", (0, 1, 2)):  # a page may cover them
            named = self._text(self.game.pet_display(pet), name_x, name_y, white, grey)
            if not pet.is_egg:
                level = self.tr("creature.level", "Lv{level}", level=pet.level)
                self._text(level, *places["level"], white, grey)
                self._gender_mark(pet.gender, named.right + 2, named.y + 2)
                if pet.variant:
                    star, dark = STAR_COLOURS
                    x, y = places["variant"]
                    for dy, row in enumerate(STAR_MARK):
                        for dx, dot in enumerate(row):
                            if dot == "#":
                                s.fill(dark, (x + dx + 1, y + dy + 1, 1, 1))
                    for dy, row in enumerate(STAR_MARK):
                        for dx, dot in enumerate(row):
                            if dot == "#":
                                s.fill(star, (x + dx, y + dy, 1, 1))
        if pet.is_egg:
            self._draw_egg_page(pet, places, ink, ink_shadow)
            return
        picture = self._front_picture(pet.species_id, pet.variant)
        if picture is not None:
            s.blit(picture, picture.get_rect(center=places["picture"]))
        member_id = None
        current, top = self._pet_health(pet, member_id)
        if self.page == 0:
            owner = settings.get("owner")
            owner = (
                self.player_name()
                if owner is None
                else self.game.expand_message(str(owner), plain=True)
            )
            self._text(owner, *places["info.ot"], ink, ink_shadow)
            number = self.game.expand_message(str(settings.get("id", "")), plain=True)
            self._text(number, *places["info.id"], ink, ink_shadow)
            self._text(self._types(species), *places["info.type"], ink, ink_shadow)
            if places.get("info.item") is not None:
                item = pet.held_item_id
                name = (
                    self.game.name_of(self.game.project.rpg_database.items[item], item)
                    if item
                    else ""
                )
                self._text(name or self.tr("creature.summary.none", "NONE"),
                           *places["info.item"], ink, ink_shadow)  # fmt: skip
            trait = self.game.project.rpg_database.passives.get(pet.trait_id)
            if trait is not None and places.get("info.trait") is not None:
                self._text(self.game.name_of(trait, pet.trait_id), *places["info.trait"], ink,
                           ink_shadow)  # fmt: skip
            x, y = places["info.memo"][:2]
            width = int(settings.get("memo_width", W - 8 - x))
            about = self.game.description_of(species) if species is not None else ""
            rows = int(settings.get("memo_rows", 3))
            for row, line in enumerate(self.wrap(about, width)[:rows]):
                self._text(line, x, y + row * 14, ink, ink_shadow)
        elif self.page == 1:
            stats = self.game.pet_stats_at(pet)
            names = settings.get("stats") or [
                ["hp", "HP"], ["attack", "ATTACK"], ["defense", "DEFENSE"],
                ["sp_attack", "SP. ATK"], ["sp_defense", "SP. DEF"], ["speed", "SPEED"],
            ]  # fmt: skip
            lx, ly = places["skills.labels"]
            vx, vy = places["skills.values"]
            for row, entry in enumerate(names):
                stat, label = entry[0], entry[1]
                # [stat, label, label x, label y, value right, value y]: its own places
                at = entry[2:6] if len(entry) >= 6 else (lx, ly + row * 16, vx, vy + row * 16)
                if label:
                    self._text(label, at[0], at[1], white, grey)
                value = f"{current:.0f}/{top:.0f}" if stat == "hp" else f"{stats.get(stat, 0):.0f}"
                self._text(value, at[2], at[3], ink, ink_shadow, anchor="topright")
            ex, ey = places["skills.exp"]
            right = places.get("skills.exp_right", (vx, 0))[0]
            to_next = species.exp_to_next(pet.level) - pet.experience if species else 0
            if settings.get("exp_labels", True):
                self._text(self.tr("creature.summary.exp", "EXP. POINTS"), ex, ey, ink, ink_shadow)
                self._text(self.tr("creature.summary.next", "NEXT LV."), ex, ey + 16, ink,
                           ink_shadow)  # fmt: skip
            self._text(f"{pet.experience:.0f}", right, ey, ink, ink_shadow, anchor="topright")
            self._text(f"{max(0, to_next):.0f}", right, ey + 16, ink, ink_shadow,
                       anchor="topright")  # fmt: skip
            item = pet.held_item_id
            name = (
                self.game.name_of(self.game.project.rpg_database.items[item], item) if item else ""
            )
            if "skills.item" in places:
                self._text(name or self.tr("creature.summary.none", "NONE"),
                           *places["skills.item"], ink, ink_shadow)  # fmt: skip
        else:
            mx, my = places["moves.list"]
            step = int(settings.get("move_step", 16))
            pp_right = places.get("moves.pp", (W - 8, my))[0]
            for row, ability_id in enumerate(self.game.pet_moves(pet)[:4]):
                y = my + row * step
                self._text(self.move_name(ability_id), mx, y, ink, ink_shadow)
                left = self.game.pet_uses_left(pet, ability_id)
                definition = self.game.project.gameplay_library.abilities.get(ability_id)
                top_uses = int(getattr(definition, "max_uses", 0) or 0)
                if left is not None:
                    label = self.tr("creature.summary.pp", "PP")
                    self._text(f"{label}{left:>3}/{top_uses:>2}", pp_right, y, ink, ink_shadow,
                               anchor="topright")  # fmt: skip

    def _draw_egg_page(self, pet, places, ink, ink_shadow):
        """What is known of an egg: how close it is to hatching."""
        picture = self._egg(64)
        self.surface.blit(picture, picture.get_rect(center=places["picture"]))
        rules = self.game.pet_rules
        species = self.game.pet_species(pet)
        whole = (species.hatch_steps if species else 0) or (rules.egg_hatch_steps if rules else 0)
        left = pet.egg_steps / max(1, whole)
        line = (
            self.tr("pets.egg_soon", "It moves now and then. It should hatch soon.")
            if left <= 0.25
            else self.tr("pets.egg_later", "It will take a long time yet to hatch.")
        )
        x, y = places["info.memo"][:2]
        width = int((self.menu.get("summary") or {}).get("memo_width", W - 8 - x))
        for row, words in enumerate(self.wrap(line, width)[:3]):
            self._text(words, x, y + row * 14, ink, ink_shadow)

    def _fitted(self, words, room):
        """``words``, or as much of them as ``room`` pixels hold, ended by two dots."""
        if self.text_width(words) <= room:
            return words
        while words and self.text_width(words + "..") > room:
            words = words[:-1]
        return words.rstrip() + ".."

    def _types(self, species):
        """The types of a species as the summary writes them: its properties that start with
        ``type_prefix`` (``type.``)."""
        prefix = str((self.menu.get("summary") or {}).get("type_prefix", "type."))
        tags = [t for t in (species.tags if species else ()) if t.startswith(prefix)]
        return "/".join(self.kind_name(t) for t in tags)

    def _dex_number(self, species_id):
        for entry in self.dex_entries():
            if entry.get("species") == species_id:
                return int(entry.get("number", 0))
        return 0

    def _draw_bag(self):
        pg, s = self.pg, self.surface
        background = self._bag_art("background")
        if background is not None:
            s.blit(background, (0, 0))
        else:
            s.fill((232, 208, 152))
        pockets = self.pockets()
        pocket = pockets[self.pocket % len(pockets)]
        picture = self._bag_picture(pocket.get("picture", ""))
        if picture is not None:
            s.blit(picture, picture.get_rect(center=self.BAG_CENTRE))
        self._text(pocket.get("name", ""), *self.BAG_POCKET_NAME, *self.bag_colours["pocket"],
                   anchor="midtop")  # fmt: skip
        arrow = self._bag_art("arrow")
        if arrow is not None and int(self.time * 3) % 2:
            s.blit(arrow, self.BAG_ARROWS[0])
            s.blit(pg.transform.flip(arrow, True, False), self.BAG_ARROWS[1])
        (lx, ly), (rx, ry) = self.BAG_ARROWS  # a click beside the pocket: the next pocket
        if self.phase == "bag":
            self._spot((lx - 4, ly - 4, 16, 20), key="left")
            self._spot((rx - 4, ry - 4, 16, 20), key="right")
        db = self.game.project.rpg_database
        items = self.pocket_items()
        left, top, width = self.BAG_LIST
        ink, ink_shadow = self.bag_colours["list"]
        rows = [(i, self.game.name_of(db.items[i], i), f"x{n}") for i, n in items]
        rows.append(("", self.tr("creature.close_bag", "CLOSE BAG"), ""))
        for row, (_item, name, count) in enumerate(rows[self.bag_scroll :][: self.BAG_ROWS]):
            index = self.bag_scroll + row
            y = top + 1 + row * 16
            if self.phase == "bag":
                self._spot((left, y - 2, width, 16), "list_cursor", index)
            self._text(name, left + 8, y, ink, ink_shadow)
            if count:
                self._text(count, left + width - 4, y, ink, ink_shadow, anchor="topright")
            if index == self.list_cursor:
                self.font_cursor(left, y)
        if self.list_cursor < len(items):
            item_id = items[self.list_cursor][0]
            item = db.items[item_id]
            icon = self._image("item_icon", item_id, None)
            if icon is not None:
                s.blit(icon, self.BAG_ICON)
            words = self.game.description_of(item) or self.game.name_of(item, item_id)
            x, top, width, lines = self.BAG_DESCRIPTION
            for row, line in enumerate(self.wrap(words, width)[:lines]):
                y = top + row * 14
                self._text(line, x, y, *self.bag_colours["description"])
        else:
            words = self.tr("creature.menu.close_bag_words", "CLOSE BAG")
            self._text(words, *self.BAG_DESCRIPTION[:2], *self.bag_colours["description"])

    def _draw_bag_target(self):
        super()._draw_party()
        if self.note:
            self._message_window(self.note)

    def _draw_bag_teach(self):
        self._draw_bag()
        if self.note:
            self._message_window(self.note)
            return
        self._message_window(self.teach_ask)
        rows = [self.tr("creature.yes", "YES"), self.tr("creature.no", "NO")]
        self._list_window(rows, self.action_cursor, W - 2, H - 48)

    def _draw_bag_action(self):
        self._draw_bag()
        if self.note:
            self._message_window(self.note)
            return
        rows = [label for _id, label in self.bag_actions()]
        self._list_window(rows, self.action_cursor, W - 2, H - 2)

    def _draw_card(self):
        pg, s = self.pg, self.surface
        settings = self.menu.get("card") or {}
        places = {**CARD_PLACES, **{k: tuple(v) for k, v in
                                     (settings.get("places") or {}).items()}}  # fmt: skip
        background = self._menu_picture(settings.get("background"))
        if background is not None:
            s.blit(background, (0, 0))
        else:
            s.fill((96, 168, 128))
            self._window(pg.Rect(8, 8, W - 16, H - 16), (232, 240, 232), (72, 120, 96))
        picture = self._menu_picture(settings.get("picture"))
        if picture is not None:
            s.blit(picture, settings.get("picture_at", (160, 40)))
        for badge in settings.get("badges") or ():  # {"switch", "picture", "at"}: earned ones
            if self.game.save.event_context.get_switch(badge.get("switch", "")):
                image = self._menu_picture(badge.get("picture"))
                if image is not None:
                    s.blit(image, badge.get("at", (0, 0)))
        ink, ink_shadow = (
            tuple(settings.get("ink", (96, 96, 96))),
            tuple(settings.get("ink_shadow", (208, 208, 200))),
        )
        name = self.player_name()
        self._text(self.tr("creature.card.name", "NAME: ") + name, *places["name"], ink,
                   ink_shadow)  # fmt: skip
        number = self.tr("creature.card.id", "IDNo.") + self.game.expand_message(
            str(settings.get("id", "00000")), plain=True
        )
        self._text(number, *places["id"], ink, ink_shadow, anchor="midtop")
        money = self.game.save.rpg_state.currencies.get(settings.get("currency", "gold"), 0.0)
        symbol = str(self.settings.get("currency_symbol", ""))
        self._text(self.tr("creature.card.money", "MONEY"), *places["money"], ink, ink_shadow)
        self._text(f"{symbol}{money:.0f}", *places["money_value"], ink, ink_shadow,
                   anchor="topright")  # fmt: skip
        if settings.get("dex_switch") is None or self.game.save.event_context.get_switch(
            settings.get("dex_switch")
        ):
            seen = sum(1 for e in self.dex_entries() if self.dex_status(e["species"])[0])
            self._text(self.tr("creature.card.dex", "DEX"), *places["dex"], ink, ink_shadow)
            self._text(str(seen), *places["dex_value"], ink, ink_shadow, anchor="topright")
        seconds = int(self.game.world.counters.get(PLAY_SECONDS, 0.0))
        clock = f"{min(999, seconds // 3600)}:{seconds // 60 % 60:02d}"
        self._text(self.tr("creature.card.time", "TIME"), *places["time"], ink, ink_shadow)
        self._text(clock, *places["time_value"], ink, ink_shadow, anchor="topright")

    def _menu_picture(self, path):
        if not path:
            return None
        path = self.game.expand_message(str(path), plain=True)
        key = ("menu", path)
        if key not in self._images:
            image = None
            if self._path(path).is_file():
                image = self.pg.image.load(str(self._path(path))).convert_alpha()
            self._images[key] = image
        return self._images[key]

    def _draw_options(self):
        settings = self.menu.get("options") or {}
        background = self._menu_picture(settings.get("background"))
        if background is not None:
            self.surface.blit(background, (0, 0))
        else:
            self.surface.fill(tuple(settings.get("backdrop", (128, 152, 200))))
        letter, shadow = self._menu_colours()
        title = settings.get("title") or self.tr("creature.options.title", "OPTION")
        self._frame((16, 8, W - 32, 16))
        self._text(title, 24, 9, letter, shadow)
        rows = self.options()
        self._frame((16, 40, W - 32, 16 * (len(rows) + 1)))
        chosen = tuple(settings.get("chosen", (232, 96, 72)))  # the value in force
        other = tuple(settings.get("values_colour", letter))
        value_shadow = tuple(settings.get("values_shadow", shadow))
        for row, option in enumerate(rows):
            y = 41 + row * 16
            self._spot((16, y - 1, W - 32, 16), "option_cursor", row, key="right")  # next value
            self._text(str(option.get("label", "")), 24, y, letter, shadow)
            values = list(option.get("values") or ())
            value = self.option_value(option["id"])
            if values:
                x = 120
                for n, word in enumerate(values[:3] if len(values) <= 3 else (values[value],)):
                    index = n if len(values) <= 3 else value
                    colour = chosen if index == value else other
                    rect = self._text(str(word), x, y, colour, value_shadow)
                    x = rect.right + 8
            if row == self.option_cursor:
                self._cursor(16, y + 2)
        y = 41 + len(rows) * 16
        self._spot((16, y - 1, W - 32, 16), "option_cursor", len(rows))
        self._text(self.tr("creature.cancel", "CANCEL"), 24, y, letter, shadow)
        if self.option_cursor == len(rows):
            self._cursor(16, y + 2)

    def _draw_dex(self):
        settings = self.menu.get("dex") or {}
        s = self.surface
        background = self._menu_picture(settings.get("background"))
        if background is not None:
            s.blit(background, (0, 0))
        else:
            s.fill((200, 72, 64))
            self._window(self.pg.Rect(112, 8, 120, 144), (248, 248, 240), (96, 96, 96))
        rows = self.dex_rows()
        colours = coloured(DEX_COLOURS, settings)
        ink, ink_shadow = colours["words"]
        x, y = settings.get("list_at", (128, 12))
        ball = self._menu_picture(settings.get("ball"))
        fixed = settings.get("cursor_row")
        if fixed is not None:
            self.dex_scroll = self.list_cursor - int(fixed)
        for row in range(8):
            index = self.dex_scroll + row
            if not 0 <= index < len(rows):
                continue
            entry = rows[index]
            seen, owned = self.dex_status(entry["species"])
            ty = y + row * 16
            self._spot((x - 8, ty - 2, 112, 16), "list_cursor", index)
            self._text(f"No{int(entry['number']):03d}", x, ty, ink, ink_shadow)
            if owned and ball is not None:
                s.blit(ball, (x + 36, ty + 3))
            room = (W - 2 if background is not None else 230) - (x + 46)
            name = self._fitted(str(entry["name"]), room) if seen else "-----"
            self._text(name, x + 46, ty, ink, ink_shadow)
            if index == self.list_cursor:
                self._cursor(x - 8, ty + 2)
        counts = [self.dex_status(e["species"]) for e in self.dex_entries()]
        white, grey = colours["head"]
        sx, sy = settings.get("counts_at", (8, 120))
        self._text(self.tr("creature.dex.seen", "SEEN"), sx, sy, white, grey)
        self._text(str(sum(1 for c in counts if c[0])), sx + 80, sy, white, grey,
                   anchor="topright")  # fmt: skip
        self._text(self.tr("creature.dex.owned", "OWN"), sx, sy + 16, white, grey)
        self._text(str(sum(1 for c in counts if c[1])), sx + 80, sy + 16, white, grey,
                   anchor="topright")  # fmt: skip
        if rows:
            picture = self._front_picture(rows[self.list_cursor]["species"])
            if picture is not None and self.dex_status(rows[self.list_cursor]["species"])[0]:
                s.blit(picture, picture.get_rect(center=settings.get("picture_at", (56, 64))))

    def _draw_dex_entry(self):
        settings = self.menu.get("dex") or {}
        s = self.surface
        background = self._menu_picture(settings.get("entry_background"))
        if background is not None:
            s.blit(background, (0, 0))
        else:
            s.fill((232, 232, 216))
        rows = self.dex_rows()
        entry = rows[self.list_cursor]
        owned = self.dex_status(entry["species"])[1]
        ink, ink_shadow = coloured(DEX_COLOURS, settings)["words"]
        picture = self._front_picture(entry["species"])
        if picture is not None:
            s.blit(picture, picture.get_rect(center=settings.get("entry_picture_at", (48, 72))))
        x, y = settings.get("entry_text_at", (120, 24))
        self._text(f"No{int(entry['number']):03d}  {entry['name']}", x, y, ink, ink_shadow)
        if owned:
            self._text(str(entry.get("category", "")), x, y + 16, ink, ink_shadow)
            measures = (
                ("height", self.tr("creature.dex.height", "HT")),
                ("weight", self.tr("creature.dex.weight", "WT")),
            )
            for row, (name, label) in enumerate(measures):
                if name in entry:  # (a game without measures: no row)
                    self._text(f"{label}  {entry.get(name, '')}", x, y + 40 + row * 16, ink,
                               ink_shadow)  # fmt: skip
            tx, ty = settings.get("entry_words_at", (16, 104))
            step = int(settings.get("entry_line_height", 14))
            width = int(settings.get("entry_words_width", W - 2 * tx))
            lines = [w for part in str(entry.get("text", "")).split("\n")
                     for w in (self.wrap(part, width) if "entry_words_width" in settings or
                               not self._dex_file() else [part])]  # fmt: skip
            for row, line in enumerate(lines[:4]):
                self._text(line, tx, ty + row * step, ink, ink_shadow)

    def _draw_save(self):
        letter, shadow = self._menu_colours()
        x, y = (self.menu.get("save") or {}).get("info_at", (8, 8))
        place = str(getattr(self.game, "area_title_shown", "") or "")
        rows = [(place, "")] if place else []
        rows += [
            (self.tr("creature.save.player", "PLAYER"), self.player_name()),
            (self.tr("creature.save.badges", "BADGES"), str(self._badges())),
            (self.tr("creature.card.dex", "DEX"),
             str(sum(1 for e in self.dex_entries() if self.dex_status(e["species"])[1]))),
            (self.tr("creature.card.time", "TIME"), self._clock()),
        ]  # fmt: skip
        self._frame((x, y, 136, 16 * len(rows)))
        for row, (label, value) in enumerate(rows):
            if not value:  # where the player is: centred, in the place colour
                colour = tuple((self.menu.get("save") or {}).get("place_colour", (0, 160, 0)))
                self._text(label, x + 68, y + row * 16, colour, shadow, anchor="midtop")
                continue
            self._text(label, x, y + row * 16, letter, shadow)
            self._text(value, x + 136, y + row * 16, letter, shadow, anchor="topright")
        step = (self.save_step or ["ask"])[0]
        if step == "ask":
            self._message_window(
                self.tr("creature.save.confirm", "Would you like to save the game?")
            )
            words = [self.tr("creature.yes", "YES"), self.tr("creature.no", "NO")]
            self._list_window(words, self.action_cursor, 216, 112)
        elif step == "saving":
            self._message_window(
                self.tr("creature.save.saving", "SAVING… DON'T TURN OFF THE POWER.")
            )
        else:
            self._message_window(
                self.tr(
                    "creature.save.saved", "{player} saved the game.", player=self.player_name()
                )
            )

    def _badges(self):
        names = (self.menu.get("save") or {}).get("badge_switches") or ()
        return sum(1 for name in names if self.game.save.event_context.get_switch(name))

    def _clock(self):
        seconds = int(self.game.world.counters.get(PLAY_SECONDS, 0.0))
        return f"{min(999, seconds // 3600)}:{seconds // 60 % 60:02d}"
