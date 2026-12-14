"""Pagina „Harta vectorilor”: fragmentele din pgvector desenate în două dimensiuni.

Fundalul arată unde sunt îngrămădite fragmentele, punctele sunt fragmentele, iar o întrebare scrisă
de utilizator apare ca stea, legată prin săgeți de fragmentele cele mai apropiate (cele pe care le-ar
întoarce căutarea semantică). Calculele sunt în ``vector_map.py``; citirea din baza de date și
vectorul întrebării (Ollama) se fac într-un fir separat.
"""

from __future__ import annotations

import html
import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import store as S
from . import theme as T
from . import vector_map as V
from .chat import ChatError

NEIGHBOURS = 5
# Două culori cu roluri fixe: fragmentele și tot ce ține de întrebare (verificate pentru daltonism).
COLORS = {"light": {"point": "#257de0", "query": "#f47230"}, "dark": {"point": "#338ced", "query": "#e76624"}}
HINT = "Fragmentele cu sens apropiat stau aproape. Mouse-ul peste un punct arată fragmentul; dublu clic deschide CV-ul."


def _label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


class MapWorker(QThread):
    """Citește fragmentele și le proiectează, sau cere modelului vectorul unei întrebări."""

    loaded = Signal(object, object)  # fragmentele și proiecția
    embedded = Signal(str, object)  # întrebarea și vectorul ei
    failed = Signal(str)

    def __init__(self, question: str | None = None, parent=None):
        super().__init__(parent)
        self.question = question

    def run(self) -> None:
        try:
            if self.question is None:
                fragments, vectors = V.load()
                self.loaded.emit(fragments, V.project(vectors))
            else:
                self.embedded.emit(self.question, S.embed([self.question])[0])
        except (S.StoreError, ChatError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # orice altă eroare ajunge pe pagină, nu închide aplicația
            self.failed.emit(f"Eroare la desenarea hărții: {exc}")


class MapView(QWidget):
    """Harta propriu-zisă, desenată cu QPainter."""

    hovered = Signal(int)  # indicele fragmentului de sub mouse sau -1
    open_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.theme = "light"
        self.fragments: list[V.Fragment] = []
        self.projection: V.Projection | None = None
        self.box = (0.0, 0.0, 1.0, 1.0)
        self.heat: QImage | None = None
        self.anchors: list[tuple[str, float, float]] = []
        self.question = ""
        self.query: tuple[float, float] | None = None
        self.near: list[tuple[int, float]] = []
        self.hover = -1

    def sizeHint(self) -> QSize:
        return QSize(T.px(640), T.px(460))

    # -- date ----------------------------------------------------------------- #
    def set_data(self, fragments: list[V.Fragment], projection: V.Projection) -> None:
        self.fragments, self.projection = fragments, projection
        self.question, self.query, self.near, self.hover = "", None, [], -1
        self._layout_map()

    def set_query(self, question: str, vector) -> None:
        if self.projection is None:
            return
        self.question = question
        self.query = V.place(self.projection, vector)
        self.near = V.nearest(self.projection, vector, NEIGHBOURS)
        self._layout_map()

    def clear_query(self) -> None:
        self.question, self.query, self.near = "", None, []
        self._layout_map()

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self._paint_heat()
        self.update()

    def _layout_map(self) -> None:
        """Marginile, densitatea și etichetele depind de puncte și de locul întrebării."""
        if self.projection is not None:
            self.box = V.bounds(self.projection, [self.query] if self.query else [])
            self.anchors = V.group_anchors(self.fragments, self.projection)
            self._paint_heat()
        self.update()

    def _paint_heat(self) -> None:
        """Densitatea ca imagine: culoarea punctelor, cu atât mai opacă cu cât zona este mai aglomerată."""
        if self.projection is None:
            self.heat = None
            return
        import numpy as np

        grid = V.density(self.projection, self.box)[::-1]  # în imagine, primul rând este sus
        color = QColor(COLORS[self.theme]["point"])
        pixels = np.zeros((*grid.shape, 4), dtype=np.uint8)  # ARGB32 în memorie: albastru, verde, roșu, alfa
        pixels[..., 0], pixels[..., 1], pixels[..., 2] = color.blue(), color.green(), color.red()
        pixels[..., 3] = (grid * (95 if self.theme == "light" else 120)).astype(np.uint8)
        rows, cols = grid.shape
        self.heat = QImage(pixels.tobytes(), cols, rows, 4 * cols, QImage.Format.Format_ARGB32).copy()

    # -- geometrie ------------------------------------------------------------ #
    def _area(self) -> QRectF:
        m = T.px(10)
        return QRectF(m, m, max(self.width() - 2 * m, 1), max(self.height() - 2 * m - T.px(26), 1))

    def _to_screen(self, x: float, y: float) -> QPointF:
        area = self._area()
        x0, y0, x1, y1 = self.box
        return QPointF(area.left() + (x - x0) / (x1 - x0) * area.width(),
                       area.bottom() - (y - y0) / (y1 - y0) * area.height())

    def _point(self, index: int) -> QPointF:
        x, y = self.projection.points[index]
        return self._to_screen(float(x), float(y))

    # -- desen ---------------------------------------------------------------- #
    def paintEvent(self, event) -> None:
        tokens, colors = T.THEMES[self.theme], COLORS[self.theme]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = self._area()
        surface = QColor(tokens["surface"])
        clip = QPainterPath()
        clip.addRoundedRect(area, T.px(8), T.px(8))
        p.fillPath(clip, surface)
        if self.projection is None:
            p.end()
            return
        p.save()
        p.setClipPath(clip)
        if self.heat is not None:
            p.drawImage(area, self.heat)
        p.restore()

        small, bold, big = QFont(self.font()), QFont(self.font()), QFont(self.font())
        small.setPixelSize(T.px(11))
        bold.setPixelSize(T.px(11))
        bold.setBold(True)
        big.setPixelSize(T.px(14))
        big.setBold(True)
        ring = QPen(surface, T.px(1.5) or 1)
        radius = T.px(5)
        near = {index: rank for rank, (index, _score) in enumerate(self.near, 1)}

        # Fragmentele; cele apropiate de întrebare sunt desenate mai târziu, deasupra.
        p.setPen(ring)
        p.setBrush(QColor(colors["point"]))
        for index in range(len(self.fragments)):
            if index not in near:
                p.drawEllipse(self._point(index), radius, radius)

        for name, x, y in self.anchors:  # numele grupurilor
            self._text(p, self._to_screen(x, y), name, big, QColor(tokens["text"]), surface, center=True)

        if self.query is not None:
            star = self._to_screen(*self.query)
            ink = QColor(tokens["text"])
            for index in near:
                self._arrow(p, star, self._point(index), ink, radius)
            p.setPen(ring)
            p.setBrush(QColor(colors["query"]))
            for index, rank in near.items():
                at = self._point(index)
                p.drawEllipse(at, radius, radius)
                self._text(p, at + QPointF(radius + T.px(3), -radius), str(rank), bold, ink, surface)
                p.setPen(ring)
                p.setBrush(QColor(colors["query"]))
            p.drawPolygon(self._star(star, T.px(11)))
            self._text(p, star + QPointF(-T.px(12), T.px(20)), f"„{self.question}”", bold, ink, surface, right=True)

        if 0 <= self.hover < len(self.fragments):  # fragmentul de sub mouse
            at = self._point(self.hover)
            p.setPen(QPen(QColor(tokens["text"]), T.px(2)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(at, radius + T.px(3), radius + T.px(3))

        self._legend(p, area, small, tokens, colors, ring, radius)
        p.end()

    def _legend(self, p: QPainter, area: QRectF, font: QFont, tokens, colors, ring: QPen, radius: int) -> None:
        y = area.bottom() + T.px(15)
        x = area.left() + T.px(8)
        entries = [("point", "fragment de CV")]
        if self.query is not None:
            entries += [("query", f"cele mai apropiate {len(self.near)} fragmente"), ("star", "întrebarea")]
        p.setFont(font)
        for kind, text in entries:
            p.setPen(ring)
            p.setBrush(QColor(colors["query" if kind != "point" else "point"]))
            if kind == "star":
                p.drawPolygon(self._star(QPointF(x, y), T.px(7)))
            else:
                p.drawEllipse(QPointF(x, y), radius, radius)
            p.setPen(QColor(tokens["muted"]))
            width = p.fontMetrics().horizontalAdvance(text)
            p.drawText(QRectF(x + T.px(10), y - T.px(9), width + 4, T.px(18)), Qt.AlignmentFlag.AlignVCenter, text)
            x += width + T.px(34)

    @staticmethod
    def _star(center: QPointF, r: float) -> QPolygonF:
        points = []
        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            length = r if i % 2 == 0 else r * 0.45
            points.append(QPointF(center.x() + length * math.cos(angle), center.y() + length * math.sin(angle)))
        return QPolygonF(points)

    @staticmethod
    def _arrow(p: QPainter, start: QPointF, end: QPointF, color: QColor, radius: int) -> None:
        dx, dy = end.x() - start.x(), end.y() - start.y()
        length = math.hypot(dx, dy)
        if length < radius * 4:
            return
        ux, uy = dx / length, dy / length
        a = QPointF(start.x() + ux * T.px(11), start.y() + uy * T.px(11))
        b = QPointF(end.x() - ux * (radius + T.px(2)), end.y() - uy * (radius + T.px(2)))
        p.setPen(QPen(color, T.px(1.2) or 1))
        p.drawLine(a, b)
        head, wing = T.px(8), T.px(3.5)
        base = QPointF(b.x() - ux * head, b.y() - uy * head)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([b, QPointF(base.x() - uy * wing, base.y() + ux * wing),
                                 QPointF(base.x() + uy * wing, base.y() - ux * wing)]))

    def _text(self, p: QPainter, at: QPointF, text: str, font: QFont, color: QColor, halo: QColor,
              center: bool = False, right: bool = False) -> None:
        """Text cu contur în culoarea fundalului, ca să se citească și peste puncte."""
        p.setFont(font)
        metrics = p.fontMetrics()
        width = metrics.horizontalAdvance(text)
        x = at.x() - (width / 2 if center else width if right else 0)
        area = self._area()
        x = min(max(x, area.left() + T.px(4)), area.right() - width - T.px(4))  # rămâne pe hartă
        path = QPainterPath()
        path.addText(QPointF(x, at.y() + (metrics.ascent() / 2 if center else 0)), font, text)
        p.strokePath(path, QPen(halo, T.px(3.5), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.fillPath(path, color)

    # -- mouse ---------------------------------------------------------------- #
    def _index_at(self, pos: QPointF) -> int:
        """Fragmentul cel mai apropiat de mouse, dacă este la cel mult câțiva pixeli."""
        best, best_distance = -1, float(T.px(14))
        for index in range(len(self.fragments)):
            at = self._point(index)
            distance = math.hypot(at.x() - pos.x(), at.y() - pos.y())
            if distance < best_distance:
                best, best_distance = index, distance
        return best

    def mouseMoveEvent(self, event) -> None:
        index = self._index_at(event.position()) if self.projection is not None else -1
        if index != self.hover:
            self.hover = index
            self.setCursor(Qt.CursorShape.PointingHandCursor if index >= 0 else Qt.CursorShape.ArrowCursor)
            self.hovered.emit(index)
            self.update()

    def leaveEvent(self, event) -> None:
        if self.hover != -1:
            self.hover = -1
            self.hovered.emit(-1)
            self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        index = self._index_at(event.position()) if self.projection is not None else -1
        if index >= 0:
            self.open_requested.emit(self.fragments[index].source)


class MapPage(QWidget):
    open_requested = Signal(str)  # calea CV-ului pe al cărui fragment s-a făcut dublu clic

    def __init__(self):
        super().__init__()
        self.theme = "light"
        self.worker: MapWorker | None = None
        self.pending: list[str | None] = []  # None = citește din nou fragmentele
        self.stale = True  # baza de date s-a schimbat de la ultima citire
        self.vector = None  # vectorul întrebării curente, păstrat la reîncărcare

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.setPlaceholderText("Scrie o întrebare și vezi unde ajunge pe hartă, de exemplu „programator Python”…")
        self.input.setClearButtonEnabled(True)
        self.input.returnPressed.connect(self.ask)
        self.input.textChanged.connect(lambda text: self._clear_query() if not text.strip() else None)
        top.addWidget(self.input, 1)
        self.ask_button = QPushButton("Arată pe hartă")
        self.ask_button.setObjectName("Primary")
        self.ask_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ask_button.clicked.connect(self.ask)
        top.addWidget(self.ask_button)
        self.reload_button = QPushButton("Reîncarcă")
        self.reload_button.setObjectName("Secondary")
        self.reload_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reload_button.clicked.connect(self.reload)
        top.addWidget(self.reload_button)
        outer.addLayout(top)

        self.message = _label(HINT, "Hint", wrap=True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        outer.addWidget(self.message)

        row = QHBoxLayout()
        row.setSpacing(12)
        map_card = QFrame()
        map_card.setObjectName("Card")
        box = QVBoxLayout(map_card)
        box.setContentsMargins(6, 6, 6, 6)
        self.view = MapView()
        self.view.hovered.connect(self._show_fragment)
        self.view.open_requested.connect(self._open)
        box.addWidget(self.view)
        row.addWidget(map_card, 1)

        self.side = QFrame()
        self.side.setObjectName("Card")
        side = QVBoxLayout(self.side)
        side.setContentsMargins(18, 16, 18, 16)
        side.setSpacing(8)
        self.side_title = _label("FRAGMENT", "CardTitle")
        side.addWidget(self.side_title)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details = _label("", wrap=True)
        self.details.setObjectName("ScrollBody")
        self.details.setTextFormat(Qt.TextFormat.RichText)
        self.details.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll.setWidget(self.details)
        side.addWidget(scroll, 1)
        row.addWidget(self.side)
        outer.addLayout(row, 1)
        self._show_fragment(-1)

    # -- cereri --------------------------------------------------------------- #
    def refresh(self) -> None:
        """Apelată când pagina devine vizibilă: citește fragmentele dacă baza de date s-a schimbat."""
        if self.stale:
            self.reload()

    def mark_stale(self) -> None:
        """Un CV a fost salvat: la următoarea afișare harta este recalculată."""
        self.stale = True
        if self.isVisible():
            self.reload()

    def reload(self) -> None:
        self.stale = False
        if None not in self.pending:
            self.pending.append(None)
        self._next()

    def ask(self) -> None:
        question = self.input.text().strip()
        if not question:
            self._clear_query()
            return
        self.pending = [job for job in self.pending if job is None] + [question]  # doar ultima întrebare contează
        self._next()

    def shutdown(self) -> None:
        self.pending.clear()
        if self.worker and self.worker.isRunning():
            self.worker.wait(15000)

    def _next(self) -> None:
        if not self.pending or (self.worker and self.worker.isRunning()):
            return
        self._set_busy(True)
        self.worker = MapWorker(self.pending.pop(0), self)
        self.worker.loaded.connect(self._loaded)
        self.worker.embedded.connect(self._embedded)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _finished(self) -> None:
        self._set_busy(False)
        self._next()

    def _set_busy(self, busy: bool) -> None:
        self.ask_button.setEnabled(not busy)
        self.reload_button.setEnabled(not busy)

    # -- rezultate ------------------------------------------------------------ #
    def _loaded(self, fragments: list[V.Fragment], projection: V.Projection) -> None:
        self.view.set_data(fragments, projection)
        question = self.input.text().strip()
        if self.vector is not None and question:  # întrebarea rămâne pe harta nouă
            self.view.set_query(question, self.vector)
        people = len({f.source for f in fragments})
        kept = sum(projection.explained)
        self._set_message(
            f"{len(fragments)} fragmente din {people} CV-uri. Harta păstrează {kept:.0%} din diferențele dintre "
            f"fragmente, deci distanțele sunt aproximative.  {HINT}"
        )
        self._show_fragment(-1)

    def _embedded(self, question: str, vector) -> None:
        if question != self.input.text().strip():
            return  # între timp întrebarea a fost schimbată sau ștearsă
        self.vector = vector
        self.view.set_query(question, vector)
        self._show_fragment(-1)

    def _failed(self, message: str) -> None:
        self.stale = self.view.projection is None  # fără hartă, se încearcă din nou la următoarea afișare
        self._set_message(message, error=True)

    def _clear_query(self) -> None:
        self.vector = None
        self.pending = [job for job in self.pending if job is None]
        if self.view.query is not None:
            self.view.clear_query()
            self._show_fragment(-1)

    def _open(self, source: str) -> None:
        if Path(source).is_file():
            self.open_requested.emit(source)
        else:
            self._set_message(f"Fișierul nu mai există pe disc: {source}", error=True)

    # -- afișare -------------------------------------------------------------- #
    def _set_message(self, text: str, error: bool = False) -> None:
        self.message.setObjectName("ErrorText" if error else "Hint")
        self.message.setText(text)
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)

    def _entry(self, index: int, lead: str = "", limit: int = 0) -> str:
        fragment = self.view.fragments[index]
        muted = T.THEMES[self.theme]["muted"]
        text = fragment.content if not limit or len(fragment.content) <= limit else fragment.content[: limit - 1] + "…"
        return (
            f"<p style='margin:0 0 10px 0'>{lead}<b>{html.escape(fragment.name or Path(fragment.source).stem)}</b>"
            f" <span style='color:{muted}'>· {html.escape(fragment.kind)} · {html.escape(Path(fragment.source).name)}</span>"
            f"<br>{html.escape(text)}</p>"
        )

    def _show_fragment(self, index: int) -> None:
        """Panoul din dreapta: fragmentul de sub mouse sau, fără el, rezultatele întrebării."""
        muted = T.THEMES[self.theme]["muted"]
        if 0 <= index < len(self.view.fragments):
            self.side_title.setText("FRAGMENT")
            score = dict(self.view.near).get(index)
            lead = f"<span style='color:{muted}'>asemănare cu întrebarea: {score:.2f}</span><br>" if score is not None else ""
            self.details.setText(self._entry(index, lead))
        elif self.view.near:
            self.side_title.setText("CELE MAI APROPIATE FRAGMENTE")
            self.details.setText("".join(
                self._entry(i, f"<span style='color:{muted}'>{rank}. asemănare {score:.2f}</span><br>", limit=170)
                for rank, (i, score) in enumerate(self.view.near, 1)
            ))
        else:
            self.side_title.setText("FRAGMENT")
            self.details.setText(f"<span style='color:{muted}'>Treceți cu mouse-ul peste un punct de pe hartă.</span>")

    def apply_theme(self, theme: str) -> None:
        self.theme = theme
        self.view.set_theme(theme)
        self.side.setFixedWidth(T.px(320))
        self._show_fragment(self.view.hover)
