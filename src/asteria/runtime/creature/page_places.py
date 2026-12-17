"""Where the party screen and the bag put things, and the colours of their words: the places
and colours a project sets in ``party`` and ``bag`` of ``battle.creature_screen``, read by the
drawing and by the mouse alike."""

from __future__ import annotations

from asteria.rpg.text.data_text import key as tag_key

PARTY_PLACES = {  # the party screen: six slots, what stands in them, the cancel and the line
    "slot1": (8, 24, 80, 56),
    **{f"slot{k + 2}": (96, 8 + 24 * k, 144, 24) for k in range(5)},
    "icon1": (0, 24),
    **{f"icon{k + 2}": (88, 2 + 24 * k) for k in range(5)},
    "ball1": (0, 18),
    **{f"ball{k + 2}": (86, 9 + 24 * k) for k in range(5)},
    # inside the first slot and inside the others; ``hp`` and ``hp_max`` are right edges
    "first_name": (24, 11),
    "first_level": (32, 20),
    "first_hp": (51, 37),
    "first_hp_max": (77, 37),
    "first_bar": (24, 35),
    "other_name": (22, 3),
    "other_level": (30, 12),
    "other_hp": (115, 12),
    "other_hp_max": (141, 12),
    "other_bar": (88, 10),
    "cancel": (184, 136),
    "message": (0, 128),
}
BAG_PLACES = {  # the bag: the pocket's picture (its middle), name and arrows, the goods
    "picture": (68, 66),
    "pocket": (64, 9),
    "arrow_left": (20, 8),
    "arrow_right": (92, 8),
    "list": (112, 16, 120, 128),
    "description": (4, 106),
    "icon": (12, 76),
}
ROW = 16  # a row of the bag's list
PARTY_COLOURS = {"words": ((248, 248, 248), (112, 112, 112)),
                 "message": ((72, 72, 72), (208, 208, 200))}  # fmt: skip
BAG_COLOURS = {
    "pocket": ((248, 248, 248), (232, 64, 56)),
    "list": ((72, 72, 72), (208, 208, 200)),
    "description": ((248, 248, 248), (98, 98, 98)),
}


def placed(defaults, settings):
    """``defaults`` with the places a screen's ``settings`` move (``places``)."""
    moved = {k: tuple(v) for k, v in (settings.get("places") or {}).items() if v is not None}
    return {**defaults, **moved}


def text_box(place, width=104, rows=3, step=14):
    """``(x, y, width, rows)`` of words that wrap: a place of two numbers is their corner, one
    of four also says how wide they run and how many lines fit."""
    if len(place) < 4:
        return (*place, width, rows)
    return (place[0], place[1], int(place[2]), max(1, int(place[3]) // step))


def coloured(defaults, settings):
    """``defaults`` with the (letter, shadow) pairs a screen's ``settings`` set (``colours``)."""
    own = settings.get("colours") or {}
    return {**defaults, **{k: (tuple(v[0]), tuple(v[1])) for k, v in own.items()}}


class PagePlacesMixin:
    """Gives the party screen and the bag their places from the project's settings."""

    BAG_ROWS = 8  # goods shown at once when the project does not size the list

    def _begin_pages(self):
        party, bag = self.settings.get("party") or {}, self.settings.get("bag") or {}
        at = placed(PARTY_PLACES, party)
        self.PARTY_SLOTS = tuple(at[f"slot{n}"] for n in range(1, 7))
        self.PARTY_ICON = tuple(at[f"icon{n}"][:2] for n in range(1, 7))
        self.PARTY_BALL = tuple(at[f"ball{n}"][:2] for n in range(1, 7))
        self.PARTY_TEXT = {
            kind: tuple(
                at[f"{slot}_{part}"][:2] for part in ("name", "level", "hp", "hp_max", "bar")
            )
            for kind, slot in (("main", "first"), ("wide", "other"))
        }
        self.PARTY_CANCEL, self.PARTY_MESSAGE = at["cancel"][:2], at["message"][:2]
        self.party_colours = coloured({**PARTY_COLOURS, "message": self.colours["menu"]}, party)
        at = placed(BAG_PLACES, bag)
        self.BAG_CENTRE, self.BAG_POCKET_NAME = at["picture"][:2], at["pocket"][:2]
        self.BAG_ARROWS = (at["arrow_left"][:2], at["arrow_right"][:2])
        self.BAG_LIST = at["list"][:3]
        self.BAG_DESCRIPTION, self.BAG_ICON = text_box(at["description"]), at["icon"][:2]
        if len((bag.get("places") or {}).get("list") or ()) == 4:  # as many rows as fit in it
            self.BAG_ROWS = max(1, int(at["list"][3]) // ROW)
        self.bag_colours = coloured(BAG_COLOURS, bag)

    def kind_name(self, tag):
        """A creature's or a move's type as it is written: the name its property has (Game
        Systems, Properties, or the player's language), else the tag's last word in capitals."""
        tag = str(tag)
        defined = getattr(self.game.project.rpg_database, "tag_definitions", {}).get(tag.lower())
        lookup = self.game.data_lookup
        if defined is not None or (lookup is not None and lookup(tag_key("tag", tag))):
            return self.game.tag_name(tag)
        return tag.rpartition(".")[2].upper()


__all__ = [
    "BAG_COLOURS",
    "BAG_PLACES",
    "PARTY_COLOURS",
    "PARTY_PLACES",
    "PagePlacesMixin",
    "text_box",
]
