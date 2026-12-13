"""Pagina „Etape analiză”: cum vede parserul CV-ul, pas cu pas.

Cinci etape (citire, normalizare, secțiuni, expresii, date), parcurse cu săgețile, cu
butoanele sau automat („Prezentare”). La intrarea într-o etapă, evidențierile apar de sus
în jos, ca și cum parserul ar parcurge textul. Calculele sunt în ``pipeline.py``.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .export import to_json
from .extractor import Result
from .pipeline import STAGES, diff_ranges, html_ranges, normalization_report, reader_note, stage_stats

SECTION_NAMES = {
    "experience": "Experiență", "education": "Educație", "languages": "Limbi", "skills": "Competențe",
    "projects": "Proiecte", "summary": "Profil", "certifications": "Certificări", "personal": "Date personale",
    "other": "Altele",
}
AUTOPLAY_MS = 4500  # cât stă „Prezentarea” la fiecare etapă
REVEAL_MS = 900  # cât durează apariția evidențierilor


def _mono() -> QFont:
    families = set(QFontDatabase.families())
    family = next((f for f in ("Cascadia Mono", "Cascadia Code", "Menlo", "Consolas", "Courier New") if f in families), "")
    font = QFont(family) if family else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(T.px(12))
    return font


@dataclass
class Mark:
    start: int
    end: int
    background: QColor
    foreground: QColor | None = None
    full_width: bool = False  # toată lățimea rândurilor (blocurile de secțiune)
    bold: bool = False


@dataclass
class Pane:
    title: str
    text: str
    marks: list[Mark] = field(default_factory=list)


@dataclass
class Stage:
    left: Pane | None
    right: Pane
    chips: list[tuple[str, str, str]]  # (text, fundal, culoarea textului)
    note: str = ""


# --------------------------------------------------------------------------- #
# Componente
# --------------------------------------------------------------------------- #
class HighlightView(QPlainTextEdit):
    """Text needitabil cu porțiuni colorate; ``reveal`` (0–1) arată doar porțiunile de deasupra."""

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.setObjectName("Flat")
        self.marks: list[Mark] = []
        self._convert = lambda i: i

    def set_pane(self, pane: Pane) -> None:
        text = pane.text
        if all(ord(c) <= 0xFFFF for c in text):  # Qt numără în UTF-16, Python în caractere
            self._convert = lambda i: i
        else:
            offsets = [0]
            for c in text:
                offsets.append(offsets[-1] + (2 if ord(c) > 0xFFFF else 1))
            self._convert = lambda i: offsets[min(i, len(text))]
        self.setFont(_mono())
        self.setPlainText(text)
        self.marks = pane.marks
        self.reveal(1.0)

    def reveal(self, fraction: float) -> None:
        limit = fraction * max(len(self.toPlainText()), 1)
        selections = []
        for mark in self.marks:
            if mark.start > limit:
                continue
            cursor = QTextCursor(self.document())
            cursor.setPosition(self._convert(mark.start))
            cursor.setPosition(self._convert(mark.end), QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setBackground(mark.background)
            if mark.foreground is not None:
                fmt.setForeground(mark.foreground)
            if mark.bold:
                fmt.setFontWeight(QFont.Weight.Bold)
            if mark.full_width:
                fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format = fmt
            selections.append(selection)
        self.setExtraSelections(selections)


class Stepper(QWidget):
    """Cercuri numerotate unite de o linie; cel curent este plin. Un clic alege etapa."""

    clicked = Signal(int)

    def __init__(self, titles: list[str]):
        super().__init__()
        self.titles = titles
        self.current = 0
        self.theme = "light"
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(T.px(600), T.px(66))

    def minimumSizeHint(self) -> QSize:
        return QSize(T.px(420), T.px(66))

    def set_current(self, index: int) -> None:
        self.current = index
        self.update()

    def _centers(self) -> list[QPointF]:
        n = len(self.titles)
        step = self.width() / n
        return [QPointF(step * (i + 0.5), T.px(20)) for i in range(n)]

    def paintEvent(self, event) -> None:
        tokens = T.THEMES[self.theme]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        centers, r = self._centers(), T.px(15)
        accent, border = QColor(tokens["accent"]), QColor(tokens["borderStrong"])
        for i, (a, b) in enumerate(zip(centers, centers[1:])):
            p.setPen(QPen(accent if i < self.current else border, T.px(2)))
            p.drawLine(QPointF(a.x() + r, a.y()), QPointF(b.x() - r, b.y()))
        number_font, title_font = QFont(), QFont()
        number_font.setPixelSize(T.px(13))
        number_font.setBold(True)
        title_font.setPixelSize(T.px(12))
        for i, (center, title) in enumerate(zip(centers, self.titles)):
            done, active = i < self.current, i == self.current
            if active:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(accent)
            elif done:
                p.setPen(QPen(accent, T.px(2)))
                p.setBrush(QColor(tokens["chipBg"]))
            else:
                p.setPen(QPen(border, T.px(2)))
                p.setBrush(QColor(tokens["surface"]))
            p.drawEllipse(center, r, r)
            p.setFont(number_font)
            p.setPen(QColor("#FFFFFF") if active else QColor(tokens["accentText"] if done else tokens["muted"]))
            p.drawText(QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, str(i + 1))
            p.setFont(title_font)
            p.setPen(QColor(tokens["text"] if active else tokens["muted"]))
            p.drawText(QRectF(center.x() - T.px(70), center.y() + r + T.px(4), T.px(140), T.px(20)),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, title)
        p.end()

    def mousePressEvent(self, event) -> None:
        centers = self._centers()
        x = event.position().x()
        nearest = min(range(len(centers)), key=lambda i: abs(centers[i].x() - x))
        self.clicked.emit(nearest)


def _pane_card(title: str) -> tuple[QFrame, QLabel, HighlightView]:
    card = QFrame()
    card.setObjectName("Card")
    box = QVBoxLayout(card)
    box.setContentsMargins(16, 14, 16, 16)
    box.setSpacing(8)
    heading = QLabel(title.upper())
    heading.setObjectName("CardTitle")
    box.addWidget(heading)
    view = HighlightView()
    box.addWidget(view, 1)
    return card, heading, view


# --------------------------------------------------------------------------- #
# Pagina
# --------------------------------------------------------------------------- #
class PipelinePage(QWidget):
    def __init__(self):
        super().__init__()
        self.result: Result | None = None
        self.theme = "light"
        self.index = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # săgețile stânga / dreapta schimbă etapa
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        top = QFrame()
        top.setObjectName("Card")
        top_box = QVBoxLayout(top)
        top_box.setContentsMargins(18, 14, 18, 14)
        top_box.setSpacing(10)
        self.stepper = Stepper([title for _key, title, _text in STAGES])
        self.stepper.clicked.connect(self.go)
        top_box.addWidget(self.stepper)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.title = QLabel("")
        self.title.setObjectName("SettingTitle")
        row.addWidget(self.title, 1)
        self.prev_button = self._button("◀  Înapoi", "Etapa anterioară (săgeata stânga)")
        self.next_button = self._button("Înainte  ▶", "Etapa următoare (săgeata dreapta)")
        self.play_button = self._button("▶  Prezentare", "Trece singur prin toate etapele")
        self.play_button.setObjectName("Primary")
        for button in (self.prev_button, self.next_button, self.play_button):
            row.addWidget(button)
        top_box.addLayout(row)
        self.explanation = QLabel("")
        self.explanation.setObjectName("Hint")
        self.explanation.setWordWrap(True)
        self.explanation.setTextFormat(Qt.TextFormat.PlainText)  # „<script>” din text nu este tag
        top_box.addWidget(self.explanation)
        self.chips = QLabel("")
        self.chips.setWordWrap(True)
        self.chips.setTextFormat(Qt.TextFormat.RichText)
        top_box.addWidget(self.chips)
        layout.addWidget(top)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(16)
        self.splitter.setChildrenCollapsible(False)
        self.left_card, self.left_title, self.left_view = _pane_card("")
        self.right_card, self.right_title, self.right_view = _pane_card("")
        self.splitter.addWidget(self.left_card)
        self.splitter.addWidget(self.right_card)
        layout.addWidget(self.splitter, 1)

        self.prev_button.clicked.connect(lambda: self.go(self.index - 1))
        self.next_button.clicked.connect(lambda: self.go(self.index + 1))
        self.play_button.clicked.connect(self.toggle_play)
        self.timer = QTimer(self)
        self.timer.setInterval(AUTOPLAY_MS)
        self.timer.timeout.connect(self._tick)
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(REVEAL_MS)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self.animation.valueChanged.connect(self._reveal)

    def _button(self, text: str, tip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Secondary")
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # -- navigare ------------------------------------------------------------- #
    def show_result(self, result: Result, theme: str) -> None:
        self.result, self.theme = result, theme
        self._stop()
        self.go(0)

    def apply_theme(self, theme: str) -> None:
        self.theme = theme
        self.stepper.theme = theme
        self.stepper.update()
        if self.result:
            self._render(animate=False)

    def go(self, index: int) -> None:
        if not self.result:
            return
        self.index = min(max(index, 0), len(STAGES) - 1)
        self._render(animate=True)

    def toggle_play(self) -> None:
        if self.timer.isActive():
            self._stop()
            return
        if self.index == len(STAGES) - 1:
            self.go(0)
        self.timer.start()
        self.play_button.setText("■  Oprește")

    def _stop(self) -> None:
        self.timer.stop()
        self.play_button.setText("▶  Prezentare")

    def _tick(self) -> None:
        if self.index >= len(STAGES) - 1:
            self._stop()
            return
        self.go(self.index + 1)
        if self.index == len(STAGES) - 1:
            self._stop()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            self.go(self.index + 1)
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_PageUp):
            self.go(self.index - 1)
        else:
            super().keyPressEvent(event)

    # -- afișarea unei etape -------------------------------------------------- #
    def _render(self, animate: bool) -> None:
        key, title, text = STAGES[self.index]
        stage = getattr(self, f"_stage_{key}")()
        self.stepper.theme = self.theme
        self.stepper.set_current(self.index)
        self.title.setText(f"{self.index + 1}. {title}")
        self.explanation.setText(text + (f" {stage.note}" if stage.note else ""))
        self.chips.setText("&nbsp; ".join(
            f'<span style="background:{bg}; color:{fg};">&nbsp;{html.escape(t)}&nbsp;</span>' for t, bg, fg in stage.chips
        ))
        self.prev_button.setEnabled(self.index > 0)
        self.next_button.setEnabled(self.index < len(STAGES) - 1)
        self.left_card.setVisible(stage.left is not None)
        if stage.left is not None:
            self.left_title.setText(stage.left.title.upper())
            self.left_view.set_pane(stage.left)
        self.right_title.setText(stage.right.title.upper())
        self.right_view.set_pane(stage.right)
        if animate:
            self.animation.stop()
            self._reveal(0.0)
            self.animation.start()

    def _reveal(self, value) -> None:
        self.left_view.reveal(float(value))
        self.right_view.reveal(float(value))

    # -- conținutul etapelor -------------------------------------------------- #
    def _colors(self):
        tokens = T.THEMES[self.theme]
        danger = QColor(tokens["danger"])
        red = QColor(danger)
        red.setAlpha(70)
        green_bg, green_fg = T.field_colors("date", self.theme)
        return tokens, red, danger, QColor(green_bg), QColor(green_fg)

    def _stat_chips(self, key: str) -> list[tuple[str, str, str]]:
        tokens = T.THEMES[self.theme]
        return [(s, tokens["chipBg"], tokens["chipText"]) for s in stage_stats(self.result)[key]]

    def _span_marks(self) -> list[Mark]:
        marks = []
        for span in self.result.spans:
            background, foreground = T.field_colors(span.field, self.theme)
            marks.append(Mark(span.start, span.end, QColor(background), QColor(foreground)))
        return marks

    def _stage_read(self) -> Stage:
        r = self.result
        path = Path(r.source)
        note = reader_note(r.source)
        chips = self._stat_chips("read")
        if path.suffix.lower() in (".html", ".htm"):
            tokens, red, danger, _, _ = self._colors()
            source = path.read_text(encoding="utf-8", errors="replace")
            link_bg, link_fg = T.field_colors("contact", self.theme)
            styles = {
                "comment": (red, danger), "hidden": (red, danger),
                "tag": (QColor(tokens["hover"]), QColor(tokens["muted"])),
                "href": (QColor(link_bg), QColor(link_fg)),
            }
            marks = [Mark(s, e, *styles[kind]) for s, e, kind in html_ranges(source)]
            counts = {}
            for *_, kind in html_ranges(source):
                counts[kind] = counts.get(kind, 0) + 1
            labels = {"comment": "comentarii eliminate", "hidden": "blocuri <script>/<style> eliminate",
                      "href": "adrese păstrate din href", "tag": "taguri"}
            chips += [(f"{labels[k]}: {n}", tokens["hover"], tokens["text"]) for k, n in counts.items()]
            return Stage(Pane("Sursa HTML (fișierul)", source, marks), Pane("Text citit", r.raw), chips, note)
        return Stage(None, Pane("Text citit din fișier", r.raw), chips, note)

    def _stage_normalize(self) -> Stage:
        r = self.result
        tokens, red, danger, green_bg, green_fg = self._colors()
        removed, changed = diff_ranges(r.raw, r.text)
        left = Pane("Înainte: textul citit (roșu = eliminat sau înlocuit)", r.raw,
                    [Mark(s, e, red, danger) for s, e in removed])
        right = Pane("După normalizare (verde = înlocuit)", r.text, [Mark(s, e, green_bg, green_fg) for s, e in changed])
        chips = self._stat_chips("normalize")
        rules = normalization_report(r.raw)
        chips += [(f"{label}: {n}", tokens["hover"], tokens["text"]) for label, n in rules]
        if not rules and not removed:
            chips.append(("textul era deja curat: nicio schimbare", tokens["hover"], tokens["muted"]))
        return Stage(left, right, chips)

    def _stage_sections(self) -> Stage:
        r = self.result
        tokens = T.THEMES[self.theme]
        tints = []
        for alpha in (22, 44):  # blocuri alternative, în culoarea de accent
            tint = QColor(tokens["accent"])
            tint.setAlpha(alpha)
            tints.append(tint)
        title_bg, title_fg = QColor(tokens["accent"]), QColor("#FFFFFF")
        marks = []
        if r.sections and r.sections[0].start > 0:
            header = QColor(T.field_colors("name", self.theme)[0])
            header.setAlpha(90)
            marks.append(Mark(0, r.sections[0].start, header, full_width=True))
        for i, sec in enumerate(r.sections):
            marks.append(Mark(sec.start, max(sec.end - 1, sec.start + 1), tints[i % 2], full_width=True))
        for sec in r.sections:  # titlurile, deasupra blocurilor
            marks.append(Mark(sec.start, sec.body_start, title_bg, title_fg, bold=True))
        chips = self._stat_chips("sections")
        if r.sections and r.sections[0].start > 0:
            chips.append(("antet (înaintea primului titlu)", T.field_colors("name", self.theme)[0],
                          T.field_colors("name", self.theme)[1]))
        chips += [(f"{SECTION_NAMES.get(s.kind, s.kind)} ← „{s.title}”", tokens["hover"], tokens["text"]) for s in r.sections]
        if not r.sections:
            chips.append(("niciun titlu de secțiune recunoscut", tokens["hover"], tokens["muted"]))
        return Stage(None, Pane("Textul normalizat, împărțit în secțiuni", r.text, marks), chips)

    def _stage_matches(self) -> Stage:
        r = self.result
        chips = self._stat_chips("matches")
        counts = {}
        for span in r.spans:
            counts[span.field] = counts.get(span.field, 0) + 1
        for field_key, (label, _light, _dark) in T.FIELDS.items():
            if counts.get(field_key):
                bg, fg = T.field_colors(field_key, self.theme)
                chips.append((f"{label}: {counts[field_key]}", bg, fg))
        return Stage(None, Pane("Potrivirile tuturor expresiilor", r.text, self._span_marks()), chips)

    def _stage_data(self) -> Stage:
        r = self.result
        d = r.data
        tokens = T.THEMES[self.theme]
        chips = self._stat_chips("data")
        for label, n in (("experiență", len(d.experience)), ("studii", len(d.education)),
                         ("limbi", len(d.languages)), ("competențe", len(d.skills))):
            chips.append((f"{label}: {n}", tokens["hover"], tokens["text"]))
        return Stage(Pane("Text cu potriviri", r.text, self._span_marks()), Pane("CVData (JSON)", to_json(d)), chips)
