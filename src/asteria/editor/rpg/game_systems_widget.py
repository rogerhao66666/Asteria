"""Form-based Qt editors for shops, quests, factions, achievements, equipment sets and capture
rules (CB10h).

Forms are generated from :data:`asteria.editor.rpg.game_systems_authoring.FORMS`
and edit canonical record data; every Apply goes through
:class:`GameSystemsAuthoringController`, the same API scripts use.
"""

from __future__ import annotations

import copy
import re
import weakref

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from asteria.editor.project.empty_state import ProjectEmptyState
from asteria.editor.records.form_chips import load_record_icon
from asteria.editor.records.form_controls import ColorButton, Picker
from asteria.editor.records.form_shapes import basic_first, entry_noun, singular
from asteria.editor.records.hub import free_id
from asteria.editor.records.sidebar import authoring_sidebar
from asteria.editor.records.vocabulary import (
    Choice,
    map_source,
    record_name,
    tag_label,
    vocabulary_for,
    words,
)
from asteria.editor.rpg.game_systems_authoring import (
    CHOICE_WORDS,
    FORMS,
    KINDS,
    GameSystemsAuthoringError,
    new_row,
)
from asteria.editor.ui.fit import fit_combo_to_items, swap_scroll_page
from asteria.editor.ui.i18n import translate
from asteria.editor.ui.responsive_form import ResponsiveForm, ResponsiveSplit
from asteria.rpg.menus.rules import pause_order

_BIG = 1_000_000_000


class _KeyValueTable(QWidget):
    """Two-column table with Add / Remove rows (``amounts`` and ``pairs`` fields)."""

    def __init__(self, headers, parent=None):
        super().__init__(parent)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(list(headers))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(90)
        self.table.setMaximumHeight(
            150
        )  # a few rows; more scroll inside the table, not the whole page
        add, remove = QPushButton("Add"), QPushButton("Remove")
        add.clicked.connect(lambda: self.add_row("", ""))
        remove.clicked.connect(self.remove_row)
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

    def add_row(self, a, b):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(str(a)))
        self.table.setItem(row, 1, QTableWidgetItem(str(b)))
        return row

    def remove_row(self):
        row = self.table.currentRow()
        if row < 0:
            row = self.table.rowCount() - 1
        if row >= 0:
            self.table.removeRow(row)

    def rows(self):
        out = []
        for row in range(self.table.rowCount()):
            a = self.table.item(row, 0)
            b = self.table.item(row, 1)
            out.append(((a.text() if a else "").strip(), (b.text() if b else "").strip()))
        return [r for r in out if r[0] or r[1]]


class _RefList(QListWidget):
    """Checkable list of references; keeps the authored order of checked entries. A choice is an
    id, or ``(id, name)``: the list shows the name and keeps the id."""

    def __init__(self, choices, parent=None):
        super().__init__(parent)
        pairs = [c if isinstance(c, tuple) else (c, c) for c in choices]
        self.choices = tuple(str(value) for value, _ in pairs)
        self.labels = {str(value): str(label) for value, label in pairs}
        self.setMinimumHeight(70)

    def set_values(self, values):
        self.clear()
        values = [str(v) for v in values]
        for choice in list(dict.fromkeys(values + list(self.choices))):
            item = QListWidgetItem(self.labels.get(choice, f"{choice} (missing)"))
            item.setData(Qt.UserRole, choice)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if choice in values else Qt.Unchecked)
            self.addItem(item)

    def _value(self, index):
        value = self.item(index).data(Qt.UserRole)
        return self.item(index).text() if value is None else str(value)

    def values(self):
        return [
            self._value(i) for i in range(self.count()) if self.item(i).checkState() == Qt.Checked
        ]

    def set_checked(self, value, checked=True):
        for i in range(self.count()):
            if self._value(i) == value:
                self.item(i).setCheckState(Qt.Checked if checked else Qt.Unchecked)
                return True
        return False


class _PauseOrder(QWidget):
    """The pause menu top to bottom (D97): every entry the game has, a tick to show it, dragged
    to its place. ``choices`` are ``(id, name, why_not)`` in the engine's order, ``why_not``
    saying what the game lacks for an entry it cannot show ("" when it can). The value is the
    order (empty while it is the engine's) and the hidden entries. ``compact``: the Game
    Systems sidebar's list (Pause Menu): short buttons, the reasons in tooltips, the list
    as tall as the sidebar."""

    edited = Signal()

    def __init__(self, choices, parent=None, *, compact=False):
        super().__init__(parent)
        self.compact = compact
        self.set_choices(choices)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setSpacing(1)
        self.list.itemChanged.connect(self._changed)
        self.list.model().rowsMoved.connect(self._changed)
        row = QHBoxLayout()  # above the list: in view however long the menu is
        self.show_all = QPushButton("Show All" if compact else "Show Every Entry")
        self.reset = QPushButton("Engine Order" if compact else "Back to the Engine's Order")
        self.show_all.setToolTip("Tick every entry.")
        self.reset.setToolTip("Put every entry back in the engine's order.")
        self.show_all.clicked.connect(self._show_every_entry)
        self.reset.clicked.connect(self._engine_order)
        row.addWidget(self.show_all)
        row.addWidget(self.reset)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(self.list)
        self._loading = False

    def set_choices(self, choices):
        self.choices = [tuple(c) for c in choices]
        self.engine = [c[0] for c in self.choices]

    def _changed(self, *_args):
        if not self._loading:
            self.edited.emit()

    def set_value(self, order, hidden):
        self._loading = True
        self.list.clear()
        names = {c[0]: c[1:] for c in self.choices}
        for entry in pause_order(order, self.engine):
            name, why_not = names[entry]
            item = QListWidgetItem(name)
            tip = []
            if why_not:  # the game has nothing it opens: it is not shown whatever the tick
                if not self.compact:
                    item.setText(f"{name}    ({translate('not in this game: needs {0}')})")
                    item.setText(item.text().format(translate(why_not)))
                item.setForeground(self.palette().placeholderText())
                tip.insert(0, translate("Shown once {0}.").format(translate(why_not)))
            item.setToolTip("\n".join(tip))
            item.setData(Qt.UserRole, entry)
            flags = item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled
            item.setFlags(flags & ~Qt.ItemIsDropEnabled)  # dropped between rows, not onto one
            item.setCheckState(Qt.Unchecked if entry in hidden else Qt.Checked)
            self.list.addItem(item)
        if not self.compact:  # every entry in view: the whole menu at a glance, no scrolling
            row = self.list.sizeHintForRow(0) + 2 * self.list.spacing() if self.list.count() else 0
            self.list.setFixedHeight(row * self.list.count() + 2 * self.list.frameWidth() + 4)
        self._loading = False

    def _entries(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def order(self):
        """The order, empty while it is the engine's (a page added later then finds its place
        as the engine places it)."""
        order = [item.data(Qt.UserRole) for item in self._entries()]
        return [] if order == self.engine else order

    def hidden(self):
        return [i.data(Qt.UserRole) for i in self._entries() if i.checkState() != Qt.Checked]

    def _engine_order(self):
        self.set_value((), self.hidden())
        self.edited.emit()

    def _show_every_entry(self):
        for item in self._entries():
            item.setCheckState(Qt.Checked)


# what stands beside a record with no picture of its own, in a list that has pictures
_NO_PICTURE = {"items": "item", "equipment": "armor"}


class _OptionalPoint(QWidget):
    """A place, or none: one switch, then its X and its Y side by side."""

    def __init__(self, toggle_label):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.check = QCheckBox(toggle_label)
        self.check.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        row.addWidget(self.check)
        self._written = None
        self.x, self.y = QSpinBox(), QSpinBox()
        for spin, prefix in ((self.x, "X  "), (self.y, "Y  ")):
            spin.setRange(-_BIG, _BIG)
            spin.setPrefix(prefix)
            spin.setFixedWidth(120)
            spin.setEnabled(False)
            self.check.toggled.connect(spin.setEnabled)
            row.addWidget(spin)
        row.addStretch(1)

    def set_value(self, value):
        self.check.setChecked(value is not None)
        x, y = value if value is not None else (0, 0)
        self.x.setValue(int(x))
        self.y.setValue(int(y))
        self._written = None if value is None else (x, y)

    def show_unset(self, place):
        """While the switch is off the boxes show ``place``, and it is where they start from."""
        for spin, number in zip((self.x, self.y), place or (0, 0), strict=True):
            spin.blockSignals(True)
            spin.setValue(int(number))
            spin.blockSignals(False)

    def value(self):
        if not self.check.isChecked():
            return None
        x, y = self.x.value(), self.y.value()
        written = self._written  # 64.5 stays 64.5 until the boxes change
        if written is not None and (int(written[0]), int(written[1])) == (x, y):
            return list(written)
        return [x, y]


class _TableField(QGroupBox):
    """Master–detail editor for a list of nested records."""

    changed = Signal()

    def __init__(self, label, fields, references, parent=None, *, icons=None):
        # untitled: its name is the form's caption above it, like every other field's
        super().__init__("", parent)
        self.label = label
        self.setProperty("untitled", True)
        self.fields = fields
        self.rows = []
        self._current = -1
        self.list = QListWidget()
        self.list.setMinimumHeight(90)
        self.list.currentRowChanged.connect(self._select)
        self.detail = RecordForm(
            fields, references, column_width=200, icons=icons
        )  # nested rows: narrower columns
        self.detail.setEnabled(False)
        self.detail.changed.connect(self._detail_changed)
        add, remove = QPushButton("+ Add"), QPushButton("Remove")
        add.clicked.connect(lambda: (self.add_row(), self.changed.emit()))
        remove.clicked.connect(lambda: (self.remove_row(), self.changed.emit()))
        up, down = QPushButton("↑"), QPushButton("↓")  # rows in order (D96: a page's blocks)
        up.setToolTip("Move Up")
        down.setToolTip("Move Down")
        up.clicked.connect(lambda: self.move_row(-1))
        down.clicked.connect(lambda: self.move_row(1))
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addWidget(up)
        buttons.addWidget(down)
        buttons.addStretch(1)
        rows = QWidget()
        column = QVBoxLayout(rows)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.list, 1)
        column.addLayout(buttons)
        layout = QVBoxLayout(self)
        # the row list sits beside the selected row's form when there is room
        self.split = ResponsiveSplit(rows, self.detail, side_by_side_at=520)
        layout.addWidget(self.split)

    def hasHeightForWidth(self):  # noqa: N802 - Qt API
        # the wrapping hints inside would give a height-for-width below what the rows need,
        # squeezing them; the box asks for its plain minimum height instead
        return False

    def _detail_changed(self):
        self._commit()
        self.changed.emit()

    def _label(self, row):
        """The row in words: a condition as "festival == true", a reference by its name
        (Healing Herb, not "Item: healing_herb"), else the first field's value."""
        if {"name", "operator", "value"} <= set(row):
            name = str(row.get("name") or "(no name yet)")
            return f"{row.get('source', '')} {name} {row.get('operator', '==')} {row['value']}"
        for name_key in ("display_name", "name", "label", "title"):  # a rarity: "Common"
            if any(f.key == name_key for f in self.fields) and str(row.get(name_key) or ""):
                return str(row[name_key])
        first = next((f for f in self.fields if f.kind != "row_id"), self.fields[0])
        value = row.get(first.key, "")
        if first.kind in ("ref", "optional_ref") and value:
            for choice in self.detail._reference_choices(first):
                if choice.value == str(value):
                    return choice.label
        if value in ("", None):
            return f"(new {first.label.lower()})"
        if first.kind == "text":  # a name the project gives it (a prize: Healing Herb)
            for choice in self.detail._text_choices(first.key):
                if choice.value == str(value):
                    return choice.label
            if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", str(value)):
                return words(value)
        if first.kind == "choice":  # a kind of thing (a menu block): in words, with its place
            text = translate(_choice_words(value, words, first.key))
            second = self.fields[1] if len(self.fields) > 1 else None
            if second is not None and second.kind == "choice" and row.get(second.key):
                text += f"  ·  {translate(_choice_words(row[second.key], words, second.key))}"
            return text
        return str(value)

    def _commit(self):
        if 0 <= self._current < len(self.rows):
            # the form's fields over the row: what it does not show (a prize's id) is kept
            self.rows[self._current] = {**self.rows[self._current], **self.detail.data()}
            item = self.list.item(self._current)
            if item is not None:
                item.setText(self._label(self.rows[self._current]))

    def _select(self, row):
        self._commit()
        self._current = row
        if 0 <= row < len(self.rows):
            self.detail.set_data(self.rows[row])
            self.detail.setEnabled(True)
        else:
            self.detail.setEnabled(False)

    def set_rows(self, rows):
        self._current = -1
        self.rows = [copy.deepcopy(r) for r in rows]
        self.list.blockSignals(True)
        self.list.clear()
        for row in self.rows:
            self.list.addItem(self._label(row))
        self.list.blockSignals(False)
        self.detail.setEnabled(False)
        if self.rows:
            self.list.setCurrentRow(0)

    def add_row(self):
        self._commit()
        self.rows.append(_fresh_row(self.fields, self.rows))
        self.list.addItem(self._label(self.rows[-1]))
        self.list.setCurrentRow(len(self.rows) - 1)
        return self.detail

    def move_row(self, step):
        """Move the chosen row ``step`` places (-1 up, 1 down)."""
        self._commit()
        row = self.list.currentRow()
        to = row + step
        if not (0 <= row < len(self.rows) and 0 <= to < len(self.rows)):
            return
        self.rows[row], self.rows[to] = self.rows[to], self.rows[row]
        self.list.blockSignals(True)
        for index in (row, to):
            self.list.item(index).setText(self._label(self.rows[index]))
        self._current = to
        self.list.setCurrentRow(to)
        self.list.blockSignals(False)
        self.detail.set_data(self.rows[to])
        self.changed.emit()

    def remove_row(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.rows):
            self._current = -1
            del self.rows[row]
            self.list.takeItem(row)
            if self.rows:
                self.list.setCurrentRow(min(row, len(self.rows) - 1))
            else:
                self.detail.setEnabled(False)

    def values(self):
        self._commit()
        return [copy.deepcopy(r) for r in self.rows]


# text fields that name something in the project: the names offered (a "+" joins sources)
_TEXT_SOURCES = {
    "currency": "currencies",
    "currency_id": "currencies",
    "fee_currency": "currencies",
    "repair_currency": "currencies",
    "damage_resource": "resources",
    "resource": "resources",
    "check_stat": "stats",
    "lifesteal_stat": "stats",
    "stat": "stats",
    "sprite_sheet_asset_id": "assets:sprite_sheet",
    "battle_background": "assets:texture",
    "target": "enemies+items",
    "target_id": "items+equipment+actors",  # a gacha prize
    "target_key": "enemies",
}
_SWITCH_KEYS = (
    "enabled_switch", "visible_switch", "failure_switch", "success_switch", "required_switch",
    "switch", "unlock_switch",
)  # fmt: skip
_VALUE_KEYS = {  # a field offering the values another field uses
    "asset_id": "asset_id",  # a music track's audio
    "rarity": "rarity",  # a gacha prize's rarity: one of the banner's
    "pity_rarity": "rarity_id",
    "multi_guarantee": "rarity_id",
    "side": "side",
    "event": "event",
    "default_difficulty": "difficulty_id",
    "default_locale": "locale",
    "breeds_with_any": "breeding_groups",
}


def _fresh_row(fields, rows):
    """A new table row whose own ids (``row_id`` fields) differ from the other rows':
    "common", "common2"..."""
    row = new_row(fields)
    for f in fields:
        if f.kind == "row_id":
            taken = {str(r.get(f.key)) for r in rows}
            base = str(row.get(f.key) or f.key.removesuffix("_id")) or "row"
            key, n = base, 2
            while key in taken:
                key, n = f"{base}{n}", n + 1
            row[f.key] = key
    return row


class _RgbButton(ColorButton):
    """A colour kept as "r, g, b" text (``text`` / ``setText``), picked from the colour
    dialog; the button shows it."""

    def __init__(self):
        super().__init__("")

    def setText(self, text):  # noqa: N802 - the line edit's API
        parts = [p for p in str(text or "").replace(";", ",").split(",") if p.strip()]
        try:
            r, g, b = (max(0, min(255, int(float(p)))) for p in parts[:3])
        except ValueError:
            self.color = ""
        else:
            self.color = f"#{r:02x}{g:02x}{b:02x}"
        self._show()

    def text(self):
        if not self.color:
            return ""
        c = QColor(self.color)
        return f"{c.red()}, {c.green()}, {c.blue()}"

    def _show(self):
        """The swatch speaks; the numbers in its tooltip (setText here is the id's API)."""
        QPushButton.setText(self, "" if self.color else "None")
        self.setStyleSheet(f"QPushButton {{ background: {self.color}; }}" if self.color else "")
        self.setToolTip(self.text())


class _IdLine(QLabel):
    """A record's id, read only: "Internal ID: starfall  ⓘ" (why it stays fixed in the tip);
    ``text`` / ``setText`` are the id's, as the line edit it replaces."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet("color: #8b8e98; font-size: 11px;")  # record_form._small's look
        self.setToolTip(
            "Other records and saves refer to it by this, so it stays fixed. "
            "The name players see is set in the form."
        )
        self._id = ""

    def setText(self, text):  # noqa: N802 - the line edit's API
        self._id = str(text or "")
        super().setText(f"Internal ID: {self._id}  ⓘ" if self._id else "")

    def text(self):
        return self._id


class _TextPicker(Picker):
    """A text field as a drop-down of the project's names (any other text can be typed); the
    API of the line edit it replaces: ``text``, ``setText``, ``textEdited``."""

    textEdited = Signal(str)

    def __init__(self, choices):
        super().__init__(choices, "", allow_none=True)
        self.picked.connect(lambda: self.textEdited.emit(self.value()))

    def set_value(self, value):
        value = "" if value is None else str(value)
        if value not in self._values:  # a name typed by hand stays as it is
            name = value.rsplit("/", 1)[-1]
            if "/" in value and "." in name:  # a file path: its name, the path in the tip
                self.addItem(name, value)
                self.setItemData(self.count() - 1, value, Qt.ToolTipRole)
            elif re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", value):  # an id: in words
                self.addItem(words(value), value)
                self.setItemData(self.count() - 1, f"ID: {value}", Qt.ToolTipRole)
            else:
                self.addItem(value, value)
            self._values.append(value)
        self.setCurrentIndex(self._values.index(value))

    def text(self):
        return self.value()

    def setText(self, text):  # noqa: N802 - the line edit's API
        self.set_value(text)


def _choice_words(choice, words, key=""):
    """A fixed choice as players read it: "defeat_enemy" -> "Defeat Enemy" (or its words in
    ``CHOICE_WORDS`` for the field ``key``); operators and symbols stay as they are (==, <=)."""
    text = str(choice)
    if text in CHOICE_WORDS.get(key, {}):
        return CHOICE_WORDS[key][text]
    return words(text) if text[:1].isalpha() else text


class _Decimal(QDoubleSpinBox):
    """A number shown without trailing zeros (1, 0.25, 12.5 - not 1.000)."""

    def textFromValue(self, value):  # noqa: N802 - Qt API
        text = f"{value:.{self.decimals()}f}".rstrip("0").rstrip(".")
        return "0" if text in ("", "-0") else text


class _Group(QGroupBox):
    """A group of fields (named by the caption above it); sized by its plain minimum height
    (see ``_TableField``)."""

    def __init__(self, label="", parent=None):
        super().__init__("", parent)
        self.label = label
        self.setProperty("untitled", True)

    def hasHeightForWidth(self):  # noqa: N802 - Qt API
        return False


class _Ticks(QWidget):
    """A group of switches only (Base Stats: Actors, Enemies), as ticks in one row; it reads
    and writes like a group's form."""

    changed = Signal()

    def __init__(self, fields, parent=None):
        super().__init__(parent)
        self.form = self
        self.checks = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)
        for f in fields:
            check = QCheckBox(f.label)
            if f.help:
                check.setToolTip(f.help)
            check.toggled.connect(self.changed)
            self.checks[f.key] = check
            layout.addWidget(check)
        layout.addStretch(1)

    def set_data(self, data):
        for key, check in self.checks.items():
            with QSignalBlocker(check):
                check.setChecked(bool((data or {}).get(key, False)))

    def data(self):
        return {key: check.isChecked() for key, check in self.checks.items()}


_FLAT_KINDS = (
    "row_id",
    "rgb",
    "text",
    "int",
    "float",
    "bool",
    "choice",
    "ref",
    "optional_ref",
    "optional_int",
)


def _flat(fields):
    """A small table of plain fields (a condition, an objective; a price rule with its own
    conditions): each row is a card of its own instead of a list beside a form."""
    return len(fields) <= 6 and all(
        f.kind in _FLAT_KINDS or (f.kind == "table" and _flat(f.fields)) for f in fields
    )


class _InlineTable(QGroupBox):
    """Rows of a small table as cards, one under another: the row's fields side by side, ✕
    removes it, "+ Add" below the last. Same API as ``_TableField``."""

    changed = Signal()

    def __init__(self, label, fields, references, parent=None, *, icons=None):
        # untitled: its name is the form's caption above it, like every other field's
        super().__init__("", parent)
        self.label = label
        self.setProperty("untitled", True)
        self.fields, self.references, self.icons = fields, references, icons
        self.forms = []
        self.body = QVBoxLayout()
        self.body.setSpacing(6)
        self.empty = QLabel("None yet.")
        self.empty.setObjectName("FieldHint")
        add = QPushButton("+ Add")
        add.setObjectName("FormAddButton")
        add.clicked.connect(lambda: (self.add_row(), self.changed.emit()))
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 14, 10, 10)
        layout.addWidget(self.empty)
        layout.addLayout(self.body)
        layout.addLayout(buttons)

    def hasHeightForWidth(self):  # noqa: N802 - Qt API
        # the wrapping hints inside would give a height-for-width below what the rows need,
        # squeezing them; the box asks for its plain minimum height instead
        return False

    @property
    def rows(self):
        return [form.data() for form in self.forms]

    def _card(self, row):
        card = QFrame()
        card.setObjectName("FormCard")
        line = QHBoxLayout(card)
        line.setContentsMargins(8, 6, 6, 6)
        form = RecordForm(self.fields, self.references, column_width=150, icons=self.icons)
        form.set_data(row)
        form.changed.connect(self.changed.emit)
        remove = QToolButton()
        remove.setText("✕")
        remove.setToolTip("Remove this row")
        remove.clicked.connect(lambda: (self._remove(form), self.changed.emit()))
        line.addWidget(form, 1)
        line.addWidget(remove, 0, Qt.AlignTop)
        form.card = card
        return form

    def _remove(self, form):
        self.forms.remove(form)
        form.card.hide()
        form.card.deleteLater()
        self.empty.setVisible(not self.forms)

    def set_rows(self, rows):
        for form in self.forms:
            form.card.hide()
            form.card.deleteLater()
        self.forms = []
        for row in rows:
            self._append(copy.deepcopy(row))

    def _append(self, row):
        form = self._card(row)
        self.forms.append(form)
        self.body.addWidget(form.card)
        self.empty.setVisible(False)
        return form

    def add_row(self):
        return self._append(_fresh_row(self.fields, self.rows))

    def remove_row(self):
        if self.forms:
            self._remove(self.forms[-1])

    def values(self):
        return [copy.deepcopy(form.data()) for form in self.forms]


_ICON_TABLES = {}  # id of an icon list -> {icon id: picture}


class _LazyIconCombo(QComboBox):
    """Fills its owner's whole icon list when opened or searched."""

    def __init__(self, owner):
        super().__init__()
        # a weak reference: the picker holds this list, and PySide6 6.12 segfaults collecting
        # a cycle between a widget and the widget it sits in
        self._owner = weakref.ref(owner)

    def showPopup(self):  # noqa: N802 - Qt API
        self._owner()._fill_all()
        super().showPopup()

    def findData(self, *args, **kwargs):  # noqa: N802 - Qt API
        self._owner()._fill_all()
        return super().findData(*args, **kwargs)


class _IconPicker(QWidget):
    """An icon field, chosen as a character's picture is: the icon in a framed square and its
    name; a double-click on the square opens the icons as a grid of pictures (IconPickerDialog:
    by where they come from, a filter, Browse… for a picture file of one's own). The list
    behind it (``combo``, hidden) holds the value; the tooltip has the whole id."""

    changed = Signal()

    def __init__(self, library, parent=None):
        from asteria.editor.records.sprite_sheet_picker import PictureBox

        super().__init__(parent)
        self.library = library
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.preview = PictureBox()
        self.preview.setObjectName("IconPreview")  # a framed square (theme)
        self.preview.setFixedSize(36, 36)
        self.preview.setToolTip("Double-click to choose an icon")
        self.preview.doubleClicked.connect(self.choose)
        self.name = QLabel()
        self.name.setObjectName("IconName")
        self.combo = _LazyIconCombo(self)
        self.combo.hide()  # the value and the icons' list; the dialog is what shows them
        self._filled = False  # the whole list is added when it is first opened
        row.addWidget(self.preview, 0, Qt.AlignVCenter)
        row.addWidget(self.name, 1)
        self._fill()
        self.combo.currentIndexChanged.connect(self._shown)

    TITLE = "Choose an Icon"

    def choose(self):
        """The picture dialog; the chosen picture becomes the field's (None empties it)."""
        from asteria.editor.records.icon_picker import pick_icon

        chosen = pick_icon(self.library, self, current=self.text(), title=self.TITLE)
        if chosen is not None and chosen != self.text():
            if chosen:
                self._fill()  # a picture brought in by Browse… joins the list
            self.setText(chosen)

    def _show_name(self):
        from asteria.editor.records.icon_picker import icon_name

        namer = self.library.name_of if self.library is not None else icon_name
        self.name.setText(namer(self.text()) if self.text() else "None")
        self.name.setToolTip(self.text())

    @staticmethod
    def _label(icon_id):
        if not icon_id:
            return "(none)"
        # "icon.alchemy_salt" shows as "alchemy_salt": the list is all icons already
        return icon_id.rsplit("/", 1)[-1].removeprefix("icon.")

    def _add(self, icon_id, icon=None):
        if icon is not None:
            self.combo.addItem(icon, self._label(icon_id), icon_id)
        else:
            self.combo.addItem(self._label(icon_id), icon_id)
        self.combo.setItemData(self.combo.count() - 1, icon_id, Qt.ToolTipRole)

    def _fill(self):
        """The list: the current icon only until it is opened (a skill tree's form has a
        picker per node; filling each with every icon took seconds)."""
        current = self.text() if self.combo.count() else ""
        self.combo.blockSignals(True)
        self.combo.clear()
        self._add("")
        if self._filled and self.library is not None:
            for icon_id, icon in self.library.choices():
                self._add(icon_id, icon)
        self.combo.blockSignals(False)
        if current:
            self.setText(current)

    def _fill_all(self):
        if self._filled:
            return
        self._filled = True
        self._fill()

    def _icon_of(self, icon_id):
        if self.library is None or not icon_id:
            return None
        choices = self.library.choices()
        table = _ICON_TABLES.get(id(choices))
        if table is None:
            _ICON_TABLES.clear()  # one list at a time: the newest
            table = _ICON_TABLES[id(choices)] = dict(choices)
        icon = table.get(icon_id)
        if icon is None:  # a picture file outside the icon folders (playable_assets/…)
            from PySide6.QtGui import QIcon

            from asteria.editor.assets.image_tools import icon_pixmap

            pixmap = icon_pixmap(getattr(self.library, "document", None), icon_id, 64)
            icon = None if pixmap is None else QIcon(pixmap)
        return icon

    def _shown(self, *_):
        icon = self.combo.itemIcon(self.combo.currentIndex())
        if icon is not None and not icon.isNull():
            side = min(self.preview.width(), self.preview.height()) - 8  # inside its frame
            self.preview.setPixmap(icon.pixmap(side, side))
        else:
            self.preview.setPixmap(None)  # the frame says there is no picture yet
        self._show_name()
        self.changed.emit()

    def text(self):
        return str(self.combo.currentData() or "")

    def setText(self, value):  # noqa: N802 - Qt-style
        value = str(value or "").strip()
        index = QComboBox.findData(self.combo, value)  # the plain search: no full fill
        if index < 0:  # not listed yet (or hand-written data): added with its picture
            self._add(value, self._icon_of(value))
            index = self.combo.count() - 1
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        self._shown()


NAME_FIELD_KEYS = ("name", "display_name", "title", "label")
HEADER_EXTRAS = ("short_name", "icon_id")  # beside the name, as in Game Data's header


def _header_keys(fields):
    """The fields of a record's header card: its id, its name (with its short name and its
    icon)."""
    keys = [f.key for f in fields[:1] if f.kind == "id"]
    names = [f.key for f in fields if f.kind == "text" and f.key in NAME_FIELD_KEYS]
    if names:
        keys.append(names[0])
        keys.extend(f.key for f in fields if f.key in HEADER_EXTRAS and not f.when)
    return tuple(keys)


class _Card(QFrame):
    """A form card as tall as its fields need at its width: a list that fills in after the
    card was first laid out (a record's tags) is never squeezed under the next field."""

    def _needed(self, size):
        layout = self.layout()
        if layout is not None and self.width() > 0 and layout.hasHeightForWidth():
            size.setHeight(max(size.height(), layout.heightForWidth(self.width())))
        return size

    def minimumSizeHint(self):  # noqa: N802 - Qt API
        return self._needed(super().minimumSizeHint())

    def sizeHint(self):  # noqa: N802 - Qt API
        return self._needed(super().sizeHint())


def _form_card(name, body):
    """``body`` in a card styled as record_form's (FormHeader, FormSection)."""
    card = _Card()
    card.setObjectName(name)
    column = QVBoxLayout(card)
    column.setContentsMargins(12, 10, 12, 10)
    column.addWidget(body)
    return card


class RecordForm(QWidget):
    """Widgets for one record described by a tuple of FormField specs."""

    changed = Signal()

    def __init__(
        self,
        fields,
        references,
        parent=None,
        *,
        column_width=250,
        icons=None,
        document=None,
        cards=False,
    ):
        super().__init__(parent)
        self.document = document  # whose project fills key drop-downs (currencies, stats)
        self.icons = icons  # an ``IconLibrary`` for icon fields (None: a plain editable list)
        self.column_width = column_width
        self.fields = tuple(fields)
        self.references = references
        self.widgets = {}
        self._original = {}
        self._loading = False  # set_data fills the widgets: no change to report
        # fields flow into as many columns as the width allows; groups and tables span the full
        # width
        self.grid = ResponsiveForm(self, column_width=self.column_width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        # ``cards``: a page's own form, laid out as Game Data's (record_form): its id and name
        # in the header card, the other fields in a card below
        self.head_grid = None
        head_keys = _header_keys(self.fields) if cards else ()
        if len(head_keys) < 2:  # no name: no header card (the id is never shown)
            head_keys = ()
        if head_keys or cards:
            if head_keys:
                self.head_grid = ResponsiveForm(self, column_width=self.column_width)
                outer.addWidget(_form_card("FormHeader", self.head_grid))
                outer.addSpacing(10)
            outer.addWidget(_form_card("FormSection", self.grid))
            outer.addStretch(1)
        else:
            outer.addWidget(self.grid)
        self._rows = {}  # field key -> its row in the grid (shown or hidden by ``when``)
        self._grids = {}  # field key -> the grid holding its row
        for f in self.fields:
            widget = self._build(f)
            self._watch(f, widget)
            self.widgets[f.key] = widget
        aside = self.widgets.get("description_shown")  # Players See It: by the description
        if aside is not None:
            aside.setText(next(f.label for f in self.fields if f.key == "description_shown"))
            aside.setToolTip(next(f.help for f in self.fields if f.key == "description_shown"))
        for f in self.fields:
            widget = self.widgets[f.key]
            if f.key == "description_shown":
                continue
            grid = self.head_grid if f.key in head_keys else self.grid
            self._grids[f.key] = grid
            is_name = f.key in head_keys and f.kind == "text" and f.key in NAME_FIELD_KEYS
            if is_name:
                widget.setObjectName("FormName")  # the record's name, large as in Game Data
            if f.kind in ("row_id", "id"):
                continue  # not in the layout: kept, never shown (the list row's tip has it)
            elif f.kind in ("group", "table", "translations"):  # a caption, the box below it
                self._rows[f.key] = grid.add_row(f.label, widget, span=True, help_text=f.help)
            elif is_name:  # the name across the header, from its left edge (Game Data's)
                self._rows[f.key] = grid.add_row(f.label, widget, span=True, help_text=f.help)
            else:
                self._rows[f.key] = grid.add_row(
                    f.label,
                    widget,
                    help_text=f.help,
                    aside=aside if f.key == "description" else None,
                    # tables and long text (a translation, a description) take a whole row
                    span=f.kind
                    in (
                        "amounts",
                        "pairs",
                        "ref_list",
                        "string_list",
                        "multiline",
                        "info",
                        "optional_point",
                    )
                    or f.kind == "formula"
                    or f.kind == "pause_order"
                    or f.key in ("text", "description", "message", "detail"),
                )

        for key in {f.when[0] for f in self.fields if f.when}:
            control = self.widgets.get(key)
            if isinstance(control, QComboBox):
                control.currentIndexChanged.connect(self._show_when)
        self._show_when()
        for f in self.fields:
            if f.kind == "row_pick":
                table = self.widgets[f.source]
                table.changed.connect(lambda field=f: self._fill_row_pick(field))
                self._fill_row_pick(f)

    def _fill_row_pick(self, f):
        """The rows of the table ``f.source`` as a drop-down, kept on the row it was on; with one
        row or none there is nothing to choose, and it takes no room."""
        box = self.widgets[f.key]
        table_field = next(x for x in self.fields if x.key == f.source)
        first = table_field.fields[0]
        names = {c.value: c.label for c in self._reference_choices(first)}
        rows = self.widgets[f.source].values()
        current = box.currentData() or 0
        with QSignalBlocker(box):
            box.clear()
            for number, row in enumerate(rows, 1):
                value = str(row.get(first.key, ""))
                name = str(row.get("nickname") or "") or names.get(value, value)
                box.addItem(f"{number}. {name}", number)
            at = box.findData(current)
            box.setCurrentIndex(at if at >= 0 else 0)
        self._grids[f.key].set_shown(self._rows[f.key], len(rows) > 1)

    def _record_icon(self, icon_id):
        """The picture of a record on this form's lists, cached."""

        cache = self.__dict__.setdefault("_record_icons", {})
        if icon_id not in cache:
            cache[icon_id] = load_record_icon(self.document, icon_id)
        return cache[icon_id]

    def _show_when(self, *_args):
        """Show only the fields whose ``when`` the record's values meet (D96: a menu block
        shows the settings of its own kind)."""
        for f in self.fields:
            if not f.when:
                continue
            key, values = f.when
            control = self.widgets.get(key)
            value = control.currentData() if isinstance(control, QComboBox) else None
            self._grids[f.key].set_shown(self._rows[f.key], value in values)

    def _edited(self, *_args):
        if not self._loading:
            self.changed.emit()

    def _watch(self, f, widget):
        """Every edit of the field is reported (the page applies it on its own)."""
        signals = {
            "text": "textEdited",
            "multiline": "textChanged",
            "int": "valueChanged",
            "float": "valueChanged",
            "bool": "toggled",
            "choice": "currentIndexChanged",
            "ref": "currentIndexChanged",
            "optional_ref": "currentIndexChanged",
            "icon": "changed",
            "ref_list": "edited",
            "pause_order": "edited",
            "string_list": "edited",
            "amounts": "edited",
            "group": None,
            "table": "changed",
            "translations": "changed",
            "formula": "edited",
            "rgb": "edited",
            "row_pick": "currentIndexChanged",
        }
        if f.kind == "optional_int":
            widget.check.toggled.connect(self._edited)
            widget.spin.valueChanged.connect(self._edited)
        elif f.kind == "optional_point":
            widget.check.toggled.connect(self._edited)
            widget.x.valueChanged.connect(self._edited)
            widget.y.valueChanged.connect(self._edited)
        elif f.kind == "pairs":
            widget.table.itemChanged.connect(self._edited)
        elif f.kind == "group":
            widget.form.changed.connect(self._edited)
        elif signals.get(f.kind):
            getattr(widget, signals[f.kind]).connect(self._edited)
        if isinstance(widget, (QSpinBox, QDoubleSpinBox, QComboBox)):
            from asteria.editor.records.form_controls import wheel_guard

            wheel_guard(widget)  # scrolling the page leaves values alone

    def _vocabulary(self):
        document = self.document or getattr(self.icons, "document", None)
        return vocabulary_for(document)

    def _noun(self, f):
        """What one entry of a list field is, for its "+ Add …" button: from what it refers to
        (an item, a stat, a quest), else from the field's own name."""

        if "price" in f.key or "currenc" in f.key:
            return "currency"
        source = getattr(f, "source", None) or map_source(f.key) or ""
        nouns = {"items": "item", "stats": "stat", "resources": "resource", "quests": "quest",
                 "abilities": "skill", "equipment": "equipment", "enemies": "enemy",
                 "factions": "faction", "states": "state", "classes": "job",
                 "actors": "character", "currencies": "currency"}  # fmt: skip
        nouns.update({"progression_tracks": "track", "carry_parts": "carry-over"})
        nouns.update({"stat_columns": "column", "passives": "passive", "scenes": "map"})
        if source in nouns:
            return nouns[source]
        by_key = {"bonuses": "stat", "growth": "stat", "stat_growth": "stat", "stats": "stat",
                  "terms": "stat", "resource_growth": "resource", "resources": "resource",
                  "capacity_by_level": "level", "thresholds": "level",
                  "shared_gauges": "gauge", "required_capabilities": "capability",
                  "gene_terms": "gene"}  # fmt: skip
        if f.key in by_key:
            return by_key[f.key]
        word = f.label.split("(")[0].strip().split(" ")[-1].lower()
        if not word.isalpha():  # "Gene ×": the label ends in a symbol, the key says it
            return entry_noun(f.key)
        return singular(word)

    def _text_choices(self, key):
        """A text field that names something in the project (a currency, a stat, an enemy, a
        switch...) offers those names; anything else can still be typed."""

        vocabulary = self._vocabulary()
        if vocabulary.project is None:
            return []
        source = _TEXT_SOURCES.get(key)
        if source is not None:
            out = []
            for part in source.split("+"):
                out.extend(vocabulary.choices(part))
            return out
        if key in _SWITCH_KEYS:
            used = set()
            for other in _SWITCH_KEYS:
                used.update(vocabulary.values_for(other))
            return [Choice(v, words(v)) for v in sorted(used)]
        if key.endswith("visual_profile_id"):  # a fighter's look, by its name
            return vocabulary.choices("presentation:combatant_visuals")
        if key.endswith("_tag"):  # one property, in words
            names = vocabulary.names()
            return [Choice(t, tag_label(t, names)) for t in vocabulary.tags()]
        if key in _VALUE_KEYS:
            values = vocabulary.values_for(_VALUE_KEYS[key])
            return [Choice(v, words(v)) for v in values]
        audio = ("_sound", "music")
        if key.endswith(audio):  # a sound or a track: every one the project's fields use
            vocabulary.values_for(key)  # the project's values, gathered once
            used = set()
            for other, found in (vocabulary._values or {}).items():
                if str(other).endswith(audio) or str(other) == "asset_id" and key == "music":
                    used.update(found)
            return [Choice(v, words(v.rsplit("/", 1)[-1])) for v in sorted(used) if v]
        return []

    def _grid_choices(self, f):
        """``(value, words, icon or None)`` a grid table's drop-down offers for field ``f``."""
        if f.kind == "choice":
            return [(c, _choice_words(c, words, f.key), None) for c in f.choices]
        document = self.document or getattr(self.icons, "document", None)
        return [
            (c.value, c.label, load_record_icon(document, c.icon) if c.icon else None)
            for c in self._reference_choices(f)
        ]

    def _reference_choices(self, f):
        vocabulary = self._vocabulary()
        known = ("items", "actors", "enemies", "equipment", "classes", "abilities", "states",
                 "attachments", "passives", "encounters")  # fmt: skip
        if f.source in known and vocabulary.project is not None:
            return list(vocabulary.choices(f.source))  # names and icons
        if f.source == "goods" and vocabulary.project is not None:  # a shop's wares (D61)
            return [*vocabulary.choices("items"), *vocabulary.choices("equipment")]
        if f.source:
            out = []
            database = getattr(vocabulary.project, "rpg_database", None)
            for entry in self.references(f.source):
                value, label = entry if isinstance(entry, tuple) else (entry, None)
                if label is None:  # a bare id: the record's own name, else the id in words
                    label = record_name(database, f.source, value)
                out.append(Choice(str(value), str(label)))
            return out
        kind = map_source(f.key)
        choices = list(self._vocabulary().choices(kind)) if kind else []
        if f.pools_key or f.with_pools:  # HP, MP and the like are stats on the form
            special = self._special_resources()
            pools = basic_first(self._vocabulary().choices("resources"))
            shown = [c for c in pools if c.value not in special]
            held = {c.value for c in shown}
            return [*shown, *(c for c in choices if c.value not in held)]
        if any(other.pools_key == f.key for other in self.fields):
            return [c for c in choices if c.value in self._special_resources()]
        return choices

    def _special_resources(self):
        """The resources that are a mechanic of their own: those with a Battle Resources rule."""
        database = getattr(self._vocabulary().project, "rpg_database", None)
        return set(getattr(database, "battle_resources", ()) or ())

    def _fill_joined(self, stats_field, data):
        """HP, MP and the like shown among the stats, only the mechanics under Resources."""
        stats, pools = self.widgets[stats_field.key], self.widgets[stats_field.pools_key]
        special = self._special_resources()
        for field, table in ((stats_field, stats), (self._field(stats_field.pools_key), pools)):
            table.choices = tuple(self._reference_choices(field))
            table._labels = {c.value: c.label for c in table.choices}
        held = {str(k): float(v) for k, v in dict(data.get(stats_field.pools_key) or {}).items()}
        pools.values = {k: v for k, v in held.items() if k in special}
        stats.values = {**{k: v for k, v in held.items() if k not in special}, **stats.values}
        stats._build()
        pools._build()

    def _joined_data(self, stats_field, out):
        """Each number of the joined tables back where the engine keeps it; one the record held
        as both a stat and a resource stays both, its stat being the number shown."""
        key = stats_field.pools_key
        held_stats = dict(self._original.get(stats_field.key) or {})
        held_pools = dict(self._original.get(key) or {})
        pool_ids = {c.value for c in self._vocabulary().choices("resources")}
        stats, pools = {}, {k: float(v) for k, v in self.widgets[key].values.items()}
        for name, amount in self.widgets[stats_field.key].values.items():
            if name in held_stats:
                stats[name] = float(amount)
                if name in held_pools and name not in pools:
                    pools[name] = float(held_pools[name])
            elif name in held_pools or name in pool_ids:
                pools[name] = float(amount)
            else:
                stats[name] = float(amount)
        out[stats_field.key], out[key] = stats, pools

    def _field(self, key):
        return next(f for f in self.fields if f.key == key)

    def _build(self, f):
        if f.kind == "info":  # worked out by the controller: read, never edited (D91, D108)
            from asteria.editor.rpg.usage_panel import UsagePanel

            return UsagePanel()
        if f.kind == "id":  # the record's id: kept with the form, not shown
            widget = _IdLine()
            widget.hide()
            return widget
        if f.kind == "rgb":  # a colour, picked: its swatch on the button
            return _RgbButton()
        if f.kind == "row_id":  # a table row's own id: kept, made, not shown
            widget = _IdLine()
            widget.hide()
            return widget
        if f.kind == "formula":  # typed or built with buttons, the declared stats only (D94)
            from asteria.editor.records.formula_field import ALWAYS, OTHERS, FormulaField

            empty = ALWAYS if f.key == "condition" else OTHERS
            return FormulaField(f.choices, self._vocabulary(), empty=empty)
        if f.kind == "text":
            choices = self._text_choices(f.key)
            return _TextPicker(choices) if choices else QLineEdit()
        if f.kind == "multiline":
            widget = QPlainTextEdit()
            widget.setMaximumHeight(70)
            return widget
        if f.kind == "int":
            widget = QSpinBox()
            widget.setRange(-_BIG, _BIG)
            return widget
        if f.kind == "float":
            widget = _Decimal()
            widget.setRange(-_BIG, _BIG)
            widget.setDecimals(3)
            return widget
        if f.kind == "bool":
            return QCheckBox()
        if f.kind == "choice":
            widget = QComboBox()
            for choice in f.choices:  # in words; the value written is the item's data
                widget.addItem(_choice_words(choice, words, f.key), choice)
            return widget
        if f.kind in ("ref", "optional_ref"):
            widget = QComboBox()
            if f.kind == "optional_ref":
                widget.addItem(f.empty_label, "")
            for choice in self._reference_choices(f):  # the name shows; the id is the data
                widget.addItem(str(choice.label), str(choice.value))
            return widget
        if f.kind == "icon":
            return _IconPicker(self.icons)
        if f.kind == "optional_int":
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(12)  # the switch's text clear of the number box
            box.check = QCheckBox(f.toggle_label)
            # its whole text, always: squeezed, the text ran into the number box
            box.check.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            box.spin = QSpinBox()
            box.spin.setRange(0, _BIG)
            box.spin.setMinimumWidth(70)  # it narrows in a narrow column, not the gap
            box.check.toggled.connect(box.spin.setEnabled)
            row.addWidget(box.check)
            row.addWidget(box.spin, 1)
            return box
        if f.kind == "optional_point":
            return _OptionalPoint(f.toggle_label)
        if f.kind == "row_pick":
            return QComboBox()
        if f.kind == "pause_order":
            return _PauseOrder(self.references(f.source))
        if f.kind == "ref_list":
            from asteria.editor.records.form_chips import ChipList

            pictures = self._record_icon if self.document is not None else None
            return ChipList(
                (),
                self._reference_choices(f),
                icons=pictures,
                allow_new=False,
                noun=self._noun(f),
            )
        if f.kind == "string_list":
            from asteria.editor.records.form_chips import ChipList
            from asteria.editor.records.vocabulary import Choice, is_tag_field

            if f.choices:  # a closed set: picked in words, never typed
                pairs = [c if isinstance(c, tuple) else (c, words(c)) for c in f.choices]
                closed = [Choice(value, label) for value, label in pairs]
                return ChipList((), closed, allow_new=False, noun=self._noun(f))
            vocabulary = self._vocabulary()
            tags = vocabulary.tags() if is_tag_field(f.key) else ()
            names = vocabulary.names() if tags else {}
            namer = (lambda t, n=names: tag_label(t, n)) if tags else None
            choices = [Choice(t, tag_label(t, names)) for t in tags]
            if not choices:  # the words other records use here (a breeding group)
                choices = [Choice(v, words(v)) for v in vocabulary.values_for(f.key)]
            return ChipList((), choices, noun="tag" if tags else self._noun(f), namer=namer)
        if f.kind == "amounts":
            from asteria.editor.records.form_tables import AmountTable

            pictures = self._record_icon if self.document is not None else None
            return AmountTable(
                {},
                self._reference_choices(f),
                noun=self._noun(f),
                icons=pictures,
                no_picture=_NO_PICTURE.get(f.source, ""),
            )
        if f.kind == "pairs":
            return _KeyValueTable(("Threshold", "Name"))
        if f.kind == "group" and all(g.kind == "bool" for g in f.fields):
            return _Ticks(f.fields)
        if f.kind == "group":
            box = _Group(f.label)
            layout = QVBoxLayout(box)
            box.form = RecordForm(
                f.fields, self.references, icons=self.icons, document=self.document
            )
            layout.addWidget(box.form)
            return box
        if f.kind == "table":
            from asteria.editor.rpg.grid_table import GridTable, fits_grid

            if getattr(f, "grid", False) and fits_grid(f.fields):  # a line per row (D109)
                return GridTable(
                    f.label, f.fields, self._grid_choices, lambda rows: _fresh_row(f.fields, rows)
                )
            kind = _InlineTable if _flat(f.fields) else _TableField
            return kind(f.label, f.fields, self.references, icons=self.icons)
        if f.kind == "translations":
            from asteria.editor.project.translation_table import TranslationTable

            document = self.document or getattr(self.icons, "document", None)
            return TranslationTable(document)
        raise ValueError(f"unknown form field kind: {f.kind}")

    def set_data(self, data):
        self._loading = True
        try:
            self._fill(data)
        finally:
            self._loading = False
        self._show_when()

    def _fill(self, data):
        self._original = copy.deepcopy(data)
        self._fill_fields(data)
        for f in self.fields:
            if f.pools_key:
                self._fill_joined(f, data)

    def _fill_fields(self, data):
        for f in self.fields:
            widget, value = self.widgets[f.key], data.get(f.key, f.default)
            if f.kind == "info":  # a Usage card (D108), or nothing yet
                widget.set_usage(value)
            elif f.kind in ("id", "row_id", "rgb", "text", "icon", "formula"):
                widget.setText("" if value is None else str(value))
            elif f.kind == "multiline":
                widget.setPlainText(str(value or ""))
            elif f.kind == "int":
                widget.setValue(int(value or 0))
            elif f.kind == "float":
                widget.setValue(float(value or 0.0))
            elif f.kind == "bool":
                widget.setChecked(bool(value))
            elif f.kind == "choice":
                text = "" if value is None else str(value)
                if widget.findData(text) < 0:
                    widget.addItem(text, text)
                widget.setCurrentIndex(widget.findData(text))
            elif f.kind in ("ref", "optional_ref"):
                text = "" if value is None else str(value)
                if widget.findData(text) < 0:  # a reference that no longer exists stays visible
                    widget.addItem(f"{text} (missing)", text)
                widget.setCurrentIndex(widget.findData(text))
            elif f.kind == "optional_point":
                widget.set_value(value)
            elif f.kind == "row_pick":
                self._fill_row_pick(f)
                at = widget.findData(int(value or 0))
                widget.setCurrentIndex(at if at >= 0 else 0)
            elif f.kind == "optional_int":
                widget.check.setChecked(value is not None)
                widget.spin.setEnabled(value is not None)
                widget.spin.setValue(int(value or 0))
            elif f.kind in ("ref_list", "string_list"):
                widget.values = [str(v) for v in value or ()]
                widget._build()
            elif f.kind == "pause_order":
                widget.set_value(value or (), data.get(f.hidden_key) or ())
            elif f.kind == "amounts":
                widget.values = {str(k): float(v) for k, v in dict(value or {}).items()}
                widget._build()
            elif f.kind == "pairs":
                widget.table.setRowCount(0)
                for t, n in value or ():
                    widget.add_row(f"{float(t):g}", n)
            elif f.kind == "group":
                widget.form.set_data(value or {})
            elif f.kind == "table":
                widget.set_rows(value or ())
            elif f.kind == "translations":  # the locale picks the engine's translation to offer
                widget.set_rows(value or (), locale=data.get("locale", ""))

    def data(self):
        out = copy.deepcopy(self._original)
        for f in self.fields:
            widget = self.widgets[f.key]
            if f.kind == "info":
                out.pop(f.key, None)  # worked out, not data
            elif f.kind == "formula":
                if not widget.valid():  # shown under the field; the page says not applied
                    raise GameSystemsAuthoringError(f"{f.label}: {widget.problem()}")
                out[f.key] = widget.text()
            elif f.kind in ("id", "row_id", "rgb", "text", "icon"):
                out[f.key] = widget.text().strip()
            elif f.kind == "multiline":
                out[f.key] = widget.toPlainText()
            elif f.kind in ("int", "float"):
                out[f.key] = widget.value()
            elif f.kind == "bool":
                out[f.key] = widget.isChecked()
            elif f.kind == "choice":
                value = widget.currentData()
                out[f.key] = widget.currentText() if value is None else str(value)
            elif f.kind in ("ref", "optional_ref"):
                value = widget.currentData()
                out[f.key] = widget.currentText() if value is None else str(value)
            elif f.kind == "optional_int":
                out[f.key] = widget.spin.value() if widget.check.isChecked() else None
            elif f.kind == "optional_point":
                out[f.key] = widget.value()
            elif f.kind == "row_pick":
                out[f.key] = int(widget.currentData() or 0)
            elif f.kind in ("ref_list", "string_list"):
                out[f.key] = list(widget.values)
            elif f.kind == "pause_order":
                out[f.key] = widget.order()
                out[f.hidden_key] = widget.hidden()
            elif f.kind == "amounts":
                out[f.key] = {k: float(v) for k, v in widget.values.items()}
            elif f.kind == "pairs":
                out[f.key] = [[_number(t, n), n] for t, n in widget.rows()]
            elif f.kind == "group":
                out[f.key] = widget.form.data()
            elif f.kind in ("table", "translations"):
                out[f.key] = widget.values()
        for f in self.fields:
            if f.pools_key:
                self._joined_data(f, out)
        return out


def _number(text, label):
    try:
        return float(text)
    except ValueError:
        raise GameSystemsAuthoringError(f"{label}: '{text}' is not a number") from None


# the records the Pause Menu page edits together (D97): one entry of the kind list
PAUSE_MENU = "pause_menu"
MENU_KINDS = ("menu_rules", "menu_pages", "menu_entries")


class GameSystemsEditorWidget(QWidget):
    """Browse, create, duplicate, edit and delete game-system definitions. Pause Menu (D97)
    is one page for the menu's order, its pages and its event entries
    (``pause_menu_widget``)."""

    changed = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.kind_box = QComboBox()
        for kind in KINDS:
            if kind.kind_id == MENU_KINDS[0]:
                self.kind_box.addItem("Pause Menu", PAUSE_MENU)
            if kind.kind_id not in MENU_KINDS:
                self.kind_box.addItem(kind.label, kind.kind_id)
        self.kind_box.setProperty("decorate", True)  # kind icons (decor.py), as the hub combos
        fit_combo_to_items(self.kind_box)  # "Battle Extras (taunt, steal, TP...)" whole
        self.kind_box.currentIndexChanged.connect(self.refresh)
        self.browser = QListWidget()
        self.browser.setSelectionMode(QAbstractItemView.SingleSelection)
        self.browser.currentRowChanged.connect(self._selected)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setViewportMargins(0, 0, 10, 0)  # fields never touch the scroll bar
        self.form = None
        self._apply_timer = QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.setInterval(350)
        self._apply_timer.timeout.connect(self.auto_apply)
        self._unannounced = False
        self._editing = None
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.used_by = QLabel("")
        self.record_buttons = []  # not on the Pause Menu page: it adds and removes its own
        for label, slot in (
            ("New", self._new_clicked),  # at once: no dialog, so no "…"
            ("Duplicate", self._duplicate_clicked),
            ("Delete", self.delete_selected),
        ):
            button = QPushButton(label)
            button.clicked.connect(slot)
            self.record_buttons.append(button)
        from PySide6.QtWidgets import QStackedWidget

        from asteria.editor.rpg.pause_menu_widget import PauseMenuEditor

        self.pause = PauseMenuEditor(controller, self.scroll, self)
        self.pause.hide()  # its parts live in the sidebar and the page
        self.pause.changed.connect(self.changed)
        self.pause.report.connect(self._report)
        self.sidebar = QStackedWidget()
        self.sidebar.addWidget(self.browser)
        self.sidebar.addWidget(self.pause.side)
        # a gacha banner: draw 10,000 times and show the real spread (U5)
        self.simulate_button = QPushButton("Simulate 10,000 Pulls")
        self.simulate_button.clicked.connect(self.simulate_selected)
        self.simulation = QLabel("")
        self.simulation.setWordWrap(True)
        self.simulation.setTextInteractionFlags(Qt.TextSelectableByMouse)
        from asteria.editor.records.actions import record_action_bar

        buttons, _undo = record_action_bar(*self.record_buttons, extras=(self.simulate_button,))
        split = QSplitter()
        split.addWidget(authoring_sidebar("Game Systems", self.sidebar, header=self.kind_box))
        split.addWidget(self.scroll)
        split.setStretchFactor(1, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(split, 1)
        layout.addWidget(self.used_by)
        layout.addWidget(self.simulation)
        layout.addWidget(self.status)
        layout.addLayout(buttons)
        self.refresh()

    @property
    def kind_id(self):
        return self.kind_box.currentData()

    def simulate_selected(self, pulls=10000):
        """Draw ``pulls`` times from the chosen banner (seed 0) and show each rarity's share,
        the most common prizes and how often the pity and the multi-pull guarantee decided."""
        if self.kind_id != "gacha_banners" or self.selected_id is None:
            return None
        self.flush_edits()
        try:
            result = self.controller.simulate_gacha(self.selected_id, pulls)
        except (GameSystemsAuthoringError, KeyError, ValueError) as exc:
            self.simulation.setText(str(exc))
            return None
        banner = self.controller.database.gacha_banners[self.selected_id]
        total = max(1, result["pulls"])
        rate = translate("{name} {share} (rate {chance})")
        rarities = "   ".join(
            rate.format(
                name=r.display_name,
                share=f"{result['rarity'].get(r.rarity_id, 0) / total:.2%}",
                chance=f"{chance:.2%}",
            )
            for r, chance, _p in reversed(banner.rates())
        )
        top = sorted(result["prize"].items(), key=lambda kv: -kv[1])[:5]
        prizes = ", ".join(f"{k} {v}" for k, v in top)
        first = translate("{pulls} pulls (seed 0):  {rarities}")
        second = translate(
            "Pity decided {pity}, the multi-pull guarantee {guaranteed}; longest run without"
            " the top rarity: {dry}.  Most drawn: {prizes}"
        )
        self.simulation.setText(
            first.format(pulls=f"{result['pulls']:,}", rarities=rarities)
            + "\n"
            + second.format(
                pity=result["pity"],
                guaranteed=result["guaranteed"],
                dry=result["longest_dry"],
                prizes=prizes,
            )
        )
        return result

    @property
    def selected_id(self):
        item = self.browser.currentItem()
        return None if item is None else item.data(Qt.UserRole)

    def _record_name(self, key, names):
        """A record as the list shows it: its name, else what it is about (a capture rule by
        its enemy), else its id in words."""

        try:
            data = self.controller.form_data(self.kind_id, key, info=False)
        except (GameSystemsAuthoringError, KeyError, TypeError, ValueError):
            data = {}
        for field in ("display_name", "name", "label", "title"):
            if isinstance(data.get(field), str) and data[field].strip():
                return data[field]
        if "locale" in data:  # a language: its own name for itself, and its code
            entries = data.get("entries", ())
            own = next((e.get("text") for e in entries if e.get("key") == "language.name"), "")
            return f"{own}  ({key})" if own else str(key)
        return names.get(str(key)) or words(str(key).replace(".", " "))

    def set_kind(self, kind_id):
        """Show ``kind_id``'s page; a menu kind is the Pause Menu page (D97), and a kind the
        list does not have leaves the page as it is."""
        index = self.kind_box.findData(PAUSE_MENU if kind_id in MENU_KINDS else kind_id)
        if index >= 0:
            self.kind_box.setCurrentIndex(index)

    def show_record(self, kind_id, record_id):
        """Open ``kind_id``'s record ``record_id`` (a problem's jump): a menu record opens on
        its row of the Pause Menu (D97)."""
        if kind_id in MENU_KINDS:
            from asteria.rpg.menus.pages import BUILT_IN_PAGES, MENU_ENTRY, PAGE_ENTRY

            if kind_id == "menu_pages":
                row = record_id if record_id in BUILT_IN_PAGES else PAGE_ENTRY + record_id
            else:
                row = MENU_ENTRY + record_id if kind_id == "menu_entries" else None
            self.set_kind(PAUSE_MENU)
            self.pause.refresh(row)
            return row is None or self.pause.selected == row
        self.set_kind(kind_id)
        self.refresh(select=record_id)
        return self.selected_id == record_id

    def refresh(self, select=None):
        current = select or self.selected_id
        if self.controller.document.project is None:
            self.browser.clear()
            swap_scroll_page(
                self.scroll, ProjectEmptyState("Open a project to edit game systems and settings.")
            )
            self.form = None
            return
        self.flush_edits()
        if self.kind_id not in FORMS and self.kind_id != PAUSE_MENU:
            self.kind_box.setCurrentIndex(0)  # no kind chosen: the first (refreshes again)
            return
        pause = self.kind_id == PAUSE_MENU
        self.sidebar.setCurrentIndex(1 if pause else 0)
        for button in self.record_buttons:
            button.setVisible(not pause)
        if pause:
            self.form = None
            self.used_by.setText("")
            self.simulate_button.setVisible(False)
            self.simulation.setVisible(False)
            self.pause.refresh(select)
            return
        gacha = self.kind_id == "gacha_banners"
        self.simulate_button.setVisible(gacha)
        self.simulation.setVisible(gacha)
        if not gacha:
            self.simulation.setText("")
        self.form = RecordForm(
            FORMS[self.kind_id],
            self.controller.references,
            icons=self.controller.icon_library,
            document=self.controller.document,
            cards=True,
        )
        self.form.changed.connect(self._apply_timer.start)

        swap_scroll_page(self.scroll, self.form)
        self.browser.blockSignals(True)
        self.browser.clear()
        ids = self.controller.ids(self.kind_id)

        names = vocabulary_for(self.controller.document).names()
        for key in ids:  # the record's name; its id is the row's data
            item = QListWidgetItem(translate(self._record_name(key, names)))
            item.setData(Qt.UserRole, key)
            self.browser.addItem(item)
        self.browser.blockSignals(False)
        self.form.setEnabled(bool(ids))
        if ids:
            self.browser.setCurrentRow(ids.index(current) if current in ids else 0)
        else:
            self.used_by.setText("")

    def _selected(self, row):
        self.flush_edits()
        self.simulation.setText("")  # it was another banner's
        key = self.selected_id
        self._editing = key
        if key is None:
            return
        self.form.set_data(self.controller.form_data(self.kind_id, key))
        self.form.setEnabled(True)
        users = self.controller.where_used(self.kind_id, key)
        self.used_by.setText("Used by: " + ", ".join(users) if users else "")

    def _report(self, text, ok=True):
        self.status.setStyleSheet("" if ok else "color: #d9534f;")
        self.status.setText(text)

    def _attempt(self, action, message, select=None):
        try:
            action()
        except (GameSystemsAuthoringError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self._report(str(exc), ok=False)
            return False
        self._report(message)
        self.changed.emit()
        self.refresh(select)
        return True

    def auto_apply(self):
        """Apply the form to the record being edited without rebuilding the page."""
        key = self._editing
        if key is None or self.form is None:
            return False
        try:
            self.controller.edit(self.kind_id, key, self.form.data())
        except (GameSystemsAuthoringError, ValueError, TypeError, KeyError) as exc:
            self._report("⚠  Not applied: " + str(exc), ok=False)
            return False
        self._report("")
        self._unannounced = True
        return True

    def flush_edits(self):
        self.pause.flush()
        if self._apply_timer.isActive():
            self._apply_timer.stop()
            self.auto_apply()
        if self._unannounced:
            self._unannounced = False
            self.changed.emit()

    def hideEvent(self, event):  # noqa: N802 - Qt API
        self.flush_edits()
        super().hideEvent(event)

    def apply(self):
        self._apply_timer.stop()
        if self.kind_id == PAUSE_MENU:
            return self.pause.apply()
        key = self.selected_id
        if key is None:
            return False
        return self._attempt(
            lambda: self.controller.edit(self.kind_id, key, self.form.data()),
            f"Applied {key}",
            key,
        )

    def new_record(self, key):
        key = str(key).strip()
        return self._attempt(
            lambda: self.controller.create_new(self.kind_id, key), f"Created {key}", key
        )

    def duplicate_as(self, key):
        source = self.selected_id
        if source is None:
            return False
        key = str(key).strip()
        return self._attempt(
            lambda: self.controller.duplicate(self.kind_id, source, key),
            f"Duplicated as {key}",
            key,
        )

    def delete_selected(self):
        key = self.selected_id
        if key is None:
            return False
        return self._attempt(lambda: self.controller.delete(self.kind_id, key), f"Deleted {key}")

    def _new_clicked(self):
        """A new record at once: its id made for it (the name is set in the form); a capture
        rule belongs to an enemy, picked by name."""

        kind = self.kind_id
        if kind == "capture_rules":
            key = self._pick_enemy("New Capture Rule")
        else:
            key = free_id("", self.controller.ids(kind), "new")
        if key:
            self.new_record(key)

    def _pick_enemy(self, title):
        """An enemy without a capture rule, chosen by its name (None: cancelled or none)."""

        taken = set(self.controller.ids("capture_rules"))
        ids = [x for x in self.controller.references("enemies") if x not in taken]
        names = [record_name(self.controller.database, "enemies", x) for x in ids]
        if not ids:
            return None
        name, ok = QInputDialog.getItem(self, title, "Enemy:", names, 0, False)
        return ids[names.index(name)] if ok and name in names else None

    def _duplicate_clicked(self):
        """A copy at once, its id made from the original's (a capture rule: to another enemy,
        picked by name)."""
        if self.selected_id is None:
            return

        if self.kind_id == "capture_rules":
            key = self._pick_enemy("Copy to Enemy")
        else:
            key = free_id(self.selected_id, self.controller.ids(self.kind_id))
        if key:
            self.duplicate_as(key)
