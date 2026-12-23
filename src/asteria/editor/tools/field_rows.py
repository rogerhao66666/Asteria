"""The ``field`` section of Game Folder Settings with its tables made ready to use: floors that
slide, currents, fishing, rides, tile actions, moving tiles and what keeps wild creatures away
(``FieldSettingsTree``).

"Add" puts in a whole row of such a table, every option listed with the value the engine takes
when it is left out; each is picked from what the project has - the Properties its tiles carry,
its scenes, switches, variables, events, items, encounters, sounds and animations. Options left
at the engine's own value are not written to the file (``without_defaults``), and rows nobody
touched stay as they were written.
"""

from __future__ import annotations

import copy

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QWidget,
)

from asteria.editor.events.field_names import (
    clip_names,
    river_names,
    sound_pairs,
    state_names,
    tile_properties,
)
from asteria.editor.events.world_command_form import PlainNumber
from asteria.editor.menus.creature_screens_dialog import SettingsTree
from asteria.editor.records.vocabulary import vocabulary_for, words
from asteria.editor.ui.fit import ValueCombo
from asteria.editor.ui.i18n import translate
from asteria.runtime.field.forced_movement import CARRIES

SECTION = "field"
CATCHES = "catches"
WHERE = {"tag": "", "unless_tag": "", "region": 0, "scenes": []}
WHEN = {"switch": "", "unless_switch": "", "variable": "", "value": 0, "unless": "",
        "unless_value": 0}  # fmt: skip
CARRIED = {"speed": 0.0, "steer": False, "animate": False, "clip": "", "encounters": True,
           "sound": "", "carries": "everyone"}  # fmt: skip
TABLES = {  # table -> every option of a row, as the engine takes it when it is left out
    "slides": {**WHERE, **CARRIED, **WHEN},
    "currents": {**WHERE, "way": "", "reverse_switch": "", "way_variable": "", "turn": False,
                 **CARRIED, **WHEN},
    "fishing": {**WHERE, "item": "", "key": "interact", CATCHES: [], "wait": [1.0, 4.0],
                "react": 0.8, "bites": 1, "bite_chance": 1.0, "early": "ignore", "clip": "",
                "line": True, "bite_emote": "", "cast_sound": "", "bite_sound": "",
                "catch_sound": "", "miss_sound": "", **WHEN},
    CATCHES: {"weight": 1.0, "encounter": "", "item": "", "quantity": 1, "program": "", **WHERE,
              **WHEN},
    "rides": {"variable": "", "value": 1, "tag": "", "speed": 0.0, "scenes": [],
              "leave_program": "", "music": ""},
    "tile_actions": {"tag": "", "program": "", "key": "interact", "at": "", "unless_tag": "",
                     "region": 0, "scenes": [], **WHEN},
    "repel": {"variable": "", "wears_off": ""},
    "tile_animations": {"tag": "", "play": "forward", "pace": 1.0, "scenes": [], **WHEN},
}  # fmt: skip
ALWAYS = {"rides": ("variable", "value"), "repel": ("variable",)}  # written whatever they hold
TITLES = {
    "slides": "Sliding Floors",
    "currents": "Currents and Conveyors",
    "fishing": "Fishing",
    CATCHES: "On the Line",
    "rides": "Rides",
    "tile_actions": "Tile Actions",
    "tile_animations": "Animated Tiles",
    "repel": "Keeps Wild Creatures Away",
}
ADD = (
    ("slides", "Sliding Floor"),
    ("currents", "Current or Conveyor"),
    ("fishing", "Fishing Spot"),
    ("rides", "Ride"),
    ("tile_actions", "Tile Action"),
    ("tile_animations", "Animated Tile"),
    ("repel", "Keeps Wild Creatures Away"),
)
LABELS = {
    "tag": "Tile Property",
    "unless_tag": "Not on Tiles With",
    "region": "Region",
    "scenes": "Scenes",
    "switch": "Only While On",
    "unless_switch": "Only While Off",
    "variable": "Only When Variable",
    "value": "Has the Value",
    "unless": "Not When Variable",
    "unless_value": "Has the Value",
    "speed": "Speed",
    "steer": "Player Can Steer",
    "animate": "Walks While Carried",
    "clip": "Animation",
    "encounters": "Random Encounters",
    "sound": "Sound",
    "carries": "Carries",
    "way": "Pushes",
    "reverse_switch": "Runs Backwards While On",
    "way_variable": "Variable That Holds the Way",
    "turn": "Turns Them the Way It Goes",
    "item": "Item",
    "key": "Key",
    "wait": "Seconds Until a Bite",
    "react": "Seconds to React",
    "bites": "Bites in a Row",
    "bite_chance": "Chance of a Bite",
    "early": "Key Pressed Too Early",
    "line": "Draw the Line",
    "bite_emote": "Mark at a Bite",
    "cast_sound": "Cast Sound",
    "bite_sound": "Bite Sound",
    "catch_sound": "Catch Sound",
    "miss_sound": "Miss Sound",
    "weight": "Weight",
    "encounter": "Encounter",
    "quantity": "Quantity",
    "program": "Event",
    "leave_program": "Event When Leaving",
    "wears_off": "Event When It Wears Off",
    "music": "Music",
    "at": "Which Tile",
    "play": "Plays",
    "pace": "Times as Fast",
}
LABELS_IN = {
    ("fishing", "item"): "Rod in the Bag",
    ("rides", "variable"): "Riding When Variable",
    ("rides", "tag"): "Moves on Tiles With",
    ("repel", "variable"): "Variable That Counts the Steps",
}
HELP = {
    "tag": "The tiles this is about: a Property of theirs, set in the tile set.",
    "unless_tag": "Tiles that have this Property too are left out.",
    "region": "Only where this number is painted on the map's region layer. 0: anywhere.",
    "scenes": "The scenes it works in.",
    "switch": "It works only while this switch is on.",
    "unless_switch": "It works only while this switch is off.",
    "variable": "It works only while this variable has the value below. A ride is one: "
    "only while surfing, say.",
    "unless": "It does not work while this variable has the value below.",
    "speed": "World units a second. 0: as fast as walking.",
    "steer": "The keys held choose the way at each tile; with none held, the floor does. "
    "Off: the keys do nothing until it lets go.",
    "animate": "Off: the standing picture slides along.",
    "clip": "The player's animation meanwhile, one for each way it faces.",
    "encounters": "Off: no random encounter starts on the tiles passed.",
    "carries": "Everybody and everything pushed, only the player, or only the others.",
    "way": "The way it pushes. Each Tile Says: by a Property of its own that ends in the way, "
    "as river_right and river_down, so one row makes a river with bends.",
    "reverse_switch": "While this switch is on the whole current flows back, bends included.",
    "way_variable": "Its value is the way: up, down, left, right, or still.",
    "turn": "Whoever is carried faces the way it goes.",
    "wait": "The shortest and the longest wait.",
    "react": "How long the player has to press the key at a bite.",
    "bites": "How many bites must be answered one after another.",
    "bite_chance": "0 to 1: how often there is a bite at all.",
    "early": "What a key pressed before the bite does.",
    "line": "The line and the float drawn on the water.",
    "bite_emote": "The mark over the player, from the field's emotes.",
    "weight": "How often, against the other rows: 3 comes three times as often as 1.",
    CATCHES: "What may be on the line: an encounter, an item or an event. A row with none of "
    "them: nothing bites.",
    "leave_program": "Runs when the player heads for free ground.",
    "key": "The control that starts it.",
    "play": "How the tiles' animation runs while this row applies: a river that flows back, a "
    "machine that stands still.",
    "pace": "2: twice as fast as the tile set says. 0.5: half as fast.",
}
HELP_IN = {
    ("fishing", "item"): "Needed to fish with this row. The first row that fits counts: put the "
    "best rod first.",
    ("rides", "variable"): "The player rides while this variable has the value below.",
    ("repel", "variable"): "The steps left, one less at each step. While it is above 0, wild "
    "creatures weaker than the party's first one that stands do not come. An item's event sets "
    "it to 100, say.",
    ("rides", "tag"): "The tiles it moves on, walls or not, and only those.",
}
CHOICES = {
    "way": ([(w, words(w)) for w in ("up", "down", "left", "right")], "Each Tile Says"),
    "carries": ([(CARRIES[0], "Everybody"), (CARRIES[1], "Only the Player"),
                 (CARRIES[2], "Only the Others")], None),
    "early": ([("ignore", "Nothing Happens"), ("miss", "Loses the Bite")], None),
    "play": ([("forward", "In Order"), ("backward", "In Reverse"),
              ("still", "Stands Still")], None),
    "at": ([("here", "The One Stood On")], "The One Ahead"),
}  # fmt: skip
KEYS = (("interact", "Action Key"), ("cancel", "Cancel Key"), ("run", "Run Key"))
KEYS_MORE = {
    "fishing": (("none", "Only an Event (Fish)"),),
    "tile_actions": (("step", "None: Walking Onto It"),),
}
SWITCHES = ("switch", "unless_switch", "reverse_switch")
VARIABLES = ("variable", "unless", "way_variable")
DEPENDS = {"value": "variable", "unless_value": "unless"}  # means nothing without the other
GUESSES = {  # the Property a new row starts with, when the tiles have one that says so
    "slides": ("ice", "slide", "slip"),
    "currents": ("current", "river", "conveyor", "flow", "stream"),
    "fishing": ("water", "river", "sea", "pond"),
    "rides": ("water", "river", "sea"),
    "tile_animations": ("water", "river", "sea"),
}


def table_of(path):
    """The table whose row holds the option at ``path`` (or is at it), or None."""
    if len(path) >= 4 and path[0] == "fishing" and path[2] == CATCHES:
        return CATCHES
    return path[0] if len(path) >= 2 and path[0] in TABLES else None


def _filled(table, row):
    out = {**copy.deepcopy(TABLES[table]), **copy.deepcopy(row)}
    if table == "fishing" and isinstance(out[CATCHES], list):
        out[CATCHES] = [_filled(CATCHES, r) if isinstance(r, dict) else r for r in out[CATCHES]]
    return out


def with_defaults(data):
    """The section with every option of its tables listed."""
    out = copy.deepcopy(data)
    if isinstance(out.get("repel"), dict):  # one, written without its list
        out["repel"] = [out["repel"]]
    for table in TABLES:
        if table != CATCHES and isinstance(out.get(table), list):
            out[table] = [_filled(table, r) if isinstance(r, dict) else r for r in out[table]]
    return out


def _stripped(table, row):
    out = {}
    for key, value in row.items():
        if key == CATCHES and isinstance(value, list):
            value = [_stripped(CATCHES, r) if isinstance(r, dict) else r for r in value]
        on = DEPENDS.get(key)
        kept = key in ALWAYS.get(table, ()) or (on is not None and row.get(on))
        if not kept and key in TABLES[table] and value == TABLES[table][key]:
            continue
        if on is not None and not kept and not row.get(on):
            continue
        out[key] = value
    return out


def without_defaults(data, written):
    """``data`` without the options left at the engine's own value; a row that says the same as
    one of ``written`` (the section as the file had it) stays as it was written there."""
    out = copy.deepcopy(data)
    for table in TABLES:
        if table == CATCHES or not isinstance(out.get(table), list):
            continue
        before = [r for r in written.get(table) or () if isinstance(r, dict)]
        known = [(_stripped(table, _filled(table, r)), r) for r in before]
        rows = []
        for row in out[table]:
            if isinstance(row, dict):
                row = _stripped(table, row)
                row = next((copy.deepcopy(own) for short, own in known if short == row), row)
            rows.append(row)
        out[table] = rows
    return out


class ScenesField(QPushButton):
    """Which scenes, ticked in a menu; none: all of them."""

    changed = Signal()

    def __init__(self, pairs, chosen):
        super().__init__()
        self.chosen = [str(c) for c in chosen]
        menu = QMenu(self)
        names = list(dict.fromkeys([name for name in pairs] + self.chosen))
        for name in names:
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name in self.chosen)
            action.toggled.connect(lambda on, n=name: self._toggle(n, on))
        self.setMenu(menu)
        self._show()

    def _toggle(self, name, on):
        self.chosen = [c for c in self.chosen if c != name] + ([name] if on else [])
        self._show()
        self.changed.emit()

    def _show(self):
        self.setText(", ".join(self.chosen) or translate("Every Scene"))


class _Range(QWidget):
    """The shortest and the longest of something."""

    changed = Signal()

    def __init__(self, value):
        super().__init__()
        numbers = value if isinstance(value, list) else [value]
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.boxes = []
        for number in (numbers[0] if numbers else 1.0, numbers[-1] if numbers else 4.0):
            box = PlainNumber()
            box.setRange(0.0, 600.0)
            box.setSingleStep(0.5)
            box.setValue(float(number))
            box.valueChanged.connect(lambda _v: self.changed.emit())
            if self.boxes:
                row.addWidget(QLabel("–"))
            row.addWidget(box)
            self.boxes.append(box)
        row.addStretch(1)

    def value(self):
        return [box.value() for box in self.boxes]


class FieldSettingsTree(SettingsTree):
    """``SettingsTree`` that knows the field section's tables (``tables`` is off for any other
    section, which it shows as it always did)."""

    def __init__(self, document, parent=None):
        super().__init__(document, parent)
        self.tables = False
        self.written = {}
        self._names = {}

    # -- in and out -------------------------------------------------------------------------------
    def load_section(self, section, data):
        self.tables = section == SECTION
        self.written = copy.deepcopy(data)
        self._names = {}
        self.load(with_defaults(data) if self.tables else data)

    def result(self):
        """The section as it is to be written."""
        return without_defaults(self.data, self.written) if self.tables else self.data

    # -- rows -------------------------------------------------------------------------------------
    def new_row(self, table):
        """A row to start from: whole, on the tiles whose Property says so if there are any."""
        row = copy.deepcopy(TABLES[table])
        tags = self._offer("tiles")
        if table == "currents":  # a river whose tiles say each its way comes first
            tags = (*river_names(tags), *tags)
        for guess in GUESSES.get(table, ()):
            found = next((t for t in tags if guess in t.lower()), None)
            if found is not None:
                row["tag"] = found
                break
        if table == "currents" and row["tag"] not in river_names(tags):
            row["way"] = "right"
        if table == "fishing":
            row[CATCHES] = [self.new_row(CATCHES)]
        if table == "rides":
            row["variable"] = "ride"
        if table == "repel":
            row["variable"] = "repel_steps"
        return row

    def add(self, table):
        """The Add menu: a new row at the end of ``table``, opened and picked."""
        rows = self.data.setdefault(table, [])
        rows.append(self.new_row(table))
        self._show_row((table, len(rows) - 1))

    def _show_row(self, path):
        self.rebuild()
        for depth in range(1, len(path) + 1):
            item = self.item_of(path[:depth])
            item.setExpanded(True)
        catches = self.item_of((*path, CATCHES))
        if catches is not None:  # what bites is the point of a fishing row: shown at once
            catches.setExpanded(True)
        self.setCurrentItem(item)
        self.scrollToItem(item, self.ScrollHint.PositionAtTop)
        self.edited.emit()

    def _add_row(self, path):
        table = path[-1] if path else ""
        if not self.tables or table not in TABLES:
            super()._add_row(path)
            return
        rows = self.get(path)
        rows.append(self.new_row(table))
        self._show_row((*path, len(rows) - 1))

    # -- how it reads -----------------------------------------------------------------------------
    def rebuild(self):
        super().rebuild()
        if not self.tables:
            return
        for path, item in self._items():
            table, key = table_of(path), path[-1]
            if key in TITLES and (len(path) == 1 or key == CATCHES):
                item.setText(0, translate(TITLES[key]))
                item.setToolTip(0, translate(HELP.get(key, "")))
            elif table is None:
                continue
            elif isinstance(key, int):
                if len(path) == (4 if table == CATCHES else 2):
                    item.setText(0, f"#{key + 1}  {self._row_name(table, self.get(path))}")
            elif key in TABLES[table]:
                label = LABELS_IN.get((table, key)) or LABELS.get(key, key)
                item.setText(0, translate(label))
                tip = HELP_IN.get((table, key)) or HELP.get(key, "")
                item.setToolTip(0, f"{translate(tip)}\n({key})" if tip else f"({key})")

    def _row_name(self, table, row):
        if not isinstance(row, dict):
            return str(row)
        if table == CATCHES:
            for key in ("encounter", "item", "program"):
                if row.get(key):
                    pairs = dict(self._offer(key))
                    return str(pairs.get(row[key], row[key]))
            return translate("Nothing Bites")
        item = str(row.get("item") or "")
        parts = [str(dict(self._offer("item")).get(item) or item), str(row.get("tag") or "")]
        if table == "rides":
            parts = [f"{row.get('variable')} = {row.get('value')}"]
        if table == "repel":
            parts = [str(row.get("variable") or "")]
        if row.get("way"):
            parts.append(translate(words(str(row["way"]))))
        return " · ".join(p for p in parts if p)

    def _set(self, path, value):
        super()._set(path, value)
        table = table_of(path) if self.tables else None
        if table is not None:  # the row's name follows what it holds
            at = path[: 4 if table == CATCHES else 2]
            item = self.item_of(at)
            if item is not None:
                item.setText(0, f"#{at[-1] + 1}  {self._row_name(table, self.get(at))}")

    # -- what is on offer -------------------------------------------------------------------------
    def _offer(self, kind):
        """The project's names of one kind, gathered once for each section shown."""
        if kind not in self._names:
            self._names[kind] = self._gather(kind)
        return self._names[kind]

    def _gather(self, kind):
        document = self.document
        project = getattr(document, "project", None)
        if kind == "tiles":
            return tile_properties(document)
        if kind == "states":
            return state_names(document, self.data)
        if kind == "sounds":
            return sound_pairs(document)
        if kind == "clips":
            return [(name, words(name)) for name in clip_names(document)]
        if project is None:
            return []
        if kind == "scenes":
            return [scene.name for scene in project.scenes()]
        if kind == "program":
            return [(key, words(key)) for key in project.event_programs.ids()]
        source = {"item": "items", "encounter": "encounters"}[kind]
        return [(c.value, c.label) for c in vocabulary_for(document).choices(source)]

    def _pick(self, value, pairs, store, *, none="None", free=True, new=None):
        combo = ValueCombo()
        combo.setEditable(free)
        combo.setProperty("i18n_choices", True)
        if new:
            combo.offer_new(f"New {words(new)}", f"new_{new}")
        combo.set_choices(pairs, none=none)
        combo.setCurrentText(str(value))
        combo.currentTextChanged.connect(lambda _t: store(combo.currentText().strip()))
        return combo

    def _field(self, key, value, path, parent_key):  # noqa: C901 - one branch per kind
        table = table_of(path) if self.tables else None
        inside = table is not None and len(path) == (5 if table == CATCHES else 3)
        if not inside or key not in TABLES[table]:
            return super()._field(key, value, path, parent_key)

        def store(new):
            self._set(path, new)

        if key in CHOICES:
            pairs, none = CHOICES[key]
            return self._pick(value, pairs, store, none=none, free=False)
        if key == "key":
            pairs = (*KEYS, *KEYS_MORE.get(table, ()))
            return self._pick(value, pairs, store, none=None)
        if key in ("tag", "unless_tag"):
            tags = self._offer("tiles")
            if table == "currents" and key == "tag":
                tags = (*river_names(tags), *tags)
            pairs = [(tag, tag) for tag in dict.fromkeys(tags)]
            return self._pick(value, pairs, store, none="Any Tile" if key == "tag" else "None")
        if key in SWITCHES or key in VARIABLES:
            names = self._offer("states")[0 if key in SWITCHES else 1]
            pairs = [(name, name) for name in names]
            new = "switch" if key in SWITCHES else "variable"
            return self._pick(value, pairs, store, new=new)
        if key in ("item", "encounter", "program", "leave_program", "wears_off"):
            kind = "program" if key in ("leave_program", "wears_off") else key
            return self._pick(value, self._offer(kind), store, free=False)
        if key == "clip":
            return self._pick(value, self._offer("clips"), store)
        if key == "bite_emote":
            pairs = [(name, words(name)) for name in self.data.get("emotes") or {}]
            return self._pick(value, pairs, store, none="Exclamation", free=False)
        if key in ("sound", "music") or key.endswith("_sound"):
            return self._pick(value, self._offer("sounds"), store)
        if key == "scenes" and isinstance(value, list):
            field = ScenesField(self._offer("scenes"), value)
            field.changed.connect(lambda: store(list(field.chosen)))
            return field
        if key == "wait" and isinstance(value, (list, int, float)):
            field = _Range(value)
            field.changed.connect(lambda: store(field.value()))
            return field
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if isinstance(TABLES[table][key], float) and number:
            box = PlainNumber()
            box.setRange(0.0, 1.0 if key == "bite_chance" else 100000.0)
            box.setSingleStep(0.1 if key in ("bite_chance", "react") else 1.0)
            box.setValue(float(value))
            box.valueChanged.connect(store)
            return box
        return super()._field(key, value, path, parent_key)


class AddRowButton(QPushButton):
    """ "Add": a menu of the field section's tables."""

    def __init__(self, tree):
        super().__init__("+ Add")
        menu = QMenu(self)
        for table, name in ADD:
            menu.addAction(name, lambda t=table: tree.add(t))
        self.setMenu(menu)


__all__ = ["AddRowButton", "FieldSettingsTree", "ScenesField", "with_defaults", "without_defaults"]
