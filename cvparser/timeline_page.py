"""Pagina „Cronologie”: experiența și studiile pe o axă a timpului (grafic Gantt).

Calculele (intervale, pauze, suprapuneri) sunt în ``timeline.py``; aici doar se desenează.
"""

from __future__ import annotations

import html
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from . import theme as T
from .extractor import Result
from .timeline import Entry, Timeline, build_timeline, format_months, gap_text, month_label, observations, overlap_text


def _label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    box = QVBoxLayout(card)
    box.setContentsMargins(18, 16, 18, 18)
    box.setSpacing(10)
    box.addWidget(_label(title.upper(), "CardTitle"))
    return card, box


# --------------------------------------------------------------------------- #
# Graficul
# --------------------------------------------------------------------------- #
class GanttView(QWidget):
    """O bară pe rând pentru fiecare perioadă; pauzele sunt benzi roșii, suprapunerile hașurate."""

    MIN_MONTH = 1.5  # cel puțin atâția pixeli pe lună; sub această lățime apare derularea orizontală

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.timeline: Timeline | None = None
        self.theme = "light"
        self.rows: list[tuple[str, Entry | None]] = []  # ("header", None) sau ("entry", intrare)
        self.hits: list[tuple[QRectF, str]] = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    # -- dimensiuni (înmulțite cu mărimea interfeței) ------------------------- #
    @property
    def label_w(self) -> int:
        return T.px(220)

    @property
    def axis_h(self) -> int:
        return T.px(30)

    @property
    def row_h(self) -> int:
        return T.px(38)

    @property
    def header_h(self) -> int:
        return T.px(26)

    def set_timeline(self, timeline: Timeline, theme: str) -> None:
        self.timeline, self.theme = timeline, theme
        self.rows = []
        for kind, title in (("experience", "Experiență"), ("education", "Studii")):
            entries = [e for e in timeline.dated if e.kind == kind]
            if entries:
                self.rows.append(("header", title))
                self.rows += [("entry", e) for e in entries]
        self.refresh_geometry()
        self.update()

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self.refresh_geometry()
        self.update()

    def months(self) -> tuple[int, int]:
        """Prima și ultima lună de pe axă, rotunjite la ani întregi."""
        tl = self.timeline
        first, last = tl.span()
        if any(e.interval.ongoing for e in tl.bars) or tl.gaps:
            last = max(last, tl.today + 1)
        return first // 12 * 12, math.ceil(last / 12) * 12

    def content_height(self) -> int:
        rows = sum(self.header_h if kind == "header" else self.row_h for kind, _ in self.rows)
        return self.axis_h + rows + T.px(10)

    def sizeHint(self) -> QSize:
        return QSize(T.px(900), self.content_height())

    def minimumSizeHint(self) -> QSize:
        if not self.timeline or not self.rows:
            return QSize(0, 0)
        first, last = self.months()
        return QSize(self.label_w + int((last - first) * self.MIN_MONTH) + T.px(30), self.content_height())

    def refresh_geometry(self) -> None:
        self.setMinimumSize(self.minimumSizeHint())
        self.setFixedHeight(self.content_height() if self.rows else 0)
        self.updateGeometry()

    # -- desenare ------------------------------------------------------------- #
    def paintEvent(self, event) -> None:
        if not self.timeline or not self.rows:
            return
        tokens = T.THEMES[self.theme]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.hits = []
        first, last = self.months()
        x0 = self.label_w
        width = self.width() - x0 - T.px(24)
        mw = width / max(last - first, 1)

        def x_of(month: float) -> float:
            return x0 + (month - first) * mw

        small, normal, bold = QFont(), QFont(), QFont()
        small.setPixelSize(T.px(11))
        normal.setPixelSize(T.px(12))
        bold.setPixelSize(T.px(11))
        bold.setBold(True)
        top, bottom = self.axis_h, self.content_height() - T.px(6)

        # ani: linii verticale și etichete (rărite când nu încap)
        step = max(1, math.ceil(T.px(44) / (12 * mw)))
        p.setFont(small)
        for year in range(first // 12, last // 12 + 1):
            x = x_of(year * 12)
            p.setPen(QPen(QColor(tokens["border"]), 1))
            p.drawLine(QPointF(x, top - T.px(4)), QPointF(x, bottom))
            if (year - first // 12) % step == 0 and year * 12 < last:
                p.setPen(QColor(tokens["muted"]))
                p.drawText(QRectF(x + T.px(3), 0, 12 * mw * step, top - T.px(6)),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, str(year))

        # pauze: benzi roșii pe toată înălțimea
        danger = QColor(tokens["danger"])
        for gap in self.timeline.gaps:
            rect = QRectF(x_of(gap.start), top, max((gap.end - gap.start) * mw, 2), bottom - top)
            band = QColor(danger)
            band.setAlpha(28)
            p.fillRect(rect, band)
            p.setPen(QPen(danger, 1, Qt.PenStyle.DashLine))
            p.drawLine(rect.topLeft(), rect.bottomLeft())
            p.drawLine(rect.topRight(), rect.bottomRight())
            text = ("până azi: " if gap.trailing else "pauză ") + format_months(gap.months)
            p.setFont(small)
            p.setPen(danger)
            if p.fontMetrics().horizontalAdvance(text) + T.px(8) < rect.width():
                p.drawText(rect.adjusted(0, T.px(2), 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)
            self.hits.append((rect, gap_text(gap)))

        # azi
        today_x = x_of(self.timeline.today + 1)
        if today_x <= x0 + width + 1:
            accent = QColor(tokens["accent"])
            p.setPen(QPen(accent, 1.4, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(today_x, top - T.px(4)), QPointF(today_x, bottom))
            p.setFont(bold)
            p.setPen(accent)
            p.drawText(QRectF(today_x - T.px(30), 0, T.px(60), top - T.px(6)),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, "azi")

        # rânduri
        overlaps = {}
        for o in self.timeline.overlaps:
            overlaps.setdefault(id(o.first), []).append(o)
            overlaps.setdefault(id(o.second), []).append(o)
        y = top
        for kind, item in self.rows:
            if kind == "header":
                p.setFont(bold)
                p.setPen(QColor(tokens["muted"]))
                p.drawText(QRectF(0, y, x0, self.header_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           item.upper())
                y += self.header_h
                continue
            self._paint_entry(p, item, y, x_of, mw, small, normal, overlaps.get(id(item), []))
            y += self.row_h
        p.end()

    def _paint_entry(self, p: QPainter, e: Entry, y: float, x_of, mw: float, small: QFont, normal: QFont,
                     overlaps: list) -> None:
        tokens = T.THEMES[self.theme]
        background, foreground = (QColor(c) for c in T.field_colors(e.kind, self.theme))
        x0 = self.label_w
        iv = e.interval
        mid = y + self.row_h / 2

        # eticheta din stânga: titlul și organizația
        p.setFont(normal)
        p.setPen(QColor(tokens["text"]))
        width = x0 - T.px(14)
        title = p.fontMetrics().elidedText(e.name, Qt.TextElideMode.ElideRight, width)
        p.drawText(QRectF(0, y + T.px(3), width, self.row_h / 2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, title)
        if e.organisation and e.organisation != e.name:
            p.setFont(small)
            p.setPen(QColor(tokens["muted"]))
            org = p.fontMetrics().elidedText(e.organisation, Qt.TextElideMode.ElideRight, width)
            p.drawText(QRectF(0, mid + T.px(1), width, self.row_h / 2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, org)

        tip = "\n".join(v for v in (e.title, e.organisation) if v) + f"\n{iv.label()}"
        if iv.point:  # anul absolvirii: romb
            cx, r = x_of(iv.start + 0.5), T.px(7)
            p.setPen(QPen(foreground, 1.2))
            p.setBrush(background)
            p.drawPolygon(QPolygonF([QPointF(cx, mid - r), QPointF(cx + r, mid), QPointF(cx, mid + r), QPointF(cx - r, mid)]))
            p.setFont(small)
            p.setPen(QColor(tokens["muted"]))
            p.drawText(QRectF(cx + r + T.px(4), mid - T.px(8), T.px(120), T.px(16)),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, month_label(iv.start, iv.approx_start))
            self.hits.append((QRectF(cx - r, mid - r, 2 * r, 2 * r), tip + "\n(o singură dată: absolvirea)"))
            return

        bar_h = T.px(20)
        rect = QRectF(x_of(iv.start), mid - bar_h / 2, max((iv.end - iv.start) * mw, T.px(3)), bar_h)
        p.setPen(QPen(foreground, 1))
        p.setBrush(background)
        p.drawRoundedRect(rect, T.px(4), T.px(4))
        # suprapuneri: hașură peste porțiunea comună
        for o in overlaps:
            part = QRectF(x_of(o.start), rect.top(), (o.end - o.start) * mw, rect.height())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(tokens["danger"]), Qt.BrushStyle.BDiagPattern))
            p.drawRect(part)
            self.hits.append((part, overlap_text(o)))
        # capetele cunoscute doar ca an se estompează
        fade = min(T.px(14), rect.width() / 3)
        surface = QColor(tokens["surface"])
        clear = QColor(surface)
        clear.setAlpha(0)
        for approx, x_from, x_to in ((iv.approx_start, rect.left() + fade, rect.left()),
                                     (iv.approx_end and not iv.ongoing, rect.right() - fade, rect.right())):
            if approx:
                gradient = QLinearGradient(x_from, 0, x_to, 0)
                gradient.setColorAt(0, clear)
                gradient.setColorAt(1, surface)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(gradient)
                p.drawRect(QRectF(min(x_from, x_to), rect.top() - 1, fade + 1, rect.height() + 2))
        if iv.ongoing:  # continuă: săgeată spre dreapta
            r = rect.right()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(foreground)
            p.drawPolygon(QPolygonF([QPointF(r + T.px(2), mid - T.px(5)), QPointF(r + T.px(9), mid),
                                     QPointF(r + T.px(2), mid + T.px(5))]))
        duration = format_months(iv.months)
        p.setFont(small)
        if p.fontMetrics().horizontalAdvance(duration) + T.px(12) < rect.width():
            p.setPen(foreground)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, duration)
        about = " (aproximativ)" if iv.approx_start or iv.approx_end else ""
        self.hits.append((rect, f"{tip}  ·  {duration}{about}"))

    # -- mouse ---------------------------------------------------------------- #
    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        # ultimul element desenat este deasupra (suprapunerile peste bare, barele peste pauze)
        text = next((t for rect, t in reversed(self.hits) if rect.contains(pos)), "")
        if text:
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        else:
            QToolTip.hideText()


# --------------------------------------------------------------------------- #
# Pagina
# --------------------------------------------------------------------------- #
class TimelinePage(QWidget):
    STATS = (
        ("total", "Experiență totală"),
        ("jobs", "Locuri de muncă"),
        ("gaps", "Pauze > 6 luni"),
        ("overlaps", "Suprapuneri"),
    )

    def __init__(self):
        super().__init__()
        self.theme = "light"
        self.timeline: Timeline | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ScrollBody")
        column = QVBoxLayout(body)
        column.setContentsMargins(20, 20, 20, 20)
        column.setSpacing(14)
        scroll.setWidget(body)
        outer.addWidget(scroll)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.stat_values: dict[str, QLabel] = {}
        for key, title in self.STATS:
            tile = QFrame()
            tile.setObjectName("Stat")
            box = QVBoxLayout(tile)
            box.setContentsMargins(16, 12, 16, 12)
            box.setSpacing(0)
            self.stat_values[key] = _label("–", "StatValue")
            box.addWidget(self.stat_values[key])
            box.addWidget(_label(title, "StatLabel"))
            stats.addWidget(tile, 1)
        column.addLayout(stats)

        chart_card, chart_box = _card("Cronologie")
        self.legend = _label("", "Hint", wrap=True)
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        chart_box.addWidget(self.legend)
        self.chart_scroll = QScrollArea()
        self.chart_scroll.setWidgetResizable(True)
        self.chart_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chart_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gantt = GanttView()
        self.chart_scroll.setWidget(self.gantt)
        # fundalul cardului, nu gri (setWidget pornește autoFillBackground)
        self.chart_scroll.viewport().setAutoFillBackground(False)
        self.gantt.setAutoFillBackground(False)
        chart_box.addWidget(self.chart_scroll)
        self.empty = _label("", "Hint", wrap=True)
        chart_box.addWidget(self.empty)
        column.addWidget(chart_card)

        notes_card, self.notes = _card("Observații")
        self.notes_body = QVBoxLayout()
        self.notes_body.setSpacing(6)
        self.notes.addLayout(self.notes_body)
        column.addWidget(notes_card)
        column.addStretch(1)

    def show_result(self, result: Result, theme: str) -> None:
        self.timeline = build_timeline(result.data)
        self.theme = theme
        tl = self.timeline
        jobs = [e for e in tl.entries if e.kind == "experience"]
        self.stat_values["total"].setText(format_months(tl.total_experience) if tl.jobs else "–")
        self.stat_values["jobs"].setText(str(len(jobs)))
        self.stat_values["gaps"].setText(str(len(tl.gaps)))
        self.stat_values["overlaps"].setText(str(len(tl.overlaps)))

        has_chart = bool(tl.dated)
        self.chart_scroll.setVisible(has_chart)
        self.legend.setVisible(has_chart)
        self.empty.setVisible(not has_chart)
        self.empty.setText(
            "Nicio perioadă cu dată completă în acest CV, deci nu există nimic de așezat pe axă. "
            "Perioadele găsite sunt enumerate mai jos."
        )
        self.gantt.set_timeline(tl, theme)
        self.chart_scroll.setFixedHeight(self.gantt.content_height() + T.px(14) if has_chart else 0)

        while self.notes_body.count():
            item = self.notes_body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        notes = observations(tl) or ["Nicio pauză mai lungă de 6 luni și niciun loc de muncă suprapus."]
        for note in notes:
            self.notes_body.addWidget(_label("•  " + note, wrap=True))
        self._paint_legend()

    def apply_theme(self, theme: str) -> None:
        self.theme = theme
        self.gantt.set_theme(theme)
        if self.timeline is not None:
            self.chart_scroll.setFixedHeight(self.gantt.content_height() + T.px(14) if self.timeline.dated else 0)
        self._paint_legend()

    def _paint_legend(self) -> None:
        tokens = T.THEMES[self.theme]

        def swatch(color: str, text: str, mark: str = "■") -> str:
            return f'<span style="color:{color}; font-size:large">{mark}</span>&nbsp;{html.escape(text)}'

        parts = [
            swatch(T.field_colors("experience", self.theme)[0], "Experiență"),
            swatch(T.field_colors("education", self.theme)[0], "Studii"),
            swatch(T.field_colors("education", self.theme)[0], "Absolvire (un singur an)", "◆"),
            swatch(tokens["danger"], "Pauză mai lungă de 6 luni"),
            swatch(tokens["danger"], "Suprapunere", "▨"),
            swatch(tokens["accent"], "azi", "┆"),
        ]
        self.legend.setText("&nbsp;&nbsp;&nbsp;&nbsp;".join(parts) + "&nbsp;&nbsp;&nbsp;&nbsp;"
                            + html.escape("Capetele estompate: perioada are doar anul."))
