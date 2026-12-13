"""Pagina „Radiografie PDF”: pagina originală, cu un chenar colorat peste fiecare potrivire.

Pagina este desenată de QtPdf; pozițiile potrivirilor sunt aflate în ``xray.py``.
Mouse-ul peste un chenar arată expresia care l-a găsit; un clic deschide expresia
în pagina „Expresii regulate”.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .extractor import Result
from .patterns import PATTERN_BY_KEY
from .xray import SKIP, locate

SHEET_MARGIN = 24  # spațiul din jurul foii, în pixeli (înainte de mărimea interfeței)


def merge_line_rects(rects: list[QRectF]) -> list[QRectF]:
    """Unele PDF-uri dau câte un dreptunghi pentru fiecare literă: cele de pe același rând se unesc.

    Întâi dreptunghiurile sunt grupate pe rânduri (se suprapun pe verticală), apoi, în fiecare
    rând, de la stânga la dreapta, cele apropiate devin unul singur.
    """
    lines: list[list[QRectF]] = []
    for rect in sorted(rects, key=lambda r: r.top()):
        for line in lines:
            top, bottom = min(r.top() for r in line), max(r.bottom() for r in line)
            overlap = min(bottom, rect.bottom()) - max(top, rect.top())
            if overlap > 0.4 * min(bottom - top, rect.height()):
                line.append(rect)
                break
        else:
            lines.append([rect])
    merged: list[QRectF] = []
    for line in lines:
        height = max(r.height() for r in line)
        current: QRectF | None = None
        for rect in sorted(line, key=lambda r: r.left()):
            if current is not None and rect.left() - current.right() < height * 0.9:
                current = current.united(rect)
            else:
                if current is not None:
                    merged.append(current)
                current = QRectF(rect)
        merged.append(current)
    return merged


class Box:
    """O potrivire pe pagină: dreptunghiurile ei (în puncte PDF), expresia și textul."""

    def __init__(self, page: int, rects: list[QRectF], key: str, field: str, text: str):
        self.page, self.rects, self.key, self.field, self.text = page, rects, key, field, text


class PdfCanvas(QWidget):
    """Desenează o pagină PDF și chenarele potrivirilor de pe ea."""

    pattern_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.document = None
        self.page = 0
        self.zoom = 1.0  # pixeli pe punct PDF, înainte de mărimea interfeței
        self.theme = "light"
        self.boxes: list[Box] = []
        self.hidden: set[str] = set()  # câmpurile ascunse din legendă
        self._hover: Box | None = None
        self._cache: tuple | None = None  # (pagină, lățime, înălțime, raport) -> imaginea paginii

    # -- conținut ------------------------------------------------------------- #
    def set_document(self, document, boxes: list[Box]) -> None:
        self.document, self.boxes, self.page = document, boxes, 0
        self._cache, self._hover = None, None
        self._resize()

    def set_page(self, page: int) -> None:
        self.page, self._hover = page, None
        self._resize()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = min(max(zoom, 0.4), 4.0)
        self._resize()

    def page_size(self):
        return self.document.pagePointSize(self.page)

    def scale(self) -> float:
        return self.zoom * T.get_scale()

    def fit_width(self, width: int) -> None:
        if self.document:
            margin = 2 * T.px(SHEET_MARGIN)
            self.set_zoom((width - margin) / (self.page_size().width() * T.get_scale()))

    def _resize(self) -> None:
        if not self.document:
            self.setFixedSize(0, 0)
            return
        size, s, margin = self.page_size(), self.scale(), T.px(SHEET_MARGIN)
        self.setFixedSize(int(size.width() * s) + 2 * margin, int(size.height() * s) + 2 * margin)
        self.update()

    def _page_rect(self) -> QRectF:
        size, s, margin = self.page_size(), self.scale(), T.px(SHEET_MARGIN)
        return QRectF(margin, margin, size.width() * s, size.height() * s)

    def _image(self, rect: QRectF) -> QPixmap:
        screen = self.screen() or QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio() if screen else 1.0
        key = (self.page, int(rect.width()), int(rect.height()), ratio)
        if not self._cache or self._cache[0] != key:
            image = self.document.render(self.page, QSize(int(rect.width() * ratio), int(rect.height() * ratio)))
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(ratio)
            self._cache = (key, pixmap)
        return self._cache[1]

    def _screen_rects(self, box: Box) -> list[QRectF]:
        origin, s = self._page_rect().topLeft(), self.scale()
        pad = 1.5
        return [QRectF(origin.x() + r.x() * s - pad, origin.y() + r.y() * s - pad,
                       r.width() * s + 2 * pad, r.height() * s + 2 * pad) for r in box.rects]

    def visible_boxes(self) -> list[Box]:
        return [b for b in self.boxes if b.page == self.page and b.field not in self.hidden]

    # -- desenare ------------------------------------------------------------- #
    def paintEvent(self, event) -> None:
        if not self.document:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        page = self._page_rect()
        for i in range(6, 0, -1):  # umbra foii
            shadow = QColor(0, 0, 0, 7)
            p.fillRect(page.adjusted(-i / 2, -i / 2 + 2, i / 2, i / 2 + 2), shadow)
        p.fillRect(page, QColor("#FFFFFF"))
        p.drawPixmap(page.topLeft(), self._image(page))
        for box in self.visible_boxes():
            # pe foaia albă se folosesc culorile temei luminoase, indiferent de temă
            background, foreground = (QColor(c) for c in T.field_colors(box.field, "light"))
            background.setAlpha(110)
            hover = box is self._hover
            p.setPen(QPen(QColor(foreground), 2.2 if hover else 1.1))
            p.setBrush(background)
            for rect in self._screen_rects(box):
                p.drawRoundedRect(rect, 2.5, 2.5)
        p.end()

    # -- mouse ---------------------------------------------------------------- #
    def _box_at(self, pos: QPointF) -> Box | None:
        hits = [(r.width() * r.height(), b) for b in self.visible_boxes() for r in self._screen_rects(b) if r.contains(pos)]
        return min(hits, key=lambda h: h[0])[1] if hits else None  # cel mai mic chenar de sub mouse

    def mouseMoveEvent(self, event) -> None:
        box = self._box_at(event.position())
        if box is not self._hover:
            self._hover = box
            self.update()
            self.setCursor(Qt.CursorShape.PointingHandCursor if box else Qt.CursorShape.ArrowCursor)
        if box:
            info = PATTERN_BY_KEY[box.key]
            text = box.text if len(box.text) <= 80 else box.text[:79] + "…"
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{info.title}  ·  {T.FIELDS[box.field][0]}\n„{text}”\nClic: deschide expresia",
                self,
            )
        else:
            QToolTip.hideText()

    def leaveEvent(self, event) -> None:
        if self._hover:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        box = self._box_at(event.position())
        if box and event.button() == Qt.MouseButton.LeftButton:
            self.pattern_clicked.emit(box.key)


class XrayPage(QWidget):
    pattern_clicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.theme = "light"
        self.document = None
        self.result: Result | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        bar = QFrame()
        bar.setObjectName("Card")
        rows = QVBoxLayout(bar)
        rows.setContentsMargins(14, 10, 14, 10)
        rows.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        rows.addLayout(row)
        self.prev_button = self._button("◀", "Pagina anterioară")
        self.page_label = QLabel("")
        self.page_label.setObjectName("Hint")
        self.next_button = self._button("▶", "Pagina următoare")
        row.addWidget(self.prev_button)
        row.addWidget(self.page_label)
        row.addWidget(self.next_button)
        row.addSpacing(10)
        self.zoom_buttons = {key: self._button("", tip) for key, tip in (
            ("zoomout", "Micșorează"), ("zoomin", "Mărește"), ("fit", "Lățimea paginii"))}
        for button in self.zoom_buttons.values():
            row.addWidget(button)
        row.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("Hint")
        row.addWidget(self.status)
        self.legend_row = QHBoxLayout()
        self.legend_row.setSpacing(6)
        rows.addLayout(self.legend_row)
        layout.addWidget(bar)

        self.stack = QStackedWidget()
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.canvas = PdfCanvas()
        self.scroll.setWidget(self.canvas)
        self.scroll.viewport().setAutoFillBackground(False)
        self.canvas.setAutoFillBackground(False)
        self.stack.addWidget(self.scroll)
        empty = QFrame()
        empty.setObjectName("Card")
        box = QVBoxLayout(empty)
        box.setContentsMargins(40, 40, 40, 40)
        box.addStretch(1)
        self.empty_title = QLabel("Radiografia are nevoie de un PDF")
        self.empty_title.setObjectName("DropTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint = QLabel("")
        self.empty_hint.setObjectName("Hint")
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.empty_title)
        box.addWidget(self.empty_hint)
        box.addStretch(1)
        self.stack.addWidget(empty)
        layout.addWidget(self.stack, 1)

        self.legend_buttons: dict[str, QPushButton] = {}
        for field, (title, _light, _dark) in T.FIELDS.items():
            if field == "section":
                continue
            button = QPushButton(title)
            button.setCheckable(True)
            button.setChecked(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip("Arată / ascunde chenarele de acest tip")
            button.toggled.connect(lambda checked, f=field: self._toggle_field(f, checked))
            self.legend_row.addWidget(button)
            self.legend_buttons[field] = button
        self.legend_row.addStretch(1)

        self.prev_button.clicked.connect(lambda: self._go(-1))
        self.next_button.clicked.connect(lambda: self._go(1))
        self.zoom_buttons["zoomin"].clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.2))
        self.zoom_buttons["zoomout"].clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom / 1.2))
        self.zoom_buttons["fit"].clicked.connect(self._fit)
        self.canvas.pattern_clicked.connect(self.pattern_clicked)
        self._fitted = False

    def _button(self, text: str, tip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Secondary")
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # -- conținut ------------------------------------------------------------- #
    def show_result(self, result: Result, theme: str) -> None:
        self.result, self.theme = result, theme
        path = Path(result.source)
        if path.suffix.lower() != ".pdf":
            self._empty(
                f"„{path.name}” nu are pagini de desenat: radiografia arată unde se află potrivirile pe pagina "
                "originală, deci funcționează doar pentru fișiere PDF. Pentru acest CV, potrivirile se văd în "
                "„Rezultate” și „Etape analiză”."
            )
            return
        from PySide6.QtPdf import QPdfDocument

        document = QPdfDocument(self)
        if document.load(str(path)) != QPdfDocument.Error.None_ or document.pageCount() == 0:
            self._empty(f"QtPdf nu a putut deschide „{path.name}”.")
            return
        if self.document is not None:
            self.document.deleteLater()
        self.document = document
        pages = [document.getAllText(p).text() for p in range(document.pageCount())]
        spans = [s for s in result.spans if s.pattern not in SKIP]
        boxes = []
        for placement in locate(spans, result.text, pages):
            if placement is None:
                continue
            selection = document.getSelectionAtIndex(placement.page, placement.start, placement.length)
            rects = merge_line_rects([polygon.boundingRect() for polygon in selection.bounds()])
            span = placement.span
            if rects:
                boxes.append(Box(placement.page, rects, span.pattern, span.field, result.text[span.start:span.end]))
        self.canvas.set_document(document, boxes)
        self.stack.setCurrentIndex(0)
        self._set_controls(True)
        self.status.setText(f"{len(boxes)} din {len(spans)} potriviri găsite pe pagini")
        self._fitted = False
        self._fit()
        self._update_page()
        self._paint_legend()

    def _empty(self, message: str) -> None:
        self.canvas.set_document(None, [])
        self.empty_hint.setText(message)
        self.stack.setCurrentIndex(1)
        self.status.setText("")
        self.page_label.setText("")
        self._set_controls(False)

    def _set_controls(self, enabled: bool) -> None:
        for button in (self.prev_button, self.next_button, *self.zoom_buttons.values(), *self.legend_buttons.values()):
            button.setVisible(enabled)

    def _go(self, step: int) -> None:
        if not self.document:
            return
        page = min(max(self.canvas.page + step, 0), self.document.pageCount() - 1)
        self.canvas.set_page(page)
        self._update_page()

    def _update_page(self) -> None:
        count = self.document.pageCount()
        self.page_label.setText(f"Pagina {self.canvas.page + 1} / {count}")
        self.prev_button.setEnabled(self.canvas.page > 0)
        self.next_button.setEnabled(self.canvas.page < count - 1)

    def _fit(self) -> None:
        width = self.scroll.viewport().width()
        if width > 200:
            self.canvas.fit_width(min(width, T.px(1000)))  # pe ecrane late pagina nu crește peste măsură
            self._fitted = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.document and not self._fitted:
            self._fit()  # prima afișare: abia acum se știe lățimea disponibilă

    def _toggle_field(self, field: str, visible: bool) -> None:
        (self.canvas.hidden.discard if visible else self.canvas.hidden.add)(field)
        self.canvas.update()
        self._paint_legend()

    # -- temă ----------------------------------------------------------------- #
    def apply_theme(self, theme: str) -> None:
        self.theme = theme
        color = T.THEMES[theme]["text"]
        for key, button in self.zoom_buttons.items():
            button.setIcon(T.icon(key, color, size=16))
            button.setIconSize(T.icon_size(16))
        self.canvas._resize()
        self._paint_legend()

    def _paint_legend(self) -> None:
        tokens = T.THEMES[self.theme]
        counts = {}
        for box in self.canvas.boxes:
            counts[box.field] = counts.get(box.field, 0) + 1
        for field, button in self.legend_buttons.items():
            background, foreground = T.field_colors(field, self.theme)
            n = counts.get(field, 0)
            button.setText(f"{T.FIELDS[field][0]} {n}")
            button.setVisible(bool(n) and self.stack.currentIndex() == 0)
            on = button.isChecked()
            button.setStyleSheet(
                f"QPushButton {{ background: {background if on else 'transparent'}; color: {foreground if on else tokens['muted']};"
                f" border: 1px solid {background}; border-radius: {T.px(11)}px; padding: {T.px(3)}px {T.px(10)}px;"
                f" font-size: {T.px(12)}px; {'text-decoration: line-through;' if not on else ''} }}"
            )
