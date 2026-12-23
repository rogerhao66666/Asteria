"""Pets screen (pause menu > Pets): the creatures the player owns.

A list of owned pets with icon, nickname and species, level, an experience bar and the species'
stats at that level. Up / Down choose, Enter makes the highlighted pet the active one (the one
abilities send out), R renames it (type, Enter keeps, Esc cancels), E evolves it, Esc / P close.

Under the project's Pet Rules the screen has two columns, **Party** and **Storage** (when the
rules keep storage): Left / Right move between them and Enter moves the highlighted pet to the
other column (the party keeps at most ``party_size``, and never loses its last standing one).
Storage in numbered boxes (``box_count`` / ``box_size``) shows one box at a time: Left / Right
go on through the boxes, and what leaves the party goes into the box shown.
F puts a party creature first, H gives it an item of the bag to hold (or takes the one it has
back), X lets a creature go for good after asking.
Each row also shows the pet's current health and moves. Everything comes from the project's
pet species and the save; nothing here knows a game.
"""

from __future__ import annotations

from asteria.rpg.text.built_in_text import translated
from asteria.runtime.creature.battle_style import GENDER_COLOURS, GENDER_MARKS
from asteria.runtime.session.support import GameSessionError

MUTED, TITLE, GOOD = (150, 160, 180), (255, 220, 124), (130, 230, 150)
HEALTH, HEALTH_BG = (90, 203, 130), (48, 53, 66)


class PetsScreen:
    """Made when opened; each frame ``handle(dt, events)`` then ``draw()``; ``closed`` ends it.
    ``back`` is the host mode to return to; ``storage`` opens on the storage column."""

    def __init__(self, runtime, *, back="pause", storage=False):
        self.rt = runtime
        self.index = 0
        self.closed = False
        self.back = back
        self.renaming = None  # the text being typed, or None
        self.composing = ""  # an input method's characters not chosen yet (注音, pinyin...)
        self._text_events = False  # the window sends TEXTINPUT: KEYDOWN letters are not text
        self.message, self.message_left = "", 0.0
        self.column = "storage" if storage and self.two_columns() else "party"
        self.box = 0  # the storage box shown
        self.asking = None  # the creature about to be let go, while the question stands
        self.giving = None  # (creature, [item ids]) while an item is picked for it to hold
        self.item_index = 0

    @property
    def game(self):
        return self.rt.game

    def two_columns(self):
        rules = self.game.pet_rules
        return rules is not None and (rules.storage or bool(rules.party_size))

    def pets(self):
        if not self.two_columns():
            return self.game.pets()
        return self.game.party_pets() if self.column == "party" else self._stored()

    def _stored(self):
        return self.game.pets_in_box(self.box)

    def _turn(self, step):
        """Left / Right: the party, then the storage (box by box), round and round."""
        boxes = self.game.pet_rules.box_count if self.game.boxed() else 1
        at = (0 if self.column == "party" else self.box + 1) + step
        at %= boxes + 1
        self.column, self.index = ("party" if at == 0 else "storage"), 0
        if at:
            self.box = at - 1

    def selected(self):
        pets = self.pets()
        return pets[min(self.index, len(pets) - 1)] if pets else None

    def _say(self, text):
        self.message, self.message_left = text, 2.5

    # -- input -----------------------------------------------------------------------------------
    def handle(self, dt=0.0, events=()):
        rt, pg = self.rt, self.rt.pg
        self.message_left = max(0.0, self.message_left - dt)
        if self.renaming is not None:
            self._typing(events)
            return
        inp = rt.input
        if self.asking is not None:
            self._answer(inp)
            return
        if self.giving is not None:
            self._pick_item(inp)
            return
        if inp.just_pressed("cancel"):
            self.closed = True
            return
        if self.two_columns():
            if inp.just_pressed("move_left"):
                self._turn(-1)
            if inp.just_pressed("move_right"):
                self._turn(1)
        count = len(self.pets())
        if count:
            if inp.just_pressed("move_up"):
                self.index = (self.index - 1) % count
            if inp.just_pressed("move_down"):
                self.index = (self.index + 1) % count
        pet = self.selected()
        if pet is None:
            return
        if inp.just_pressed("confirm") or inp.just_pressed("interact"):
            if self.two_columns():
                self._move(pet)
            else:
                self.game.set_active_pet(pet.instance_id)
                name = self.game.pet_display(pet)
                self._say(self.game.tr("pets.sent_out", "{name} will be sent out", name=name))
        for event in events:
            if event.type != pg.KEYDOWN:
                continue
            if event.key == pg.K_r and not pet.is_egg:
                self._start_renaming(pet)
            elif event.key == pg.K_e:
                self._evolve(pet)
            elif event.key == pg.K_x:
                self.asking = pet
            elif event.key == pg.K_h:
                self._hold(pet)
            elif event.key == pg.K_f and self.two_columns() and self.column == "party":
                order = [p.instance_id for p in self.game.party_pets()]
                order.remove(pet.instance_id)
                self.game.reorder_party_pets([pet.instance_id, *order])
                self.index = 0

    # -- letting go, holding ---------------------------------------------------------------------
    def _answer(self, inp):
        """Enter lets the creature go, Esc keeps it."""
        pet, game = self.asking, self.game
        if inp.just_pressed("cancel"):
            self.asking = None
        elif inp.just_pressed("confirm") or inp.just_pressed("interact"):
            self.asking = None
            name = game.pet_display(pet)
            try:
                game.release_pet(pet.instance_id)
            except GameSessionError as exc:
                self._say(translated(exc, game.tr))
                return
            self._say(game.tr("pets.released", "{name} was let go", name=name))
            self.index = min(self.index, max(0, len(self.pets()) - 1))

    def _hold(self, pet):
        """H: the item it holds goes back to the bag, else one of the bag's is picked."""
        game, items = self.game, self.game.project.rpg_database.items
        if pet.is_egg:
            self._say(game.tr("pets.egg_holds_nothing", "An egg can't hold an item"))
            return
        if pet.held_item_id:
            item_id = game.take_held_item(pet.instance_id)
            item = game.name_of(items.get(item_id), item_id)
            self._say(game.tr("pets.took_item", "{item} went back to the bag", item=item))
            return
        inventory = game.save.rpg_state.inventory
        rows = [i for i in inventory.item_ids() if i in items and "not_held" not in items[i].tags]
        if rows:
            self.giving, self.item_index = (pet, rows), 0
        else:
            self._say(game.tr("pets.nothing_to_hold", "The bag has nothing to hold"))

    def _pick_item(self, inp):
        pet, rows = self.giving
        if inp.just_pressed("move_up"):
            self.item_index = (self.item_index - 1) % len(rows)
        if inp.just_pressed("move_down"):
            self.item_index = (self.item_index + 1) % len(rows)
        if inp.just_pressed("cancel"):
            self.giving = None
        elif inp.just_pressed("confirm") or inp.just_pressed("interact"):
            self.giving, game = None, self.game
            item_id = rows[self.item_index]
            game.give_held_item(pet.instance_id, item_id)
            item = game.name_of(game.project.rpg_database.items[item_id], item_id)
            self._say(game.tr("pets.gave_item", "{name} holds the {item}", item=item,
                              name=game.pet_display(pet)))  # fmt: skip

    def _move(self, pet):
        """Enter in the two-column screen: the pet crosses to the other column."""

        game = self.game
        name = game.pet_display(pet)
        try:
            if self.column == "party":
                game.move_pet_to_storage(pet.instance_id, self.box)
                self._say(game.tr("pets.moved_out", "{name} goes into storage", name=name))
            else:
                game.move_pet_to_party(pet.instance_id)
                self._say(game.tr("pets.moved_in", "{name} joins the party", name=name))
        except Exception as exc:
            self._say(translated(exc, game.tr))
        self.index = min(self.index, max(0, len(self.pets()) - 1))

    def _evolve(self, pet):
        """E: evolve the pet if it qualifies (with a bag item when one is needed)."""
        game = self.game
        species = game.pet_species(pet)
        if species is None:
            return
        inventory = game.save.rpg_state.inventory
        for evolution in species.evolutions:
            if evolution.item_id and inventory.count(evolution.item_id) < 1:
                continue
            if game.pet_evolution(pet.instance_id, item_id=evolution.item_id) is evolution:
                game.evolve_pet(pet.instance_id, item_id=evolution.item_id)
                self._say(game.tr("pets.evolved", "{name} evolved!", name=game.pet_display(pet)))
                return
        self._say(game.tr("pets.not_ready", "Not ready to evolve"))

    def _start_renaming(self, pet):
        """R: type a new name. Text comes as TEXTINPUT, so an input method's characters
        (Chinese, Japanese...) are typed too; its candidate window opens by the name."""
        self.renaming, self.composing = pet.nickname, ""
        key = getattr(self.rt.pg, "key", None)
        try:
            key.start_text_input()
            key.set_text_input_rect((self.rt.width // 2 - 120, self.rt.height - 120, 240, 40))
        except (AttributeError, RuntimeError):  # no window (a test) or no text input
            pass

    def _typing(self, events):
        pg = self.rt.pg
        pet = self.selected()
        text_input, editing = getattr(pg, "TEXTINPUT", None), getattr(pg, "TEXTEDITING", None)
        if text_input is not None and any(e.type == text_input for e in events):
            self._text_events = True
        for event in events:
            if editing is not None and event.type == editing:
                self.composing = str(getattr(event, "text", "") or "")
                continue
            if text_input is not None and event.type == text_input:
                self.composing = ""
                self._type(str(getattr(event, "text", "") or ""))
                continue
            if event.type != pg.KEYDOWN or self.composing:
                continue  # while composing, Enter and Backspace belong to the input method
            if event.key == pg.K_ESCAPE:
                self.renaming = None
            elif event.key in (pg.K_RETURN, pg.K_KP_ENTER):
                self.game.rename_pet(pet.instance_id, self.renaming)
                self.renaming = None
                self._say(self.game.tr("pets.renamed", "Renamed"))
            elif event.key == pg.K_BACKSPACE:
                self.renaming = self.renaming[:-1]
            elif not self._text_events:  # a window without TEXTINPUT: the key's letter
                self._type(getattr(event, "unicode", "") or "")

    def _type(self, text):
        text = "".join(c for c in text if c.isprintable())
        self.renaming = (self.renaming + text)[:24]

    # -- drawing ---------------------------------------------------------------------------------
    def _move_names(self, pet):
        library = self.game.project.gameplay_library.abilities
        names = []
        for ability_id in self.game.pet_moves(pet):
            definition = library.get(ability_id)
            name = self.game.name_of(definition) or ability_id
            left = self.game.pet_uses_left(pet, ability_id)
            names.append(name if left is None else f"{name} {left}/{definition.max_uses}")
        return names

    def draw(self):
        rt = self.rt
        pg, screen = rt.pg, rt.screen
        game = self.game
        c = self.canvas = rt.menu_canvas("pets")
        layout = c.layout
        if layout is None or (layout.background_color is None and not layout.background_image):
            screen.fill((10, 12, 20))
        c.begin()
        tr = game.tr
        two = self.two_columns()
        c.text("title", tr("pets.title", "Pets"), 36, 22, size=34, color=c.tone("title", TITLE))
        if two:
            hint = tr(
                "pets.party_hint",
                "Up / Down: choose   Left / Right: party / storage   Enter: move   R: rename"
                "   Esc: back",
            )
        else:
            hint = tr(
                "pets.hint", "Up / Down: choose   Enter: send this one out   R: rename   Esc: back"
            )
        c.text("help", hint, 36, 62, size=18, color=c.tone("muted", MUTED))
        if pets_here := self.pets():
            more = tr("pets.more_hint", "H: held item   X: let go")
            if two and self.column == "party" and len(pets_here) > 1:
                more += "   " + tr("pets.first_hint", "F: put first")
            rt.text(more, 36, rt.height - 34, size=16, color=MUTED)
        if two:
            rules = game.pet_rules
            party = tr("pets.party", "Party")
            if rules.party_size:
                party += f"  {len(game.party_pets())}/{rules.party_size}"
            storage = tr("pets.storage", "Storage")
            if rules.storage:
                storage += f"  {len(game.stored_pets())}"
            if game.boxed():
                storage = tr("pets.box", "Box {number}", number=self.box + 1)
                storage += f"  {len(self._stored())}/{rules.box_size}"
            for label, key, x in ((party, "party", 36), (storage, "storage", rt.width / 2 + 8)):
                color = TITLE if self.column == key else MUTED
                rt.text(label, x, 92, size=24, color=color)
        pets = self.pets()
        top = 124 if two else 100
        if not pets and not two:
            rt.text(tr("pets.none", "You have no pets yet."), 36, top + 10, size=22, color=MUTED)
            self._footer()
            c.finish()
            return
        active = game.active_pet()
        at = c.place("rows", (36, top, rt.width - 72, rt.height - top - 70), 64 if not two else 78)
        row_h = at.row
        width = at.rect[2]
        x0 = at.x(36)
        top = at.y(top)
        if two:
            width = rt.width / 2 - 44
            x0 = 36 if self.column == "party" else rt.width / 2 + 8
            other = self._stored() if self.column == "party" else game.party_pets()
            if not pets:
                empty = tr("pets.nobody_here", "Nobody here")
                rt.text(empty, x0 + 12, top + 10, size=20, color=MUTED)
            ox = rt.width / 2 + 8 if self.column == "party" else 36
            for i, pet in enumerate(other):  # the other column, dimmed
                y = top + i * (row_h + 8)
                rect = pg.Rect(ox, y, width, row_h)
                self._spot(rect, "storage" if self.column == "party" else "party", i)
                pg.draw.rect(screen, (16, 19, 30), rect, border_radius=8)
                pg.draw.rect(screen, (50, 56, 72), rect, 1, 8)
                self._row(pet, rect, selected=False, active=active, dim=True)
        element = c.element("rows")
        for i, pet in enumerate(pets):
            y = top + i * (row_h + 8)
            rect = pg.Rect(x0, y, width, row_h)
            self._spot(rect, self.column, i)
            selected = i == min(self.index, len(pets) - 1)
            if element is not None and (element.skin or element.image):
                c._draw_look(element, tuple(rect))  # the layout's row picture
            else:
                fill = (30, 40, 62) if selected else (20, 24, 38)
                pg.draw.rect(screen, fill, rect, border_radius=8)
            if selected:
                c.selection(
                    "rows",
                    tuple(rect),
                    lambda rect=rect: pg.draw.rect(screen, TITLE, rect, 2, 8),
                )
            else:
                pg.draw.rect(screen, (60, 66, 84), rect, 1, 8)
            self._row(pet, rect, selected=selected, active=active, dim=False)
        self._footer()
        c.finish()

    def _spot(self, rect, column, index):
        """A pet's row as a mouse hotspot (D85): pointing picks it (in either column), a click
        is Enter; nothing while a name is being typed."""
        if self.renaming is None:
            self.rt.hotspot(tuple(rect), lambda: self._point(column, index))

    def _point(self, column, index):
        self.column, self.index = column, index

    def _row(self, pet, rect, *, selected, active, dim):
        rt, pg, screen, game, tr = self.rt, self.rt.pg, self.rt.screen, self.game, self.game.tr
        y = rect.y
        species = game.pet_species(pet)
        text_color = (120, 124, 140) if dim else (255, 255, 255)
        if not (
            species and species.icon_id and rt._draw_icon(species.icon_id, rect.x + 12, y + 8, 48)
        ):
            rt.text(
                pet.species_id[:2].upper(),
                rect.x + 36,
                y + rect.h / 2,
                size=28,
                color=TITLE,
                anchor="center",
            )
        name = self.game.pet_display(pet)
        if self.renaming is not None and selected:
            name = self.renaming + self.composing + "_"
        written = rt.text(name, rect.x + 76, y + 8, size=24, color=text_color)
        if pet.is_egg:
            return
        self._marks(pet, written, rect, y)
        kind = self.game.name_of(species, pet.species_id)
        line = tr("pets.level", "{kind}   Lv {level}", kind=kind, level=pet.level)
        if species is not None and pet.affinity:
            line += "   " + tr("pets.bond", "Bond {bond}", bond=f"{pet.affinity:g}")
        rt.text(line, rect.x + 76, y + 36, size=18, color=MUTED)
        if pet is active and not self.two_columns():
            rt.text(tr("pets.active", "ACTIVE"), rect.right - 100, y + 10, size=20, color=GOOD)
        need = species.exp_to_next(pet.level) if species else 1.0
        full = species is not None and pet.level >= species.max_level
        fraction = 1.0 if full else max(0.0, min(1.0, pet.experience / need))
        bar = pg.Rect(rect.right - 260, y + 40, 220, 10)
        pg.draw.rect(screen, (14, 16, 24), bar.inflate(2, 2), border_radius=4)
        pg.draw.rect(screen, (214, 172, 58), (bar.x, bar.y, int(bar.w * fraction), bar.h), 0, 4)
        if not self.two_columns():
            if species is not None:
                stats = "   ".join(
                    f"{game.stat_name(k)} {v:g}" for k, v in game.pet_stats_at(pet).items()
                )
                rt.text(stats, rect.right - 560, y + 12, size=18, color=(170, 210, 240))
            return
        hp = game.rules.knockout_resource_id
        maxima = game.pet_resources_at(pet)
        if hp and hp in maxima:
            current = pet.resources.get(hp, maxima[hp])
            health = pg.Rect(rect.right - 260, y + 14, 220, 10)
            pg.draw.rect(screen, HEALTH_BG, health, border_radius=4)
            share = max(0.0, min(1.0, current / max(1.0, maxima[hp])))
            colour = HEALTH if share > 0.5 else ((230, 190, 80) if share > 0.2 else (220, 90, 80))
            pg.draw.rect(
                screen, colour, (health.x, health.y, int(health.w * share), health.h), 0, 4
            )
            label = tr(
                "pets.health",
                "HP {current}/{maximum}",
                current=f"{current:g}",
                maximum=f"{maxima[hp]:g}",
            )
            rt.text(label, rect.right - 260, y + 26, size=14, color=MUTED)
        moves = "   ".join(self._move_names(pet))
        rt.text(moves, rect.x + 76, y + 56, size=15, color=(170, 210, 240) if not dim else MUTED)

    def _marks(self, pet, name, rect, y):
        """After the name: its gender's sign, a star for the rare look, what it holds."""
        rt, game = self.rt, self.game
        x = (name.right if name is not None else rect.x + 200) + 8
        rows = GENDER_MARKS.get(pet.gender, ())
        for dy, row in enumerate(rows):
            for dx, dot in enumerate(row):
                if dot != ".":
                    place = (x + dx * 2, y + 12 + dy * 2, 2, 2)
                    rt.pg.draw.rect(rt.screen, GENDER_COLOURS[pet.gender], place)
        x += 16 if rows else 0
        if pet.variant:
            x = rt.text("★", x, y + 9, size=18, color=TITLE).right + 8
        if pet.held_item_id:
            item = game.project.rpg_database.items.get(pet.held_item_id)
            held = game.name_of(item, pet.held_item_id)
            rt.text(held, x, y + 13, size=15, color=(226, 190, 120))

    def _footer(self):
        rt = self.rt
        if self.asking is not None or self.giving is not None:
            self._draw_question()
            return
        if self.renaming is not None:
            rt.text(
                rt.game.tr("pets.rename_hint", "Type a name, Enter keeps it, Esc cancels"),
                rt.width / 2,
                rt.height - 60,
                size=20,
                color=(175, 235, 255),
                anchor="center",
            )
        elif self.message_left > 0:
            rt.text(
                self.message,
                rt.width / 2,
                rt.height - 40,
                size=20,
                color=(175, 235, 255),
                anchor="center",
            )

    def _draw_question(self):
        """The window over the list: let this one go? / what should it hold?"""
        rt, tr, game = self.rt, self.game.tr, self.game
        rows = self.giving[1] if self.giving is not None else ()
        first = max(0, min(self.item_index - 4, len(rows) - 8))
        shown = rows[first : first + 8]
        w, h = 480, 92 + 30 * len(shown)
        x, y = (rt.width - w) // 2, (rt.height - h) // 2
        rt.panel((x, y, w, h), fill=(12, 18, 28, 245), border=(130, 200, 255))
        if self.asking is not None:
            name = game.pet_display(self.asking)
            title = tr("pets.release_ask", "Let {name} go for good?", name=name)
            hint = tr("pets.release_hint", "Enter: let it go   Esc: keep it")
        else:
            title = tr("pets.hold_what", "What should it hold?")
            hint = tr("pets.choose_hint", "Enter: choose   Esc: none")
        rt.text(title, rt.width / 2, y + 16, size=22, color=TITLE, center=True)
        for row, item_id in enumerate(shown):
            at = first + row
            box = rt.pg.Rect(x + 16, y + 50 + row * 30, w - 32, 27)
            if at == self.item_index:
                rt.pg.draw.rect(rt.screen, (38, 56, 88), box, border_radius=5)
            name = game.name_of(game.project.rpg_database.items[item_id], item_id)
            rt.text(name, box.x + 10, box.y + 4, size=18, color=(255, 255, 255))
            rt.hotspot(tuple(box), lambda at=at: setattr(self, "item_index", at))
        rt.text(hint, rt.width / 2, y + h - 28, size=16, color=MUTED, center=True)


__all__ = ["PetsScreen"]
