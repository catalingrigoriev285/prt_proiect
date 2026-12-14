"""Interfața grafică (PySide6)."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QGuiApplication, QKeySequence, QPainter, QPainterPath, QPixmap, QShortcut,
    QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import regex_ast as R
from . import theme as T
from .chat_page import ChatPage
from .compare_page import ComparePage
from .export import LINK_LABELS, to_json, to_markdown
from .extractor import Result, Span, parse_file
from .images import IMAGE_FORMATS, pillow_installed
from .library_page import LibraryPage
from .map_page import MapPage
from .patterns import PATTERNS
from .pipeline_page import PipelinePage
from .readers import FILE_FILTER, ReaderError
from .railroad import RailroadView
from .settings_page import Segmented, SettingsPage, save, saved_scale, saved_theme
from .timeline_page import TimelinePage
from .xray_page import XrayPage

APP_NAME = "CV Parser"

REGEX_FLAGS = (
    (re.IGNORECASE, "IGNORECASE (majusculele nu contează)"),
    (re.MULTILINE, "MULTILINE (^ și $ la fiecare rând)"),
    (re.DOTALL, "DOTALL („.” include rândul nou)"),
)
DIAGRAM_HINT = "Mouse-ul peste un nod: explicația lui. Clic pe un grup cu nume: doar bucata lui în text."


# --------------------------------------------------------------------------- #
# Componente mici
# --------------------------------------------------------------------------- #
class FlowLayout(QLayout):
    """Așază elementele pe rânduri și trece pe rândul următor când nu mai au loc."""

    def __init__(self, parent=None, spacing: int = 8):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect: QRect, apply: bool) -> int:
        x, y, row_height = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x > rect.x() and x + hint.width() > rect.right() + 1:
                x = rect.x()
                y += row_height + self._spacing
                row_height = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            row_height = max(row_height, hint.height())
        return y + row_height - rect.y()


def label(text: str, name: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def chip(text: str, kind: str = "accent", rich: bool = False, tooltip: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName("Chip")
    widget.setProperty("kind", kind)
    widget.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def flow(widgets: list[QWidget]) -> QWidget:
    holder = QWidget()
    layout = FlowLayout(holder)
    for widget in widgets:
        layout.addWidget(widget)
    policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    policy.setHeightForWidth(True)
    holder.setSizePolicy(policy)
    return holder


def separator() -> QFrame:
    line = QFrame()
    line.setObjectName("Sep")
    line.setFixedHeight(1)
    return line


class Card(QFrame):
    def __init__(self, title: str = "", count: int | None = None):
        super().__init__()
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 16, 20, 18)
        self.body.setSpacing(12)
        if title:
            self.header = QHBoxLayout()
            self.header.setSpacing(8)
            self.header.addWidget(label(title.upper(), "CardTitle"))
            if count is not None:
                self.header.addWidget(label(str(count), "Badge"))
            self.header.addStretch(1)
            self.body.addLayout(self.header)


def mono_font(size: int = 10) -> QFont:
    families = set(QFontDatabase.families())
    family = next((f for f in ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New") if f in families), "")
    font = QFont(family, size) if family else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


def utf16_map(text: str):
    """Qt numără pozițiile în unități UTF-16; Python în caractere. Întoarce funcția de conversie."""
    if all(ord(c) <= 0xFFFF for c in text):
        return lambda i: i
    offsets = [0]
    for c in text:
        offsets.append(offsets[-1] + (2 if ord(c) > 0xFFFF else 1))
    return lambda i: offsets[min(i, len(text))]


class TextView(QTextEdit):
    """Textul extras din CV, cu potrivirile evidențiate."""

    def __init__(self, flat: bool = True):
        super().__init__()
        if flat:
            self.setObjectName("Flat")
        self.setReadOnly(True)
        self.setFont(mono_font(10))
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self._convert = lambda i: i

    def set_text(self, text: str) -> None:
        self._convert = utf16_map(text)
        self.setPlainText(text)

    def highlight(self, spans: list[Span], theme: str, scroll_to_first: bool = False) -> None:
        selections = []
        for span in spans:
            background, foreground = T.field_colors(span.field, theme)
            cursor = QTextCursor(self.document())
            cursor.setPosition(self._convert(span.start))
            cursor.setPosition(self._convert(span.end), QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setBackground(QColor(background))
            fmt.setForeground(QColor(foreground))
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format = fmt
            selections.append(selection)
        self.setExtraSelections(selections)
        if scroll_to_first and spans:
            cursor = QTextCursor(self.document())
            cursor.setPosition(self._convert(spans[0].start))
            self.setTextCursor(cursor)
            self.ensureCursorVisible()


def round_photo(data: bytes, size: int) -> QPixmap | None:
    """Fotografia din CV, decupată într-un cerc de mărimea dată (ca avatarul cu inițiale)."""
    image = QPixmap()
    if not image.loadFromData(data):
        return None
    ratio = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    side = round(size * ratio)
    # Umple pătratul și taie ce iese în afară, păstrând centrul imaginii.
    image = image.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                         Qt.TransformationMode.SmoothTransformation)
    image = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
    result = QPixmap(side, side)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    circle = QPainterPath()
    circle.addEllipse(0, 0, side, side)
    painter.setClipPath(circle)
    painter.drawPixmap(0, 0, image)
    painter.end()
    result.setDevicePixelRatio(ratio)
    return result


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


# --------------------------------------------------------------------------- #
# Pagini
# --------------------------------------------------------------------------- #
class EmptyPage(QWidget):
    open_requested = Signal()

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 40, 40, 40)
        self.zone = QFrame()
        self.zone.setObjectName("DropZone")
        box = QVBoxLayout(self.zone)
        box.setContentsMargins(40, 40, 40, 40)
        box.setSpacing(10)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = label("Trage un CV aici", "DropTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = label("sau alege un fișier de pe calculator\nFormate acceptate: PDF, DOCX, HTML, TXT", "Hint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.button = QPushButton(" Deschide CV")
        self.button.setObjectName("Primary")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self.open_requested)
        box.addStretch(1)
        box.addWidget(self.icon)
        box.addWidget(title)
        box.addWidget(hint)
        box.addSpacing(10)
        box.addWidget(self.button, 0, Qt.AlignmentFlag.AlignCenter)
        box.addStretch(1)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.zone, 10)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

    def apply_theme(self, theme: str) -> None:
        self.icon.setPixmap(T.pixmap("file", T.THEMES[theme]["accent"], 44))
        self.button.setIcon(T.icon("folder", "#FFFFFF"))
        self.button.setIconSize(T.icon_size(18))
        self.zone.setMaximumSize(T.px(620), T.px(380))
        self.zone.setMinimumHeight(T.px(300))

    def set_active(self, active: bool) -> None:
        self.zone.setProperty("active", "true" if active else "false")
        self.zone.style().unpolish(self.zone)
        self.zone.style().polish(self.zone)


class ResultsPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(16)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ScrollBody")
        self.cards = QVBoxLayout(body)
        self.cards.setContentsMargins(0, 0, 6, 0)
        self.cards.setSpacing(14)
        self.scroll.setWidget(body)
        splitter.addWidget(self.scroll)

        self.text_card = Card("Text extras din fișier")
        self.legend = QVBoxLayout()
        self.text_card.body.addLayout(self.legend)
        self.text = TextView()
        self.text_card.body.addWidget(self.text, 1)
        splitter.addWidget(self.text_card)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 5)
        splitter.setSizes([640, 520])

    def show_result(self, result: Result, theme: str) -> None:
        data = result.data
        self._theme = theme
        clear_layout(self.cards)
        self.cards.addWidget(self._profile(result))
        self.cards.addLayout(self._stats(result))

        if data.experience:
            card = Card("Experiență", len(data.experience))
            for i, e in enumerate(data.experience):
                if i:
                    card.body.addWidget(separator())
                card.body.addLayout(self._entry(e.period, e.title, e.organisation, e.details))
            self.cards.addWidget(card)
        if data.education:
            card = Card("Educație", len(data.education))
            for i, e in enumerate(data.education):
                if i:
                    card.body.addWidget(separator())
                card.body.addLayout(self._entry(e.period, e.title, e.institution, e.details, e.level))
            self.cards.addWidget(card)
        if data.languages:
            card = Card("Limbi străine", len(data.languages))
            chips = []
            for lang in data.languages:
                text = html.escape(lang.language)
                if lang.level:
                    text += f"&nbsp;&nbsp;<b>{html.escape(lang.level)}</b>"
                chips.append(chip(text, rich=True))
            card.body.addWidget(flow(chips))
            self.cards.addWidget(card)
        if data.skills:
            card = Card("Competențe", len(data.skills))
            card.body.addWidget(flow([chip(s, "plain") for s in data.skills]))
            self.cards.addWidget(card)
        if data.certifications:
            card = Card("Certificări", len(data.certifications))
            for c in data.certifications:
                card.body.addWidget(label(c, wrap=True, selectable=True))
            self.cards.addWidget(card)
        self.cards.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)

        self.text.set_text(result.text)
        self.apply_theme(result, theme)

    def apply_theme(self, result: Result, theme: str) -> None:
        self.text.highlight(result.spans, theme)
        clear_layout(self.legend)
        chips = []
        for field, (name, *_rest) in T.FIELDS.items():
            total = sum(1 for s in result.spans if s.field == field)
            if not total:
                continue
            background, foreground = T.field_colors(field, theme)
            item = chip(f"{name}  {total}")
            item.setStyleSheet(f"background: {background}; color: {foreground}; border: none;")
            chips.append(item)
        self.legend.addWidget(flow(chips))

    def _profile(self, result: Result) -> Card:
        data = result.data
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(16)
        initials = "".join(part[0] for part in data.name.replace("-", " ").split()[:2]).upper() or "?"
        photo = round_photo(result.photo, T.px(60)) if result.photo else None
        if photo:
            avatar = QLabel()
            avatar.setPixmap(photo)
        else:
            avatar = label(initials, "Avatar")
        avatar.setFixedSize(T.px(60), T.px(60))
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setSpacing(2)
        column.addWidget(label(data.name or "Nume neidentificat", "Name", wrap=True, selectable=True))
        if data.experience and data.experience[0].title:
            first = data.experience[0]
            role = " · ".join(v for v in (first.title, first.organisation) if v)
            column.addWidget(label(role, "Role", wrap=True))
        top.addLayout(column, 1)
        card.body.addLayout(top)

        muted = T.THEMES[self._theme]["muted"]

        def tagged(tag: str, value: str) -> QLabel:
            text = f"<span style='color:{muted}'>{html.escape(tag)}</span>&nbsp;&nbsp;{html.escape(value)}"
            return chip(text, "plain", rich=True)

        chips = [tagged("E-mail", e) for e in data.emails]
        chips += [tagged("Telefon", p) for p in data.phones]
        chips += [tagged(LINK_LABELS.get(l.kind, "Web"), l.url) for l in data.links]
        if data.birth_date:
            chips.append(tagged("Data nașterii", data.birth_date))
        if data.address:
            chips.append(tagged("Adresă", data.address))
        if chips:
            card.body.addWidget(flow(chips))
        if data.summary:
            card.body.addWidget(separator())
            card.body.addWidget(label(data.summary, "Summary", wrap=True, selectable=True))
        return card

    def _stats(self, result: Result) -> QHBoxLayout:
        data = result.data
        row = QHBoxLayout()
        row.setSpacing(14)
        for value, name in (
            (len(data.experience), "Experiență"),
            (len(data.education), "Educație"),
            (len(data.languages), "Limbi străine"),
            (len(data.skills), "Competențe"),
        ):
            tile = QFrame()
            tile.setObjectName("Stat")
            box = QVBoxLayout(tile)
            box.setContentsMargins(16, 12, 16, 12)
            box.setSpacing(0)
            box.addWidget(label(str(value), "StatValue"))
            box.addWidget(label(name, "StatLabel", wrap=True))  # la mărimi mari, eticheta trece pe două rânduri
            row.addWidget(tile, 1)
        return row

    def _entry(self, period: str, title: str, organisation: str, details: str, badge: str = "") -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(16)
        when = label(period or "—", "Period", wrap=True)
        when.setFixedWidth(T.px(150))
        row.addWidget(when, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label(title or "(fără titlu)", "EntryTitle", wrap=True, selectable=True), 1)
        if badge:
            head.addWidget(label(badge, "Badge"), 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(head)
        if organisation:
            column.addWidget(label(organisation, "EntryOrg", wrap=True, selectable=True))
        if details:
            bullets = "\n".join(f"•  {line}" for line in details.split("\n"))
            column.addWidget(label(bullets, "EntryDetails", wrap=True, selectable=True))
        row.addLayout(column, 1)
        return row


class RegexPage(QWidget):
    COLUMNS = ("#", "Expresie", "Evidențiere", "Potriviri")

    def __init__(self):
        super().__init__()
        self.result: Result | None = None
        self.theme = "light"
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(16)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter)

        table_card = Card("Expresii regulate", len(PATTERNS))
        self.table = QTableWidget(len(PATTERNS), len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([c.upper() for c in self.COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        for row, info in enumerate(PATTERNS):
            self.table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            self.table.setItem(row, 1, QTableWidgetItem(info.title))
            self.table.setItem(row, 2, QTableWidgetItem(T.FIELDS[info.field][0]))
            count = QTableWidgetItem("–")
            count.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 3, count)
        self.table.itemSelectionChanged.connect(self._selected)
        table_card.body.addWidget(self.table, 1)
        splitter.addWidget(table_card)

        # Dreapta: expresia selectată (diagramă sau sursă) deasupra potrivirilor din text.
        right = QSplitter(Qt.Orientation.Vertical)
        right.setHandleWidth(14)
        right.setChildrenCollapsible(False)
        source_card = Card("Expresia selectată")
        self.mode = Segmented([("diagram", "Diagramă"), ("source", "Sursă")])
        self.mode.layout().takeAt(self.mode.layout().count() - 1)  # fără spațiul de la final
        self.mode.chosen.connect(self._set_mode)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        toolbar.addWidget(self.mode)
        toolbar.addStretch(1)
        self.tool_buttons: dict[str, QPushButton] = {}
        for key, tip in (("zoomout", "Micșorează (Ctrl + rotița)"), ("zoomin", "Mărește (Ctrl + rotița)"),
                         ("fit", "Încape în spațiul disponibil"), ("svg", "Salvează diagrama ca SVG")):
            button = QPushButton("SVG" if key == "svg" else "")
            button.setObjectName("Secondary")
            button.setToolTip(tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            toolbar.addWidget(button)
            self.tool_buttons[key] = button
        source_card.body.addLayout(toolbar)
        self.description = label("", "Hint", wrap=True)
        source_card.body.addWidget(self.description)
        self.views = QStackedWidget()
        self.diagram_scroll = QScrollArea()
        self.diagram_scroll.setObjectName("DiagramScroll")
        self.diagram_scroll.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.diagram = RailroadView()
        self.diagram_scroll.setWidget(self.diagram)
        self.diagram_scroll.viewport().setAutoFillBackground(False)  # fundalul cardului, nu gri
        self.diagram.setAutoFillBackground(False)
        self.views.addWidget(self.diagram_scroll)
        self.source = QPlainTextEdit()
        self.source.setReadOnly(True)
        self.source.setFont(mono_font(9))
        self.source.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.views.addWidget(self.source)
        source_card.body.addWidget(self.views, 1)
        self.node_info = label("", "Hint", wrap=True)
        self.node_info.setTextFormat(Qt.TextFormat.RichText)
        source_card.body.addWidget(self.node_info)
        self.tool_buttons["zoomout"].clicked.connect(self.diagram.zoom_out)
        self.tool_buttons["zoomin"].clicked.connect(self.diagram.zoom_in)
        self.tool_buttons["fit"].clicked.connect(self._fit_diagram)
        self.tool_buttons["svg"].clicked.connect(self._export_svg)
        self.diagram.hovered.connect(self._node_hovered)
        self.diagram.clicked.connect(self._node_clicked)
        right.addWidget(source_card)

        text_card = Card("Potriviri în text")
        self.hint = label("Deschide un CV pentru a vedea potrivirile.", "Hint", wrap=True)
        text_card.body.addWidget(self.hint)
        self.text = TextView()
        text_card.body.addWidget(self.text, 1)
        right.addWidget(text_card)
        right.setSizes([480, 300])
        splitter.addWidget(right)
        splitter.setSizes([480, 720])
        self.mode.select("diagram")
        self.table.selectRow(0)

    def show_result(self, result: Result | None, theme: str) -> None:
        self.result = result
        self.theme = theme
        self.text.set_text(result.text if result else "")
        for row, info in enumerate(PATTERNS):
            item = self.table.item(row, 3)
            item.setText(str(result.count(info.key)) if result else "–")
        self._paint_rows()
        self._selected()

    def apply_theme(self, theme: str) -> None:
        self.table.verticalHeader().setDefaultSectionSize(T.px(36))
        self.theme = theme
        color = T.THEMES[theme]["text"]
        for key, button in self.tool_buttons.items():
            if key != "svg":
                button.setIcon(T.icon(key, color, size=16))
                button.setIconSize(T.icon_size(16))
        self.diagram.set_theme(theme)
        self.diagram.set_zoom(self.diagram.zoom)  # mărimea interfeței s-ar putea să se fi schimbat
        self._paint_rows()
        self._selected()

    def _paint_rows(self) -> None:
        tokens = T.THEMES[self.theme]
        for row, info in enumerate(PATTERNS):
            found = bool(self.result and self.result.count(info.key))
            background, foreground = T.field_colors(info.field, self.theme)
            for col in range(self.table.columnCount()):
                item = self.table.item(row, col)
                item.setForeground(QColor(tokens["text"] if found or not self.result else tokens["disabled"]))
            self.table.item(row, 0).setForeground(QColor(tokens["muted"]))
            swatch = self.table.item(row, 2)
            swatch.setForeground(QColor(foreground))
            font = self.table.item(row, 3).font()
            font.setBold(found)
            self.table.item(row, 3).setFont(font)

    def _info(self):
        row = self.table.currentRow()
        return PATTERNS[row] if row >= 0 else None

    def _selected(self) -> None:
        info = self._info()
        if info is None:
            return
        flags = [text for flag, text in REGEX_FLAGS if info.regex.flags & flag]
        self.description.setText(info.description + (f"  Steaguri: {', '.join(flags)}." if flags else ""))
        self.source.setPlainText(info.source)
        self.diagram.set_regex(info.source, info.field)
        viewport = self.diagram_scroll.viewport()
        if viewport.width() > 100:  # o expresie nouă pornește micșorată cât să se vadă mare parte din ea
            self.diagram.fit(viewport.width() - 4, viewport.height() - 4)
            self.diagram.set_zoom(max(self.diagram.zoom, 0.6))
        self.node_info.setText(DIAGRAM_HINT)
        self._show_matches(info)

    def _show_matches(self, info) -> None:
        if not self.result:
            self.hint.setText("Deschide un CV pentru a vedea potrivirile.")
            self.text.setExtraSelections([])
            return
        spans = self.result.matches(info.key)
        if info.key == "html":
            self.hint.setText(
                f"{self.result.html_cleanups} taguri eliminate din sursa HTML. "
                "Expresia lucrează pe fișierul original, deci nu are potriviri în textul curățat."
            )
        elif spans:
            self.hint.setText(f"{len(spans)} potriviri pentru „{info.title}”, evidențiate mai jos.")
        else:
            self.hint.setText(f"Nicio potrivire pentru „{info.title}” în acest CV.")
        self.text.highlight(spans, self.theme, scroll_to_first=True)

    # -- diagrama ------------------------------------------------------------- #
    def _set_mode(self, mode: str) -> None:
        self.mode.select(mode)
        diagram = mode == "diagram"
        self.views.setCurrentIndex(0 if diagram else 1)
        for button in self.tool_buttons.values():
            button.setEnabled(diagram)
        self.node_info.setVisible(diagram)

    def _fit_diagram(self) -> None:
        viewport = self.diagram_scroll.viewport()
        self.diagram.fit(viewport.width() - 4, viewport.height() - 4)

    def _export_svg(self) -> None:
        info = self._info()
        if info is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Salvează diagrama", f"regex_{info.key}.svg", "SVG (*.svg)")
        if path:
            self.diagram.export_svg(path, f"Expresia „{info.title}”")

    def _node_hovered(self, node) -> None:
        info = self._info()
        if node is None or info is None:
            self.node_info.setText(DIAGRAM_HINT)
            return
        snippet = info.source[node.start:node.end]
        if len(snippet) > 140:
            snippet = snippet[:139] + "…"
        self.node_info.setText(
            f"{html.escape(R.describe(node))}<br><span style='font-family:monospace'>{html.escape(snippet)}</span>"
        )

    def _node_clicked(self, node) -> None:
        """Clic pe un grup: în text se evidențiază doar partea găsită de grup; clic în altă parte: tot."""
        info = self._info()
        if info is None or not self.result:
            return
        if not (isinstance(node, R.Group) and node.kind in ("capture", "named")):
            self._show_matches(info)
            return
        number = self.diagram.diagram.numbers[id(node)]
        recorded = self.result.matches(info.key)
        spans = []
        for m in info.regex.finditer(self.result.text):
            if m.start(number) < 0 or m.start(number) == m.end(number):
                continue
            if any(s.start < m.end() and m.start() < s.end for s in recorded):  # doar potrivirile folosite
                spans.append(Span(info.key, info.field, m.start(number), m.end(number)))
        name = f"«{node.name}»" if node.name else f"#{number}"
        if spans:
            self.hint.setText(
                f"Grupul {name}: {len(spans)} {'bucată' if len(spans) == 1 else 'bucăți'} de text, evidențiate mai jos. "
                "Clic în afara grupului pentru toate potrivirile."
            )
        else:
            self.hint.setText(f"Grupul {name} nu a prins text în potrivirile acestui CV.")
        self.text.highlight(spans, self.theme, scroll_to_first=True)


class JsonPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        card = Card("Rezultat JSON")
        self.copy = QPushButton(" Copiază")
        self.copy.setObjectName("Secondary")
        self.copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy.clicked.connect(self._copy)
        card.header.addWidget(self.copy)
        self.view = QPlainTextEdit()
        self.view.setObjectName("Flat")
        self.view.setReadOnly(True)
        self.view.setFont(mono_font(10))
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        card.body.addWidget(self.view, 1)
        layout.addWidget(card)

    def show_result(self, result: Result) -> None:
        self.view.setPlainText(to_json(result.data))
        self.copy.setText(" Copiază")

    def apply_theme(self, theme: str) -> None:
        self.copy.setIcon(T.icon("copy", T.THEMES[theme]["text"], size=16))
        self.copy.setIconSize(T.icon_size(16))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.view.toPlainText())
        self.copy.setText(" Copiat")


# --------------------------------------------------------------------------- #
# Citirea fișierului pe un fir separat
# --------------------------------------------------------------------------- #
class ParseWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path

    def run(self) -> None:
        try:
            self.done.emit(parse_file(self.path))
        except ReaderError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # orice altă eroare ajunge în dialog, nu închide aplicația
            self.failed.emit(f"Eroare neașteptată la analiza fișierului:\n{exc}")


# --------------------------------------------------------------------------- #
# Fereastra principală
# --------------------------------------------------------------------------- #
class MainWindow(QMainWindow):
    VIEWS = (
        ("results", "Rezultate", "user"),
        ("pipeline", "Etape analiză", "pipeline"),
        ("regex", "Expresii regulate", "regex"),
        ("timeline", "Cronologie", "timeline"),
        ("xray", "Radiografie PDF", "scan"),
        ("json", "JSON", "braces"),
        ("chat", "Chat", "chat"),
        ("compare", "Comparare", "compare"),
        ("library", "CV-uri salvate", "database"),
        ("map", "Harta vectorilor", "map"),
    )

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1320, 820)
        self.setMinimumSize(1040, 640)
        self.setAcceptDrops(True)
        self.theme = saved_theme()
        T.set_scale(saved_scale())
        self.result: Result | None = None
        self.worker: ParseWorker | None = None
        self.view = "results"

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_sidebar())

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._build_header())
        self.stack = QStackedWidget()
        self.empty_page = EmptyPage()
        self.empty_page.open_requested.connect(self.choose_file)
        self.results_page = ResultsPage()
        self.regex_page = RegexPage()
        self.json_page = JsonPage()
        self.timeline_page = TimelinePage()
        self.pipeline_page = PipelinePage()
        self.xray_page = XrayPage()
        self.xray_page.pattern_clicked.connect(self.open_pattern)
        self.chat_page = ChatPage()
        self.compare_page = ComparePage()
        self.library_page = LibraryPage()
        self.library_page.open_requested.connect(self.load_file)
        self.library_page.saved.connect(self._saved)
        self.map_page = MapPage()
        self.map_page.open_requested.connect(self.load_file)
        self.settings_page = SettingsPage()
        self.settings_page.scale_changed.connect(self.set_scale)
        self.settings_page.theme_changed.connect(self.set_theme)
        pages = (self.empty_page, self.results_page, self.pipeline_page, self.regex_page, self.timeline_page,
                 self.xray_page, self.json_page, self.chat_page, self.compare_page, self.library_page,
                 self.map_page, self.settings_page)
        for page in pages:
            self.stack.addWidget(page)
        right.addWidget(self.stack, 1)
        right.addWidget(self._build_status())
        outer.addLayout(right, 1)

        # Mărirea și micșorarea interfeței, ca în browser (⌘+ / ⌘− / ⌘0 pe Mac).
        for keys, step in (((QKeySequence.StandardKey.ZoomIn, "Ctrl+="), 1), ((QKeySequence.StandardKey.ZoomOut,), -1),
                           (("Ctrl+0",), 0)):
            for key in keys:
                QShortcut(QKeySequence(key), self, activated=lambda s=step: self.zoom(s))

        self.apply_theme()
        self._show_view("results")
        self._fit_to_content()

    # -- construcție ---------------------------------------------------------- #
    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("Sidebar")
        self.sidebar = side
        box = QVBoxLayout(side)
        box.setContentsMargins(16, 22, 16, 16)
        box.setSpacing(4)
        box.addWidget(label(APP_NAME, "Brand"))
        box.addWidget(label("Programarea translatoarelor", "BrandSub"))
        box.addSpacing(26)
        box.addWidget(label("VIZUALIZARE", "NavLabel"))
        box.addSpacing(4)
        self.nav = QButtonGroup(self)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, title, icon_name in self.VIEWS:
            button = QPushButton("  " + title)
            button.setObjectName("Nav")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(T.icon(icon_name, T.LIGHT["sideText"], "#FFFFFF"))
            button.clicked.connect(lambda _checked=False, k=key: self._show_view(k))
            self.nav.addButton(button)
            self.nav_buttons[key] = button
            box.addWidget(button)
        box.addStretch(1)
        settings_button = QPushButton("  Setări")
        settings_button.setObjectName("Nav")
        settings_button.setCheckable(True)
        settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_button.setIcon(T.icon("settings", T.LIGHT["sideText"], "#FFFFFF"))
        settings_button.clicked.connect(lambda: self._show_view("settings"))
        self.nav.addButton(settings_button)
        self.nav_buttons["settings"] = settings_button
        box.addWidget(settings_button)
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("Nav")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.clicked.connect(self.toggle_theme)
        box.addWidget(self.theme_button)
        return side

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("Header")
        self.header = header
        row = QHBoxLayout(header)
        row.setContentsMargins(24, 0, 20, 0)
        row.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = label("Niciun fișier deschis", "Title")
        self.subtitle = label("Deschide un CV pentru a începe", "Subtitle")
        titles.addStretch(1)
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        titles.addStretch(1)
        row.addLayout(titles, 1)
        self.json_button = QPushButton(" Exportă JSON")
        self.md_button = QPushButton(" Exportă Markdown")
        for button in (self.json_button, self.md_button):
            button.setObjectName("Secondary")
            button.setEnabled(False)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button)
        self.json_button.clicked.connect(lambda: self.export("json"))
        self.md_button.clicked.connect(lambda: self.export("md"))
        self.open_button = QPushButton(" Deschide CV")
        self.open_button.setObjectName("Primary")
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.setShortcut("Ctrl+O")
        self.open_button.setToolTip("Ctrl+O")
        self.open_button.clicked.connect(self.choose_file)
        row.addWidget(self.open_button)
        return header

    def _build_status(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        self.status_bar = bar
        row = QHBoxLayout(bar)
        row.setContentsMargins(24, 0, 20, 0)
        self.status = QLabel("Gata")
        row.addWidget(self.status, 1)
        row.addWidget(QLabel(f"{len(PATTERNS)} expresii regulate"))
        return bar

    # -- temă ----------------------------------------------------------------- #
    def apply_theme(self) -> None:
        tokens = T.THEMES[self.theme]
        QApplication.instance().setStyleSheet(T.stylesheet(self.theme))
        dark = self.theme == "dark"
        self.theme_button.setText("  Temă luminoasă" if dark else "  Temă întunecată")
        self.theme_button.setIcon(T.icon("sun" if dark else "moon", tokens["sideText"]))
        self.open_button.setIcon(T.icon("folder", "#FFFFFF"))
        for button in (self.json_button, self.md_button):
            button.setIcon(T.icon("download", tokens["text"], size=16))
            button.setIconSize(T.icon_size(16))
        self.open_button.setIconSize(T.icon_size(18))
        # Pictogramele din meniu sunt desenate din nou, la mărimea curentă.
        icons = {key: name for key, _title, name in self.VIEWS} | {"settings": "settings"}
        for key, button in self.nav_buttons.items():
            button.setIcon(T.icon(icons[key], T.LIGHT["sideText"], "#FFFFFF"))
            button.setIconSize(T.icon_size(18))
        self.theme_button.setIconSize(T.icon_size(18))
        self.sidebar.setFixedWidth(T.px(232))
        self.header.setFixedHeight(T.px(72))
        self.status_bar.setFixedHeight(T.px(32))
        self.settings_page.show_values(T.get_scale(), self.theme)
        self.empty_page.apply_theme(self.theme)
        self.json_page.apply_theme(self.theme)
        self.chat_page.apply_theme(self.theme)
        self.compare_page.apply_theme(self.theme)
        self.library_page.apply_theme(self.theme)
        self.map_page.apply_theme(self.theme)
        self.regex_page.apply_theme(self.theme)
        self.timeline_page.apply_theme(self.theme)
        self.pipeline_page.apply_theme(self.theme)
        self.xray_page.apply_theme(self.theme)
        if self.result:
            self.results_page.show_result(self.result, self.theme)

    def toggle_theme(self) -> None:
        self.set_theme("light" if self.theme == "dark" else "dark")

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        save("ui/theme", theme)
        self.apply_theme()

    # -- mărimea interfeței --------------------------------------------------- #
    def set_scale(self, scale: float) -> None:
        T.set_scale(scale)
        save("ui/scale", T.get_scale())
        self.apply_theme()
        self._fit_to_content()
        self.status.setText(f"Mărimea interfeței: {round(T.get_scale() * 100)}%")

    def _fit_to_content(self) -> None:
        """La mărimi mari, fereastra crește cât are nevoie conținutul, fără să iasă de pe ecran."""
        if self.isMaximized() or self.isFullScreen():
            return
        QApplication.processEvents()  # dimensiunile minime se recalculează după noua foaie de stil
        needed = self.centralWidget().minimumSizeHint()
        screen = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        # Doar crește, și doar până la marginile ecranului.
        width = max(self.width(), min(needed.width(), screen.width()))
        height = max(self.height(), min(needed.height(), screen.height()))
        if (width, height) == (self.width(), self.height()):
            return
        self.resize(width, height)
        frame = self.frameGeometry()
        frame.moveLeft(max(screen.left(), min(frame.left(), screen.right() - frame.width() + 1)))
        frame.moveTop(max(screen.top(), min(frame.top(), screen.bottom() - frame.height() + 1)))
        self.move(frame.topLeft())

    def zoom(self, step: int) -> None:
        """Trece la mărimea următoare (1), la cea anterioară (-1) sau revine la 100% (0)."""
        if step == 0:
            self.set_scale(1.0)
            return
        current = min(range(len(T.SCALES)), key=lambda i: abs(T.SCALES[i] - T.get_scale()))
        target = min(max(current + step, 0), len(T.SCALES) - 1)
        if target != current:
            self.set_scale(T.SCALES[target])

    # -- navigare ------------------------------------------------------------- #
    def _show_view(self, key: str) -> None:
        self.view = key
        self.nav_buttons[key].setChecked(True)
        if key == "regex":
            self.stack.setCurrentWidget(self.regex_page)
        elif key == "settings":
            self.stack.setCurrentWidget(self.settings_page)
        elif key == "compare":  # are propriile fișiere, nu depinde de CV-ul deschis
            self.stack.setCurrentWidget(self.compare_page)
        elif key == "library":  # lista vine din baza de date, nu din CV-ul deschis
            self.stack.setCurrentWidget(self.library_page)
            self.library_page.refresh()
        elif key == "map":
            self.stack.setCurrentWidget(self.map_page)
            self.map_page.refresh()
        elif key == "chat":  # fără un CV deschis, chatul caută în CV-urile salvate
            self.stack.setCurrentWidget(self.chat_page)
            self.chat_page.focus_input()
        elif not self.result:
            self.stack.setCurrentWidget(self.empty_page)
        elif key == "timeline":
            self.stack.setCurrentWidget(self.timeline_page)
        elif key == "pipeline":
            self.stack.setCurrentWidget(self.pipeline_page)
            self.pipeline_page.setFocus()  # săgețile schimbă etapa
        elif key == "xray":
            self.stack.setCurrentWidget(self.xray_page)
        else:
            self.stack.setCurrentWidget(self.results_page if key == "results" else self.json_page)

    def open_pattern(self, key: str) -> None:
        """Deschide expresia în pagina „Expresii regulate” (clic pe un chenar din radiografie)."""
        row = next((i for i, info in enumerate(PATTERNS) if info.key == key), None)
        if row is not None:
            self._show_view("regex")
            self.regex_page.table.selectRow(row)

    # -- fișiere -------------------------------------------------------------- #
    def choose_file(self) -> None:
        start = str(Path(self.result.source).parent) if self.result and self.result.source else ""
        path, _ = QFileDialog.getOpenFileName(self, "Deschide CV", start, FILE_FILTER)
        if path:
            self.load_file(path)

    def load_file(self, path: str) -> None:
        if self.worker and self.worker.isRunning():
            return
        self.status.setText(f"Se analizează {Path(path).name}…")
        self.open_button.setEnabled(False)
        self.worker = ParseWorker(path, self)
        self.worker.done.connect(self._loaded)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(lambda: self.open_button.setEnabled(True))
        self.worker.start()

    def _loaded(self, result: Result) -> None:
        self.result = result
        path = Path(result.source)
        self.title.setText(path.name)
        self.subtitle.setText(str(path.parent))
        self.setWindowTitle(f"{path.name} – {APP_NAME}")
        self.json_button.setEnabled(True)
        self.md_button.setEnabled(True)
        self.results_page.show_result(result, self.theme)
        self.regex_page.show_result(result, self.theme)
        self.json_page.show_result(result)
        self.timeline_page.show_result(result, self.theme)
        self.pipeline_page.show_result(result, self.theme)
        self.xray_page.show_result(result, self.theme)
        self.chat_page.set_cv(result.source)
        self.status.setText(
            f"{len(result.text):,} caractere  ·  {result.field_count} valori extrase  ·  "
            f"{len(result.spans)} potriviri  ·  {result.elapsed_ms:.0f} ms".replace(",", ".")
        )
        if path.suffix.lower() in IMAGE_FORMATS and not pillow_installed():
            self.status.setText(
                "Fotografia nu poate fi citită: lipsește biblioteca Pillow. "
                "Rulați: pip install -r requirements.txt"
            )
        self._parse_status = self.status.text()
        self.library_page.save(result)  # în fundal: vectorii sunt ceruți modelului, apoi CV-ul intră în baza de date
        self._show_view(self.view)

    def _saved(self, source: str, note: str) -> None:
        """Rezultatul salvării în baza de date, adăugat la bara de stare a CV-ului deschis."""
        if self.result and self.result.source == source:
            self.status.setText(f"{self._parse_status}  ·  {note}")
        if note.startswith("salvat"):  # un CV nou sau schimbat: harta vectorilor trebuie recalculată
            self.map_page.mark_stale()

    def _failed(self, message: str) -> None:
        self.status.setText("Fișierul nu a putut fi analizat")
        QMessageBox.warning(self, "Fișierul nu poate fi analizat", message)

    def export(self, kind: str) -> None:
        if not self.result:
            return
        stem = Path(self.result.source).with_suffix("")
        if kind == "json":
            path, _ = QFileDialog.getSaveFileName(self, "Exportă JSON", f"{stem}.json", "JSON (*.json)")
            content = to_json(self.result.data)
        else:
            path, _ = QFileDialog.getSaveFileName(self, "Exportă Markdown", f"{stem}.md", "Markdown (*.md)")
            content = to_markdown(self.result.data)
        if not path:
            return
        try:
            Path(path).write_text(content, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "Exportul a eșuat", f"Fișierul nu a putut fi scris:\n{exc}")
            return
        self.status.setText(f"Exportat în {path}")

    def closeEvent(self, event) -> None:
        self.chat_page.shutdown()  # oprește modelul și serverul MCP
        self.compare_page.shutdown()
        self.library_page.shutdown()
        self.map_page.shutdown()
        super().closeEvent(event)

    # -- drag & drop ---------------------------------------------------------- #
    def _dropped_paths(self, event) -> list[str]:
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        return [url.toLocalFile() for url in urls if url.isLocalFile()]

    def _dropped_path(self, event) -> str:
        return next(iter(self._dropped_paths(event)), "")

    def dragEnterEvent(self, event) -> None:
        if self._dropped_path(event):
            event.acceptProposedAction()
            self.empty_page.set_active(True)

    def dragLeaveEvent(self, event) -> None:
        self.empty_page.set_active(False)

    def dropEvent(self, event) -> None:
        self.empty_page.set_active(False)
        path = self._dropped_path(event)
        if path and self.view == "compare":  # pe pagina „Comparare” fișierele se adaugă la listă, toate
            event.acceptProposedAction()
            self.compare_page.add_files(self._dropped_paths(event))
        elif path:
            event.acceptProposedAction()
            self.load_file(path)


def run(path: str | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    if path:
        window.load_file(path)
    return app.exec()
