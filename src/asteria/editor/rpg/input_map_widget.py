"""Project input map editor (ENG-15): default bindings per action — keys and gamepad — with undo.

Players can rebind in the game (Settings → Controls); those overrides are
saved per player and laid over these project defaults.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from asteria.editor.records.form_controls import help_tip
from asteria.editor.records.hub import free_id
from asteria.editor.records.sidebar import authoring_sidebar
from asteria.editor.records.vocabulary import words as _words
from asteria.editor.ui.fit import WordCombo, fill_named, named_id
from asteria.editor.ui.responsive_form import FlowForm
from asteria.runtime.input_map import (
    DEVICES,
    InputActionMap,
    InputBinding,
    normalize_mouse_button,
)
from asteria.runtime.input_rebinding import describe_binding

_MAC_KEY_LABELS = {
    "escape": "⎋ esc",
    "backspace": "⌫ delete",
    "delete": "⌦ fwd del",
    "return": "↩ return",
    "enter": "↩ return",
    "tab": "⇥ tab",
    "space": "␣ space",
    "left shift": "⇧ shift",
    "right shift": "⇧ shift",
    "lshift": "⇧ shift",
    "rshift": "⇧ shift",
    "shift": "⇧ shift",
    "left ctrl": "⌃ control",
    "right ctrl": "⌃ control",
    "lctrl": "⌃ control",
    "rctrl": "⌃ control",
    "ctrl": "⌃ control",
    "control": "⌃ control",
    "left alt": "⌥ option",
    "right alt": "⌥ option",
    "lalt": "⌥ option",
    "ralt": "⌥ option",
    "alt": "⌥ option",
    "option": "⌥ option",
    "left meta": "⌘ command",
    "right meta": "⌘ command",
    "lmeta": "⌘ command",
    "rmeta": "⌘ command",
    "meta": "⌘ command",
    "super": "⌘ command",
    "gui": "⌘ command",
    "command": "⌘ command",
    "caps lock": "⇪ caps",
    "capslock": "⇪ caps",
    "up": "↑",
    "down": "↓",
    "left": "←",
    "right": "→",
}

_MOUSE_BUTTON_OPTIONS = (
    (1, "Left Click"),
    (2, "Middle Click"),
    (3, "Right Click"),
)
_MOUSE_CANCEL_OPTIONS = (
    (3, "Right Click"),
    (2, "Middle Click"),
    (1, "Left Click"),
    (0, "Off"),
)
_MOUSE_BUTTON_NAME_BY_NUM = {1: "left", 2: "middle", 3: "right"}
_MOUSE_BUTTON_LABEL_BY_NUM = {0: "Off", 1: "Left Click", 2: "Middle Click", 3: "Right Click"}

_BINDING_ROLE = Qt.UserRole + 42


def _normalize_key_code(code: str) -> str:
    return str(code or "").strip().lower()


def _mac_key_caption(code: str) -> str:
    norm = _normalize_key_code(code)
    if norm in _MAC_KEY_LABELS:
        return _MAC_KEY_LABELS[norm]
    return norm.upper() if len(norm) == 1 else str(code).title()


def _paint_keycap(
    painter: QPainter,
    rect: QRectF,
    label: str,
    *,
    active: bool = False,
    font_size: int = 10,
):
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    shadow = QRectF(rect.x(), rect.y() + 1.5, rect.width(), rect.height())
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#1e2d5a") if active else QColor("#12151c"))
    painter.drawRoundedRect(shadow, 5, 5)
    body = QRectF(rect.x(), rect.y(), rect.width(), max(4.0, rect.height() - 1.5))
    painter.setBrush(QColor("#4f7df3") if active else QColor("#2a2f3d"))
    painter.setPen(QPen(QColor("#8eb0ff") if active else QColor("#4a5166"), 1.0))
    painter.drawRoundedRect(body, 5, 5)
    font = QFont()
    font.setPointSize(font_size)
    font.setBold(active)
    painter.setFont(font)
    painter.setPen(QColor("#ffffff") if active else QColor("#e3e7f2"))
    painter.drawText(body, Qt.AlignCenter, label)
    painter.restore()


def _paint_mouse_icon(
    painter: QPainter,
    rect: QRectF,
    *,
    active: bool = False,
    parts: set[str] | None = None,
):
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    active_parts = parts or set()
    on = active or bool(active_parts)
    pen = QColor("#8eb0ff") if on else QColor("#8b93a8")
    fill = QColor("#262b38")
    hi = QColor("#4f7df3")
    cx = rect.center().x()
    cy = rect.center().y()
    w, h = min(rect.width() * 0.72, 18.0), min(rect.height() * 0.9, 24.0)
    body = QRectF(cx - w / 2, cy - h / 2, w, h)
    split_y = body.top() + h * 0.42
    painter.setBrush(fill)
    painter.setPen(QPen(pen, 1.2))
    painter.drawRoundedRect(body, w / 2, w / 2)
    # Highlight individual button regions when specified
    if "left" in active_parts:
        painter.setBrush(hi)
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(
            QRectF(body.left() + 1.2, body.top() + 1.2, w / 2 - 1.5, split_y - body.top() - 1.5),
            w / 3,
            w / 3,
        )
    if "right" in active_parts:
        painter.setBrush(hi)
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(
            QRectF(cx + 0.3, body.top() + 1.2, w / 2 - 1.5, split_y - body.top() - 1.5),
            w / 3,
            w / 3,
        )
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(pen, 1.2))
    painter.drawRoundedRect(body, w / 2, w / 2)
    painter.drawLine(body.left(), split_y, body.right(), split_y)
    painter.drawLine(cx, body.top(), cx, split_y)
    wheel_on = bool({"middle", "wheel_up", "wheel_down"} & active_parts)
    painter.setBrush(QColor("#ffffff") if wheel_on else pen)
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(QRectF(cx - 1.3, body.top() + 2.8, 2.6, 5.2), 1.2, 1.2)
    painter.restore()


def _paint_pad_icon(painter: QPainter, rect: QRectF, *, active: bool = False):
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QColor("#8eb0ff") if active else QColor("#9ca3b5")
    fill = QColor("#2b468f") if active else QColor("#262b38")
    cx, cy = rect.center().x(), rect.center().y()
    w, h = min(rect.width() * 0.9, 24.0), min(rect.height() * 0.65, 15.0)
    body = QRectF(cx - w / 2, cy - h / 2, w, h)
    painter.setBrush(fill)
    painter.setPen(QPen(pen, 1.3))
    painter.drawRoundedRect(body, h / 2, h / 2)
    lx = cx - w * 0.24
    painter.setPen(QPen(pen, 1.5))
    painter.drawLine(lx - 2.8, cy, lx + 2.8, cy)
    painter.drawLine(lx, cy - 2.8, lx, cy + 2.8)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pen)
    rx = cx + w * 0.24
    painter.drawEllipse(QRectF(rx - 3.6, cy - 1.1, 2.2, 2.2))
    painter.drawEllipse(QRectF(rx + 1.4, cy - 1.1, 2.2, 2.2))
    painter.drawEllipse(QRectF(rx - 1.1, cy - 3.6, 2.2, 2.2))
    painter.drawEllipse(QRectF(rx - 1.1, cy + 1.4, 2.2, 2.2))
    painter.restore()


class _MacBindingDelegate(QStyledItemDelegate):
    """Paints macOS keycaps, mouse icons, or gamepad icons next to each binding row."""

    def sizeHint(self, option, index):
        base = super().sizeHint(option, index)
        return QSize(base.width(), max(32, base.height()))

    def paint(self, painter, option, index):
        data = index.data(_BINDING_ROLE)
        if not data:
            super().paint(painter, option, index)
            return
        device, code, _direction = data
        text = index.data(Qt.DisplayRole) or ""
        painter.save()
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor("#2a3759"))
        elif option.state & QStyle.State_MouseOver:
            painter.fillRect(option.rect, QColor("#232836"))
        rect = option.rect.adjusted(8, 4, -8, -4)
        if device == "key":
            cap = _mac_key_caption(code)
            font = QFont()
            font.setPointSize(10)
            fm = QFontMetrics(font)
            cw = max(28.0, fm.horizontalAdvance(cap) + 16.0)
            _paint_keycap(
                painter, QRectF(rect.x(), rect.y(), cw, rect.height()), cap, active=False
            )
            tx = rect.x() + cw + 10.0
            tag = "Mac Key"
        elif device == "mouse_button":
            norm = normalize_mouse_button(code)
            _paint_mouse_icon(
                painter,
                QRectF(rect.x(), rect.y(), 24.0, rect.height()),
                active=True,
                parts={norm},
            )
            tx = rect.x() + 32.0
            tag = "Mouse"
        elif device == "mouse_wheel":
            part = "wheel_up" if code == "up" else "wheel_down" if code == "down" else "middle"
            _paint_mouse_icon(
                painter,
                QRectF(rect.x(), rect.y(), 24.0, rect.height()),
                active=True,
                parts={part},
            )
            tx = rect.x() + 32.0
            tag = "Wheel"
        elif str(device).startswith("gamepad"):
            _paint_pad_icon(painter, QRectF(rect.x(), rect.y(), 28.0, rect.height()), active=True)
            tx = rect.x() + 36.0
            tag = "Gamepad"
        else:
            _paint_mouse_icon(
                painter, QRectF(rect.x(), rect.y(), 24.0, rect.height()), active=True
            )
            tx = rect.x() + 32.0
            tag = "Mouse"
        label_font = QFont(option.font)
        label_font.setPointSize(10)
        painter.setFont(label_font)
        painter.setPen(QColor("#e3e7f2"))
        painter.drawText(
            QRectF(tx, rect.y(), max(0.0, rect.right() - tx - 70.0), rect.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            text,
        )
        small = QFont(option.font)
        small.setPointSize(9)
        painter.setFont(small)
        painter.setPen(QColor("#8c96ad"))
        painter.drawText(
            QRectF(rect.right() - 68.0, rect.y(), 68.0, rect.height()),
            Qt.AlignVCenter | Qt.AlignRight,
            tag,
        )
        painter.restore()


class _MacKeyboardHint(QWidget):
    """Compact interactive Apple Mac keyboard + clickable mouse buttons + gamepad indicator."""

    keyClicked = Signal(str)
    mouseClicked = Signal(str, str)  # (device, code)

    _ROWS = (
        (("escape", "⎋", 1.3), ("1", "1", 1), ("2", "2", 1), ("3", "3", 1), ("4", "4", 1),
         ("5", "5", 1), ("6", "6", 1), ("7", "7", 1), ("8", "8", 1), ("9", "9", 1),
         ("0", "0", 1), ("backspace", "⌫", 1.5)),
        (("tab", "⇥", 1.35), ("q", "Q", 1), ("w", "W", 1), ("e", "E", 1), ("r", "R", 1),
         ("t", "T", 1), ("y", "Y", 1), ("u", "U", 1), ("i", "I", 1), ("o", "O", 1),
         ("p", "P", 1), ("return", "↩", 1.45)),
        (("caps lock", "⇪", 1.55), ("a", "A", 1), ("s", "S", 1), ("d", "D", 1), ("f", "F", 1),
         ("g", "G", 1), ("h", "H", 1), ("j", "J", 1), ("k", "K", 1), ("l", "L", 1),
         (";", ";", 1), ("'", "'", 1.25)),
        (("shift", "⇧", 2.0), ("z", "Z", 1), ("x", "X", 1), ("c", "C", 1), ("v", "V", 1),
         ("b", "B", 1), ("n", "N", 1), ("m", "M", 1), (",", ",", 1), (".", ".", 1),
         ("shift", "⇧", 1.8)),
        (("ctrl", "⌃", 1.15), ("alt", "⌥", 1.15), ("meta", "⌘", 1.3), ("space", "␣ space", 4.6),
         ("meta", "⌘", 1.3), ("alt", "⌥", 1.15), ("left", "←", 1.05), ("up", "↑", 1.05),
         ("down", "↓", 1.05), ("right", "→", 1.05)),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._active_keys: set[str] = set()
        self._pad_active = False
        self._mouse_active = False
        self._active_mouse_parts: set[str] = set()
        self._hitboxes: list[tuple[QRectF, str]] = []
        self._mouse_hitboxes: list[tuple[QRectF, str, str]] = []
        self.setMinimumHeight(118)
        self.setMaximumHeight(134)
        self.setToolTip(
            "Click a Mac keycap or mouse button/wheel to fill Device & Code"
        )
        self.setCursor(Qt.PointingHandCursor)

    def set_state(
        self,
        keys: set[str],
        *,
        pad_active: bool = False,
        mouse_active: bool = False,
        mouse_parts: set[str] | None = None,
    ):
        self._active_keys = {_normalize_key_code(k) for k in keys}
        self._pad_active = bool(pad_active)
        self._mouse_active = bool(mouse_active)
        self._active_mouse_parts = set(mouse_parts or ())
        self.update()

    def paintEvent(self, _event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        painter.setBrush(QColor("#161922"))
        painter.setPen(QPen(QColor("#2c3242"), 1.0))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)

        side_w = 104.0
        pad_x, pad_y, gap = 8.0, 8.0, 3.0
        kb_w = max(200.0, w - side_w - pad_x * 2 - 8.0)
        row_h = (h - pad_y * 2 - gap * (len(self._ROWS) - 1)) / len(self._ROWS)
        self._hitboxes = []
        self._mouse_hitboxes = []

        for r_idx, row in enumerate(self._ROWS):
            total_units = sum(item[2] for item in row)
            unit_w = (kb_w - gap * (len(row) - 1)) / total_units
            x = pad_x
            y = pad_y + r_idx * (row_h + gap)
            for code, label, span in row:
                kw = unit_w * span
                rect = QRectF(x, y, kw, row_h)
                active = code in self._active_keys
                _paint_keycap(painter, rect, label, active=active, font_size=9)
                self._hitboxes.append((rect, code))
                x += kw + gap

        # Right panel: Interactive Mouse button diagram + Gamepad status badge
        sx = pad_x + kb_w + 8.0
        pw = side_w - 2.0
        pad_h = 30.0
        m_h = h - pad_y * 2 - pad_h - 5.0
        m_box = QRectF(sx, pad_y, pw, m_h)
        m_on = self._mouse_active or bool(self._active_mouse_parts)
        painter.setBrush(QColor("#1d263d") if m_on else QColor("#202430"))
        painter.setPen(QPen(QColor("#4f7df3") if m_on else QColor("#383f52"), 1.0))
        painter.drawRoundedRect(m_box, 6, 6)

        # Three clickable mouse button caps: L / M / R
        bx = m_box.x() + 5.0
        by = m_box.y() + 5.0
        bgap = 3.0
        bw = (m_box.width() - 10.0 - bgap * 2) / 3.0
        bh = max(20.0, m_box.height() * 0.48)
        for idx, (part, label, code) in enumerate(
            (("left", "L", "left"), ("middle", "M", "middle"), ("right", "R", "right"))
        ):
            r = QRectF(bx + idx * (bw + bgap), by, bw, bh)
            _paint_keycap(
                painter, r, label, active=part in self._active_mouse_parts, font_size=8
            )
            self._mouse_hitboxes.append((r, "mouse_button", code))

        # Two clickable wheel buttons: W↑ / W↓
        wy = by + bh + 4.0
        ww = (m_box.width() - 10.0 - bgap) / 2.0
        wh = max(18.0, m_box.bottom() - wy - 5.0)
        for idx, (part, label, code) in enumerate(
            (("wheel_up", "↑ Whl", "up"), ("wheel_down", "↓ Whl", "down"))
        ):
            r = QRectF(bx + idx * (ww + bgap), wy, ww, wh)
            _paint_keycap(
                painter, r, label, active=part in self._active_mouse_parts, font_size=7
            )
            self._mouse_hitboxes.append((r, "mouse_wheel", code))

        # Compact Gamepad status bar
        p_box = QRectF(sx, m_box.bottom() + 5.0, pw, pad_h)
        painter.setBrush(QColor("#22325c") if self._pad_active else QColor("#202430"))
        painter.setPen(QPen(QColor("#5f8bff") if self._pad_active else QColor("#383f52"), 1.0))
        painter.drawRoundedRect(p_box, 6, 6)
        _paint_pad_icon(
            painter,
            QRectF(p_box.x() + 8, p_box.y() + 4, 28, p_box.height() - 8),
            active=self._pad_active,
        )
        f = QFont()
        f.setPointSize(9)
        f.setBold(self._pad_active)
        painter.setFont(f)
        painter.setPen(QColor("#c8d8ff") if self._pad_active else QColor("#8b93a8"))
        painter.drawText(
            QRectF(p_box.x() + 36, p_box.y(), p_box.width() - 42, p_box.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            "Pad",
        )

    def mousePressEvent(self, event):  # noqa: N802 - Qt API
        pos = event.position()
        for rect, device, code in self._mouse_hitboxes:
            if rect.contains(pos):
                self.mouseClicked.emit(device, code)
                return
        for rect, code in self._hitboxes:
            if rect.contains(pos):
                self.keyClicked.emit(code)
                return
        super().mousePressEvent(event)


@dataclass(slots=True)
class _SetInputMap:
    project: object
    new: dict
    old: dict
    description: str

    @property
    def label(self):
        return self.description

    def redo(self):
        self.project.input_map = InputActionMap.from_data(self.new)

    def undo(self):
        self.project.input_map = InputActionMap.from_data(self.old)


class InputMapAuthoring:
    """Undoable edits of ``project.input_map`` (shared by the widget and scripts)."""

    def __init__(self, document):
        self.document = document

    @property
    def input_map(self):
        return self.document.project.input_map

    def _commit(self, change, label):
        old = self.input_map.to_data()
        working = InputActionMap.from_data(old)
        change(working)
        self.document.execute(_SetInputMap(self.document.project, working.to_data(), old, label))

    def add_action(self, action_id):
        action_id = str(action_id).strip()
        if not action_id or action_id in self.input_map.actions():
            raise ValueError(f"action {action_id!r} is empty or exists")
        self._commit(lambda m: m.set_bindings(action_id, ()), f"Add action {action_id}")

    def remove_action(self, action_id):
        def change(m):
            data = m.to_data()
            data["actions"].pop(action_id)
            m.__init__(
                {a: [InputBinding.from_data(b) for b in bs] for a, bs in data["actions"].items()},
                mouse=m.mouse,
                click_move=m.click_move,
                mouse_confirm_button=m.mouse_confirm_button,
                mouse_cancel_button=m.mouse_cancel_button,
                mouse_hover=m.mouse_hover,
                mouse_wheel=m.mouse_wheel,
                mouse_click_move_button=m.mouse_click_move_button,
            )

        self._commit(change, f"Remove action {action_id}")

    def set_mouse(self, on):
        """Menus, dialogue and battles answer the mouse (on) or only keys and pads (off)."""

        def change(m):
            m.mouse = bool(on)

        self._commit(change, "Mouse control on" if on else "Mouse control off")

    def set_click_move(self, on):
        """A left click on the map walks the player there (on) or does nothing (off)."""

        def change(m):
            m.click_move = bool(on)

        self._commit(change, "Click to move on" if on else "Click to move off")

    def set_mouse_option(self, field: str, value, label: str):
        def change(m):
            setattr(m, field, value)

        self._commit(change, label)

    def add_binding(self, action_id, binding, *, exclusive=False):
        self._commit(
            lambda m: m.rebind(action_id, None, binding, exclusive=exclusive), f"Bind {action_id}"
        )

    def remove_binding(self, action_id, index):
        def change(m):
            bindings = list(m.bindings(action_id))
            bindings.pop(int(index))
            m.set_bindings(action_id, bindings)

        self._commit(change, f"Unbind {action_id}")


class InputMapWidget(QWidget):
    changed = Signal()

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.api = InputMapAuthoring(document)
        self.actions = QListWidget()
        self.actions.currentTextChanged.connect(lambda _t: self._load_bindings())
        self.bindings = QListWidget()
        self.bindings.setMinimumHeight(112)
        self.bindings.setItemDelegate(_MacBindingDelegate(self.bindings))
        self.bindings.setSpacing(2)
        self.pointer_hint = QLabel("")
        self.pointer_hint.setWordWrap(True)
        self.pointer_hint.setStyleSheet("color: #93b4ff; font-size: 11px;")
        self.keyboard_hint = _MacKeyboardHint()
        self.keyboard_hint.keyClicked.connect(self._mac_key_clicked)
        self.keyboard_hint.mouseClicked.connect(self._mouse_part_clicked)
        add_action, remove_action = QPushButton("Add Action…"), QPushButton("Remove Action")
        add_action.clicked.connect(self._add_action_clicked)
        remove_action.clicked.connect(
            lambda: self._try(lambda: self.api.remove_action(self.action_id))
        )
        self.device = WordCombo()  # Gamepad Button, not gamepad_button
        self.device.addItems(list(DEVICES))
        self.device.currentIndexChanged.connect(self._update_code_placeholder)
        self.code = QLineEdit()
        self._update_code_placeholder()
        self.direction = QSpinBox()
        self.direction.setRange(-1, 1)
        self.direction.setValue(1)
        add_binding, remove_binding = QPushButton("Add Binding"), QPushButton("Remove Binding")
        add_binding.clicked.connect(self.add_binding_from_form)
        remove_binding.clicked.connect(
            lambda: self._try(
                lambda: self.api.remove_binding(self.action_id, self.bindings.currentRow())
            )
        )
        self.status = QLabel(
            "Defaults for the project; players can rebind in the game (Settings → Controls)."
        )
        self.status.setWordWrap(True)
        self.mouse = QCheckBox("Mouse control")
        self.mouse.setObjectName("InputMapMouse")
        self.mouse.toggled.connect(self._mouse_toggled)
        mouse_help = QLabel("ⓘ")
        mouse_help.setObjectName("InputMapMouseHelp")
        mouse_help.setStyleSheet("color: #8b8e98;")
        mouse_help.setToolTip(
            "Menus, dialogue and battles answer the mouse: pointing at a row moves the cursor "
            "there, a left click chooses it, a right click goes back, the wheel moves up and "
            "down. Off: only keys and pads. Clicks on pictures and map figures with click "
            "events work either way."
        )
        self.click_move = QCheckBox("Click to move")
        self.click_move.setObjectName("InputMapClickMove")
        self.click_move.toggled.connect(self._click_move_toggled)
        move_help = QLabel("ⓘ")
        move_help.setObjectName("InputMapClickMoveHelp")
        move_help.setStyleSheet("color: #8b8e98;")
        move_help.setToolTip(
            "A left click on the map walks the player there around walls and figures. A key "
            "press stops the walk. Needs Mouse control."
        )

        # Configurable mouse pointer actions row
        self.mouse_confirm_combo = QComboBox()
        for num, label in _MOUSE_BUTTON_OPTIONS:
            self.mouse_confirm_combo.addItem(label, num)
        self.mouse_confirm_combo.currentIndexChanged.connect(self._mouse_confirm_changed)

        self.mouse_cancel_combo = QComboBox()
        for num, label in _MOUSE_CANCEL_OPTIONS:
            self.mouse_cancel_combo.addItem(label, num)
        self.mouse_cancel_combo.currentIndexChanged.connect(self._mouse_cancel_changed)

        self.mouse_move_combo = QComboBox()
        for num, label in _MOUSE_BUTTON_OPTIONS:
            self.mouse_move_combo.addItem(label, num)
        self.mouse_move_combo.currentIndexChanged.connect(self._mouse_move_changed)

        self.mouse_hover_cb = QCheckBox("Hover select")
        self.mouse_hover_cb.toggled.connect(self._mouse_hover_toggled)
        self.mouse_wheel_cb = QCheckBox("Wheel scroll")
        self.mouse_wheel_cb.toggled.connect(self._mouse_wheel_toggled)

        mouse_row = QHBoxLayout()
        mouse_row.addWidget(self.mouse)
        mouse_row.addWidget(help_tip(mouse_help))
        mouse_row.addSpacing(14)
        mouse_row.addWidget(self.click_move)
        mouse_row.addWidget(help_tip(move_help))
        mouse_row.addStretch(1)

        mouse_cfg_row = QHBoxLayout()
        mouse_cfg_row.addWidget(QLabel("Confirm:"))
        mouse_cfg_row.addWidget(self.mouse_confirm_combo)
        mouse_cfg_row.addSpacing(10)
        mouse_cfg_row.addWidget(QLabel("Cancel:"))
        mouse_cfg_row.addWidget(self.mouse_cancel_combo)
        mouse_cfg_row.addSpacing(10)
        mouse_cfg_row.addWidget(QLabel("Move Click:"))
        mouse_cfg_row.addWidget(self.mouse_move_combo)
        mouse_cfg_row.addSpacing(10)
        mouse_cfg_row.addWidget(self.mouse_hover_cb)
        mouse_cfg_row.addSpacing(6)
        mouse_cfg_row.addWidget(self.mouse_wheel_cb)
        mouse_cfg_row.addStretch(1)

        form = FlowForm(column_width=170)  # the device, code and direction on one line
        form.addRow("Device", self.device)
        form.addRow("Code", self.code)
        form.addRow("Direction (axes / hats)", self.direction)
        row = QHBoxLayout()
        row.addWidget(add_action)
        row.addWidget(remove_action)
        left_panel = authoring_sidebar("Actions", self.actions, footer=row)
        right = QVBoxLayout()
        right.setContentsMargins(12, 10, 12, 10)
        right.setSpacing(6)
        heading_row = QHBoxLayout()
        heading = QLabel("Bindings")
        heading.setObjectName("AuthoringSidebarTitle")
        heading_row.addWidget(heading)
        heading_row.addSpacing(8)
        heading_row.addWidget(self.pointer_hint, 1)
        right.addLayout(heading_row)
        right.addWidget(self.bindings, 1)
        right.addWidget(self.keyboard_hint)
        right.addWidget(form)
        brow = QHBoxLayout()
        brow.addWidget(add_binding)
        brow.addWidget(remove_binding)
        right.addLayout(brow)
        right_panel = QFrame()
        right_panel.setObjectName("AuthoringPreviewCard")
        right_panel.setLayout(right)
        body = QHBoxLayout()
        body.addWidget(left_panel, 1)
        body.addWidget(right_panel, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addLayout(mouse_row)
        layout.addLayout(mouse_cfg_row)
        layout.addLayout(body, 1)
        layout.addWidget(self.status)
        self.refresh()

    @property
    def action_id(self):
        return named_id(self.actions.currentItem())

    def _update_code_placeholder(self):
        dev = self.device.currentText()
        if dev == "mouse_button":
            self.code.setPlaceholderText("left, middle, right, x1, x2 (or click L/M/R above)")
        elif dev == "mouse_wheel":
            self.code.setPlaceholderText("up, down, left, right (or click ↑/↓ Whl above)")
        elif dev == "key":
            self.code.setPlaceholderText("key name (a, left, space…) or click Mac key above")
        else:
            self.code.setPlaceholderText("pad button / axis number (0, 1, x:0, y:0)")

    def refresh(self, select=None):
        if self.api.document.project is None:
            return
        imap = self.api.input_map
        current = select or self.action_id
        for widget in (
            self.mouse,
            self.click_move,
            self.mouse_confirm_combo,
            self.mouse_cancel_combo,
            self.mouse_move_combo,
            self.mouse_hover_cb,
            self.mouse_wheel_cb,
        ):
            widget.blockSignals(True)
        self.mouse.setChecked(imap.mouse)
        self.click_move.setChecked(imap.click_move)
        self.click_move.setEnabled(imap.mouse)
        self.mouse_confirm_combo.setCurrentIndex(
            max(0, self.mouse_confirm_combo.findData(imap.mouse_confirm_button))
        )
        self.mouse_cancel_combo.setCurrentIndex(
            max(0, self.mouse_cancel_combo.findData(imap.mouse_cancel_button))
        )
        self.mouse_move_combo.setCurrentIndex(
            max(0, self.mouse_move_combo.findData(imap.mouse_click_move_button))
        )
        self.mouse_hover_cb.setChecked(imap.mouse_hover)
        self.mouse_wheel_cb.setChecked(imap.mouse_wheel)
        for widget in (
            self.mouse_confirm_combo,
            self.mouse_cancel_combo,
            self.mouse_hover_cb,
            self.mouse_wheel_cb,
        ):
            widget.setEnabled(imap.mouse)
        self.mouse_move_combo.setEnabled(imap.mouse and imap.click_move)
        for widget in (
            self.mouse,
            self.click_move,
            self.mouse_confirm_combo,
            self.mouse_cancel_combo,
            self.mouse_move_combo,
            self.mouse_hover_cb,
            self.mouse_wheel_cb,
        ):
            widget.blockSignals(False)

        ids = list(imap.actions())
        self.actions.blockSignals(True)
        fill_named(self.actions, ids, _words)
        self.actions.blockSignals(False)
        if ids:
            self.actions.setCurrentRow(ids.index(current) if current in ids else 0)
        self._load_bindings()

    def _mac_key_clicked(self, code: str):
        self.device.setCurrentText("key")
        self.code.setText(code)

    def _mouse_part_clicked(self, device: str, code: str):
        self.device.setCurrentText(device)
        self.code.setText(code)

    def _pointer_summary(self, action_id: str | None) -> tuple[str, set[str]]:
        imap = self.api.input_map
        if not imap.mouse or not action_id:
            return "", set()
        parts: set[str] = set()
        notes: list[str] = []
        if action_id in ("confirm", "interact"):
            name = _MOUSE_BUTTON_NAME_BY_NUM.get(imap.mouse_confirm_button, "left")
            parts.add(name)
            label = _MOUSE_BUTTON_LABEL_BY_NUM[imap.mouse_confirm_button]
            notes.append(f"Built-in Mouse: {label}")
        elif action_id == "cancel" and imap.mouse_cancel_button:
            name = _MOUSE_BUTTON_NAME_BY_NUM.get(imap.mouse_cancel_button, "right")
            parts.add(name)
            label = _MOUSE_BUTTON_LABEL_BY_NUM[imap.mouse_cancel_button]
            notes.append(f"Built-in Mouse: {label}")
        elif action_id == "move_up" and imap.mouse_wheel:
            parts.add("wheel_up")
            notes.append("Built-in Mouse: Wheel Up")
        elif action_id == "move_down" and imap.mouse_wheel:
            parts.add("wheel_down")
            notes.append("Built-in Mouse: Wheel Down")
        return " · ".join(notes), parts

    def _load_bindings(self):
        self.bindings.clear()
        keys: set[str] = set()
        pad_active = False
        mouse_active = bool(self.api.input_map.mouse)
        pointer_text, mouse_parts = self._pointer_summary(self.action_id)
        if self.action_id is not None:
            for b in self.api.input_map.bindings(self.action_id):
                item = QListWidgetItem(describe_binding(b))
                item.setData(_BINDING_ROLE, (b.device, b.code, b.direction))
                self.bindings.addItem(item)
                if b.device == "key":
                    keys.add(b.code)
                elif b.device == "mouse_button":
                    mouse_active = True
                    mouse_parts.add(normalize_mouse_button(b.code))
                elif b.device == "mouse_wheel":
                    mouse_active = True
                    if b.code == "up":
                        mouse_parts.add("wheel_up")
                    elif b.code == "down":
                        mouse_parts.add("wheel_down")
                    else:
                        mouse_parts.add("middle")
                elif str(b.device).startswith("gamepad"):
                    pad_active = True
                else:
                    mouse_active = True
        self.pointer_hint.setText(pointer_text)
        self.keyboard_hint.set_state(
            keys,
            pad_active=pad_active,
            mouse_active=mouse_active,
            mouse_parts=mouse_parts,
        )

    def _try(self, action):
        try:
            action()
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.status.setText(str(exc))
            return False
        self.refresh()
        self.changed.emit()
        return True

    def _mouse_toggled(self, on):
        if on != self.api.input_map.mouse:
            self._try(lambda: self.api.set_mouse(on))

    def _click_move_toggled(self, on):
        if on != self.api.input_map.click_move:
            self._try(lambda: self.api.set_click_move(on))

    def _mouse_confirm_changed(self):
        val = self.mouse_confirm_combo.currentData()
        if val is not None and val != self.api.input_map.mouse_confirm_button:
            self._try(
                lambda: self.api.set_mouse_option(
                    "mouse_confirm_button", int(val), "Mouse confirm button"
                )
            )

    def _mouse_cancel_changed(self):
        val = self.mouse_cancel_combo.currentData()
        if val is not None and val != self.api.input_map.mouse_cancel_button:
            self._try(
                lambda: self.api.set_mouse_option(
                    "mouse_cancel_button", int(val), "Mouse cancel button"
                )
            )

    def _mouse_move_changed(self):
        val = self.mouse_move_combo.currentData()
        if val is not None and val != self.api.input_map.mouse_click_move_button:
            self._try(
                lambda: self.api.set_mouse_option(
                    "mouse_click_move_button", int(val), "Click-to-move button"
                )
            )

    def _mouse_hover_toggled(self, on):
        if bool(on) != self.api.input_map.mouse_hover:
            self._try(
                lambda: self.api.set_mouse_option(
                    "mouse_hover", bool(on), "Mouse hover select"
                )
            )

    def _mouse_wheel_toggled(self, on):
        if bool(on) != self.api.input_map.mouse_wheel:
            self._try(
                lambda: self.api.set_mouse_option(
                    "mouse_wheel", bool(on), "Mouse wheel scroll"
                )
            )

    def remove_selected_binding(self):
        row = self.bindings.currentRow()
        return row >= 0 and self._try(lambda: self.api.remove_binding(self.action_id, row))

    def add_binding_from_form(self):
        try:
            binding = InputBinding(
                self.device.currentText(), self.code.text(), int(self.direction.value() or 1)
            )
        except ValueError as exc:
            self.status.setText(str(exc))
            return False
        return self._try(lambda: self.api.add_binding(self.action_id, binding))

    def _add_action_clicked(self):
        taken = self.api.input_map.actions()
        value, ok = QInputDialog.getText(
            self, "Add Action", "Action id:", text=free_id("", taken, "new_action")
        )
        if ok and value.strip():
            self._try(lambda: self.api.add_action(value.strip()))
            self.refresh(select=value.strip())
