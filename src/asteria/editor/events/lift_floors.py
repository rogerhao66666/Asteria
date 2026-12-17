"""The floors of a lift (world command ``LIFT``) as rows: the words on the button, the place one
comes out at (picked on that scene's map), the way one faces there, and the switches that open
and close it. ``LiftFloors`` is the field of ``WorldCommandForm``; ``LiftPlaceDialog`` the map."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from asteria.editor.combat.map_places_dialog import PlacesCanvas
from asteria.editor.events.field_names import WAYS, manifest_of, state_names
from asteria.editor.events.map_point_picker import _BLOCKED, find_player, spot_problem
from asteria.editor.records.vocabulary import vocabulary_for, words
from asteria.editor.scene.render import render_source_for_scene
from asteria.editor.ui.fit import ValueCombo
from asteria.editor.ui.i18n import translate


def scene_names(document):
    project = getattr(document, "project", None)
    if project is None:
        return []
    return [(c.value, c.label) for c in vocabulary_for(document).choices("scenes")]


def plain_number(value):
    value = float(value or 0)
    return int(value) if value.is_integer() else value


class LiftPlaceDialog(QDialog):
    """A scene and a place on its map. ``place()``: ``(scene id, x, y)``, or None for a floor
    without one."""

    def __init__(self, document, place=None, parent=None):
        super().__init__(parent)
        self.document = document
        self.setWindowTitle("Pick a Place on the Map")
        self.resize(880, 640)
        self._place = place
        self._none = False
        self._grid = (manifest_of(document).get("field") or {}).get("movement") == "grid"
        project = document.project
        start = place[0] if place else project.startup_scene_id
        self.scene_box = ValueCombo()
        self.scene_box.set_choices(scene_names(document))
        if start and project.scene(start) is not None:
            self.scene_box.setCurrentText(start)
        self.scene_box.currentIndexChanged.connect(lambda _i: self._show())
        self.no_place = QPushButton("No Place")
        self.no_place.setToolTip(
            "The floor only sets the lift's variable: for a cabin with a map of its own, whose "
            "door reads it."
        )
        self.no_place.clicked.connect(self._without)
        top = QHBoxLayout()
        top.addWidget(QLabel("Scene"))
        top.addWidget(self.scene_box, 1)
        top.addWidget(self.no_place)
        self.canvas = PlacesCanvas(document)
        self.canvas.setToolTip(
            "Click: the player comes out here.\nDrag: move the view.\n"
            "Pinch or Ctrl + scroll: zoom in and out."
        )
        self.canvas.picked.connect(self._clicked)
        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(f"color: {_BLOCKED};")
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        column = QVBoxLayout(self)
        column.addLayout(top)
        column.addWidget(self.canvas, 1)
        column.addWidget(self.warning)
        column.addWidget(self.buttons)
        self._show()

    @property
    def scene(self):
        return self.document.project.scene(self.scene_box.currentText())

    def place(self):
        return None if self._none else self._place

    def _without(self):
        self._none = True
        self.accept()

    def _clicked(self, x, y):
        source = render_source_for_scene(self.document, self.scene)
        if source is not None:  # the middle of the tile clicked
            wide, high = source.tilemap.tile_width, source.tilemap.tile_height
            x, y = (x // wide + 0.5) * wide, (y // high + 0.5) * high
        self._place = (self.scene.id, plain_number(x), plain_number(y))
        self._show()

    def _show(self):
        scene, problem = self.scene, ""
        self.canvas.show_scene(scene)
        here = self._place if self._place and scene and self._place[0] == scene.id else None
        if here is not None:
            player = find_player(self.document.project)
            at = float(here[1]), float(here[2])
            problem = spot_problem(self.document, scene, player, *at, cell=self._grid)
        spots = [(float(here[1]), float(here[2]))] if here else []
        self.canvas.show_places(spots, numbered=False, blocked=[0] if problem else [])
        self.warning.setText("⚠  " + translate(problem) if problem else "")
        self.warning.setVisible(bool(problem))
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(here is not None)


class _Floor(QFrame):
    """One floor's fields."""

    changed = Signal()
    moved = Signal(int)  # -1 up, 1 down, 0 removed

    def __init__(self, document, data, switches):
        super().__init__()
        self.document, self.data = document, dict(data)
        self.setObjectName("LiftFloor")
        self.setFrameShape(QFrame.StyledPanel)
        self.number = QLabel("1")
        self.label = QLineEdit(str(data.get("label", "")))
        self.label.setToolTip("What the choice says.")
        self.label.textEdited.connect(self._labelled)
        self.place = QPushButton()
        self.place.setToolTip("The scene and the place the player comes out at: click to pick.")
        self.place.clicked.connect(self._pick)
        self.facing = self._combo([(w, words(w)) for w in WAYS], "facing", none="As They Were")
        names = [(name, name) for name in switches]
        self.open_once = self._combo(names, "switch", none="Always", free=True)
        self.open_once.setToolTip("The switch that must be on for this floor to be offered.")
        self.closed_once = self._combo(names, "unless_switch", none="Never", free=True)
        self.closed_once.setToolTip("The switch that takes this floor off the list.")
        self.value = QLineEdit("" if data.get("value") is None else str(data["value"]))
        self.value.setToolTip(
            "What the lift's variable holds after this floor. Empty: its number on the list."
        )
        self.value.textEdited.connect(self._valued)
        grid = QGridLayout(self)
        grid.setContentsMargins(6, 4, 6, 4)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        grid.addWidget(self.number, 0, 0, 2, 1, Qt.AlignVCenter)
        fields = (
            (0, 1, "Label", self.label),
            (0, 3, "Comes Out At", self.place),
            (0, 5, "Facing", self.facing),
            (1, 1, "Open Once", self.open_once),
            (1, 3, "Closed Once", self.closed_once),
            (1, 5, "Remembered As", self.value),
        )
        for row, column, name, widget in fields:
            grid.addWidget(QLabel(name), row, column)
            grid.addWidget(widget, row, column + 1)
        for column, stretch in ((2, 2), (4, 3), (6, 2)):
            grid.setColumnStretch(column, stretch)
        self.up, self.down, self.remove = (QToolButton() for _ in range(3))
        for button, text, tip, way in (
            (self.up, "▲", "Move up", -1),
            (self.down, "▼", "Move down", 1),
            (self.remove, "✕", "Remove this floor", 0),
        ):
            button.setText(text)
            button.setToolTip(tip)
            button.clicked.connect(lambda _c=False, w=way: self.moved.emit(w))
        grid.addWidget(self.up, 0, 7)
        grid.addWidget(self.down, 1, 7)
        grid.addWidget(self.remove, 0, 8)
        self._show_place()

    def _combo(self, pairs, key, *, none, free=False):
        combo = ValueCombo()
        combo.setEditable(free)
        combo.setProperty("i18n_choices", True)
        if free:
            combo.offer_new("New Switch", "new_switch")
        combo.set_choices(pairs, none=none)
        if self.data.get(key):
            combo.setCurrentText(str(self.data[key]))

        def store(_text):
            self._set(key, combo.currentText().strip())

        combo.currentTextChanged.connect(store)
        return combo

    def _set(self, key, value):
        if value in ("", None):
            self.data.pop(key, None)
        else:
            self.data[key] = value
        self.changed.emit()

    def _labelled(self, text):
        self.data.pop("label_key", None)  # its translation was of the old words
        self._set("label", text)

    def _valued(self, text):
        text = text.strip()
        self._set("value", int(text) if text.lstrip("-").isdigit() else text)

    def _show_place(self):
        scene_id = str(self.data.get("scene_id") or "")
        if not scene_id:
            self.place.setText("Choose…")
            return
        name = dict(scene_names(self.document)).get(scene_id, scene_id)
        at = ", ".join(str(plain_number(self.data.get(axis))) for axis in ("x", "y"))
        self.place.setText(f"{name}  ({at})")

    def _pick(self):
        data = self.data
        held = None
        if data.get("scene_id"):
            held = (str(data["scene_id"]), data.get("x") or 0, data.get("y") or 0)
        dialog = LiftPlaceDialog(self.document, held, self)
        if dialog.exec():
            self.set_place(dialog.place())

    def set_place(self, place):
        for index, key in enumerate(("scene_id", "x", "y")):
            if place is None:
                self.data.pop(key, None)
            else:
                self.data[key] = place[index]
        self._show_place()
        self.changed.emit()


class LiftFloors(QWidget):
    """The list of floors, in the order the choice shows them."""

    changed = Signal()

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.rows = []
        self.switches = state_names(document)[0] if document is not None else ()
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(4)
        self.add = QPushButton("+ Add Floor")
        self.add.clicked.connect(lambda _c=False: self.add_floor())
        line = QHBoxLayout()
        line.addWidget(self.add)
        line.addStretch(1)
        self.column.addLayout(line)

    def _insert(self, data):
        row = _Floor(self.document, data, self.switches)
        row.changed.connect(self.changed)
        row.moved.connect(lambda way, r=row: self._moved(r, way))
        self.rows.append(row)
        self.column.insertWidget(len(self.rows) - 1, row)

    def _number(self):
        last = len(self.rows) - 1
        for index, row in enumerate(self.rows):
            row.number.setText(str(index + 1))
            row.up.setEnabled(index > 0)
            row.down.setEnabled(index < last)

    def add_floor(self, data=None):
        """One more floor, ready to use: named by its number."""
        if data is None:
            data = {"label": f"{len(self.rows) + 1}F"}
        self._insert(data)
        self._number()
        self.changed.emit()

    def _moved(self, row, way):
        at = self.rows.index(row)
        self.rows.pop(at)
        self.column.removeWidget(row)
        if way == 0:
            row.hide()
            row.deleteLater()
        else:
            self.rows.insert(at + way, row)
            self.column.insertWidget(at + way, row)
        self._number()
        self.changed.emit()

    def value(self):
        return [dict(row.data) for row in self.rows] or None

    def set_value(self, value):
        if not isinstance(value, (list, tuple)) or not all(isinstance(f, dict) for f in value):
            return False
        for row in self.rows:
            self.column.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []
        for data in value:
            self._insert(data)
        self._number()
        return True


__all__ = ["LiftFloors", "LiftPlaceDialog", "plain_number", "scene_names"]
