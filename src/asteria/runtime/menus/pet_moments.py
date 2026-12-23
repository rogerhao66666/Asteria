"""What happens to a creature in the field, shown to the player: evolving (which the cancel key
stops), an egg that hatches, and the list a story event asks one creature or move from
(CHOOSE_PET, CHOOSE_PET_MOVE). The pictures are the battle's (``battle.creature_screen.front``),
else the species' icon."""

from __future__ import annotations

from pathlib import Path

from asteria.presentation.screens.creature import creature_settings

PANEL, EDGE = (12, 18, 28, 240), (130, 200, 255)
TITLE, INK, MUTED = (255, 220, 124), (255, 255, 255), (170, 190, 214)
CHANGE_SECONDS = 4.0  # an evolution's play between its first line and its last


class _PetScreen:
    def __init__(self, runtime):
        self.rt = runtime
        self.done = False
        self.time = 0.0
        self._pictures = {}

    @property
    def game(self):
        return self.rt.game

    def _picture(self, species_id, variant=False):
        """The species' front picture as large as fits the stage, or None."""
        key = (species_id, variant)
        if key not in self._pictures:
            settings = creature_settings(self.rt, "battle.creature_screen")
            image = None
            for name in ("front_variant", "front") if variant else ("front",):
                pattern = settings.get(name)
                path = Path(self.rt.resource_root) / str(pattern or "").format(species=species_id)
                if pattern and path.is_file():
                    image = self.rt.pg.image.load(str(path)).convert_alpha()
                    break
            if image is not None:
                w, h = image.get_size()
                scale = max(1, int(min(self.rt.width * 0.4 / w, self.rt.height * 0.45 / h)))
                image = self.rt.pg.transform.scale(image, (w * scale, h * scale))
            self._pictures[key] = image
        return self._pictures[key]

    def _draw_creature(self, species_id, *, variant=False, white=0.0):
        rt, pg = self.rt, self.rt.pg
        centre = (rt.width // 2, int(rt.height * 0.4))
        picture = self._picture(species_id, variant)
        if picture is None:
            species = self.game.project.rpg_database.pet_species.get(species_id)
            size = 160
            spot = (centre[0] - size // 2, centre[1] - size // 2)
            if species is None or not (
                species.icon_id and rt._draw_icon(species.icon_id, *spot, size)
            ):
                rt.text(species_id[:2].upper(), *centre, size=90, color=TITLE, anchor="center")
            return
        if white > 0:
            picture = picture.copy()
            glow = round(255 * min(1.0, white))
            picture.fill((glow, glow, glow, 0), special_flags=pg.BLEND_RGBA_ADD)
        rt.screen.blit(picture, picture.get_rect(center=centre))

    def _message(self, text, hint=""):
        rt = self.rt
        x, w, h = 60, rt.width - 120, 92
        y = rt.height - h - 24
        rt.panel((x, y, w, h), fill=PANEL, border=EDGE)
        rt.text(text, rt.width / 2, y + 26, size=26, color=INK, center=True)
        if hint:
            rt.text(hint, rt.width / 2, y + 64, size=16, color=MUTED, center=True)
        rt.hotspot((x, y, w, h))

    def _key(self, *actions):
        return any(self.rt.input.just_pressed(a) for a in actions)


class EvolutionScreen(_PetScreen):
    """One creature's evolution: a line, the change (cancel stops it), the outcome."""

    def __init__(self, runtime, waiting):
        super().__init__(runtime)
        self.instance_id, self.to_species, _moment = waiting
        self.pet = self.game._pet(self.instance_id)
        self.from_species, self.name = self.pet.species_id, self.game.pet_display(self.pet)
        self.phase = "ask"

    def update(self, dt, events=()):
        self.time += dt
        if self.phase == "ask":
            if self._key("confirm", "interact"):
                self.phase, self.time = "change", 0.0
            elif self._key("cancel"):
                self._stop()
        elif self.phase == "change":
            if self._key("cancel"):
                self._stop()
            elif self.time >= CHANGE_SECONDS:
                self.game.answer_evolution(self.instance_id, True)
                self.phase, self.time = "done", 0.0
        elif self._key("confirm", "interact", "cancel"):
            self.done = True

    def _stop(self):
        self.game.answer_evolution(self.instance_id, False)
        self.phase, self.time = "stopped", 0.0

    def draw(self):
        tr = self.game.tr
        self.rt.screen.fill((10, 12, 20))
        variant = self.pet.variant
        if self.phase == "change":
            share = self.time / CHANGE_SECONDS
            # the two shapes take turns, faster and faster, as plain white light
            beat = int((share * 3.2) ** 2.6)
            shown = self.to_species if beat % 2 else self.from_species
            self._draw_creature(shown, variant=variant, white=min(1.0, share * 4))
            self._message(
                tr("pets.evolving", "{name} is evolving!", name=self.name),
                tr("pets.evolving_hint", "Esc: stop it"),
            )
            return
        shown = self.to_species if self.phase == "done" else self.from_species
        self._draw_creature(shown, variant=variant)
        species = self.game.project.rpg_database.pet_species.get(self.to_species)
        line = {
            "ask": lambda: tr("pets.evolve_begin", "What? {name} is changing!", name=self.name),
            "stopped": lambda: tr("pets.evolve_stopped", "{name} stopped changing.",
                                  name=self.name),
            "done": lambda: tr("pets.evolve_done", "{name} evolved into {species}!",
                               name=self.name,
                               species=self.game.name_of(species, self.to_species)),
        }[self.phase]()  # fmt: skip
        hint = (
            tr("pets.evolve_hint", "Enter: let it   Esc: stop it") if self.phase == "ask" else ""
        )
        self._message(line, hint)


class HatchScreen(_PetScreen):
    """An egg opens: a shake, then who is in it."""

    def __init__(self, runtime, instance_id):
        super().__init__(runtime)
        self.pet = self.game._pet(instance_id)
        self.open = False

    def update(self, dt, events=()):
        self.time += dt
        if not self.open:
            if self.time > 1.6 or self._key("confirm", "interact"):
                self.open = True
        elif self._key("confirm", "interact", "cancel"):
            self.done = True

    def draw(self):
        rt, pg, tr = self.rt, self.rt.pg, self.game.tr
        rt.screen.fill((10, 12, 20))
        if self.open:
            self._draw_creature(self.pet.species_id, variant=self.pet.variant)
            name = self.game.pet_display(self.pet)
            self._message(tr("pets.hatched", "{name} hatched from the egg!", name=name))
            return
        sway = round(8 * ((self.time * 6) % 2 - 1)) if self.time > 0.4 else 0
        shell = pg.Rect(0, 0, 110, 140)
        shell.center = (rt.width // 2 + sway, int(rt.height * 0.4))
        pg.draw.ellipse(rt.screen, (240, 232, 206), shell)
        pg.draw.ellipse(rt.screen, (186, 170, 130), shell, 3)
        self._message(tr("pets.hatching", "The egg is moving..."))


class PetChoiceScreen(_PetScreen):
    """``rows`` of ``(value, name, detail)`` over the field; the chosen value goes to the
    request's variable, "" when the player backs out."""

    ROWS = 8

    def __init__(self, runtime, request):
        super().__init__(runtime)
        self.request, self.index = request, 0

    def update(self, dt, events=()):
        rows = self.request["rows"]
        if self._key("move_up"):
            self.index = (self.index - 1) % len(rows)
        if self._key("move_down"):
            self.index = (self.index + 1) % len(rows)
        if self._key("cancel"):
            self._finish("")
        elif self._key("confirm", "interact"):
            self._finish(rows[self.index][0])

    def _finish(self, value):
        self.game.finish_pet_choice(value)
        self.done = True

    def draw(self):
        rt, rows = self.rt, self.request["rows"]
        first = max(0, min(self.index - self.ROWS // 2, len(rows) - self.ROWS))
        shown = rows[first : first + self.ROWS]
        w, h = 460, 84 + 36 * len(shown)
        x, y = (rt.width - w) // 2, max(10, (rt.height - h) // 2)
        rt.panel((x, y, w, h), fill=PANEL, border=EDGE)
        rt.text(self.request["prompt"], rt.width / 2, y + 12, size=24, color=TITLE, center=True)
        for row, (_value, name, detail) in enumerate(shown):
            n, top = first + row, y + 48 + row * 36
            box = rt.pg.Rect(x + 14, top, w - 28, 32)
            if n == self.index:
                rt.pg.draw.rect(rt.screen, (38, 56, 88), box, border_radius=6)
                rt.pg.draw.rect(rt.screen, TITLE, box, 1, 6)
            rt.text(name, box.x + 12, top + 5, size=20, color=INK)
            if detail:
                rt.text(detail, box.right - 90, top + 7, size=17, color=MUTED)
            rt.hotspot(tuple(box), lambda n=n: setattr(self, "index", n))
        hint = self.game.tr("pets.choose_hint", "Enter: choose   Esc: none")
        rt.text(hint, rt.width / 2, y + h - 26, size=15, color=MUTED, center=True)


__all__ = ["EvolutionScreen", "HatchScreen", "PetChoiceScreen"]
