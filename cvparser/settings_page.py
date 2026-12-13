"""Pagina „Setări”: mărimea interfeței și tema. Alegerile sunt păstrate între porniri."""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import theme as T


def settings() -> QSettings:
    """Locul în care sunt salvate setările (pe macOS: ~/Library/Preferences, pe Windows: registry)."""
    return QSettings("CVParser", "CV Parser")


def saved_scale() -> float:
    try:
        value = float(settings().value("ui/scale", 1.0))
    except (TypeError, ValueError):
        value = 1.0
    return value if value in T.SCALES else 1.0


def saved_theme() -> str:
    value = settings().value("ui/theme", "light")
    return value if value in T.THEMES else "light"


def save(key: str, value) -> None:
    store = settings()
    store.setValue(key, value)
    store.sync()


def shortcut_text(sequence: str) -> str:
    """Scurtătura așa cum o scrie sistemul: „⌘+” pe Mac, „Ctrl++” în rest."""
    return QKeySequence(sequence).toString(QKeySequence.SequenceFormat.NativeText)


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


class Segmented(QWidget):
    """Un rând de butoane din care este ales unul singur."""

    chosen = Signal(object)

    def __init__(self, options: list[tuple[object, str]]):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons: dict[object, QPushButton] = {}
        for value, text in options:
            button = QPushButton(text)
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, v=value: self.chosen.emit(v))
            self.group.addButton(button)
            self.buttons[value] = button
            row.addWidget(button)
        row.addStretch(1)

    def select(self, value) -> None:
        if value in self.buttons:
            self.buttons[value].setChecked(True)


class SettingsPage(QWidget):
    scale_changed = Signal(float)
    theme_changed = Signal(str)

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("ScrollBody")
        column = QVBoxLayout(body)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(16)
        scroll.setWidget(body)
        outer.addWidget(scroll)

        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(860)
        box = QVBoxLayout(card)
        box.setContentsMargins(24, 20, 24, 24)
        box.setSpacing(10)
        box.addWidget(_label("ASPECT", "CardTitle"))

        box.addSpacing(6)
        box.addWidget(_label("Mărimea interfeței", "SettingTitle"))
        zoom = " / ".join(shortcut_text(k) for k in ("Ctrl++", "Ctrl+-", "Ctrl+0"))
        box.addWidget(
            _label(
                "Mărește textul, pictogramele și spațiile din toată fereastra. Schimbarea se vede imediat. "
                f"Scurtături: {zoom} (mărește / micșorează / revine la 100%).",
                "Hint",
                wrap=True,
            )
        )
        self.scale = Segmented([(value, f"{round(value * 100)}%") for value in T.SCALES])
        self.scale.chosen.connect(lambda value: self.scale_changed.emit(float(value)))
        box.addWidget(self.scale)

        box.addSpacing(14)
        box.addWidget(_label("Temă", "SettingTitle"))
        self.theme = Segmented([("light", "Luminoasă"), ("dark", "Întunecată")])
        self.theme.chosen.connect(lambda value: self.theme_changed.emit(str(value)))
        box.addWidget(self.theme)

        column.addWidget(card)
        column.addStretch(1)

    def show_values(self, scale: float, theme: str) -> None:
        self.scale.select(scale)
        self.theme.select(theme)
