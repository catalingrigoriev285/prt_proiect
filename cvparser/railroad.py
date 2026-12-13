"""Diagrama „railroad” a unei expresii regulate, desenată cu QPainter.

Arborele vine din ``regex_ast`` (sursă -> atomi -> arbore -> simplificare). Aici fiecare nod
devine un element cu lățime și înălțime măsurate față de linia pe care „merge” potrivirea:

- textul exact și clasele de caractere sunt căsuțe pe linie;
- o alternativă pune variantele una sub alta;
- ``?`` adaugă o linie care ocolește elementul, iar ``+``, ``*``, ``{m,n}`` o buclă de întoarcere;
- grupurile cu nume și verificările înainte / înapoi sunt chenare punctate, cu eticheta deasupra.

Elementele sunt întâi măsurate, apoi așezate (coordonate absolute), apoi desenate; pozițiile
așezate sunt folosite și pentru a afla nodul de sub mouse.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

from . import regex_ast as R
from . import theme as T

# Dimensiuni în pixeli logici, înainte de mărire (zoom și mărimea interfeței).
BOX_H = 24  # înălțimea unei căsuțe
PAD_X = 8  # spațiul dintre text și marginea căsuței
GAP = 12  # linia dintre două elemente alăturate
ARC = 10  # raza curbelor
VS = 10  # spațiul vertical dintre variante
FRAME_PAD = 8  # spațiul din interiorul unui chenar
LABEL_H = 16  # rândul etichetei de deasupra unui chenar
WORD_LINE = 16  # un rând din lista de variante
MARGIN = 18  # marginea din jurul diagramei
MAX_TEXT = 42  # textul mai lung dintr-o căsuță este scurtat


def _fonts() -> tuple[QFont, QFont]:
    families = set(QFontDatabase.families())
    family = next((f for f in ("Cascadia Mono", "Cascadia Code", "Menlo", "Consolas", "Courier New") if f in families), "")
    mono = QFont(family) if family else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    mono.setStyleHint(QFont.StyleHint.Monospace)
    mono.setPixelSize(12)
    small = QFont()
    small.setPixelSize(11)
    return mono, small


def _short(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


@dataclass
class Colors:
    track: QColor
    text: QColor
    muted: QColor
    literal_bg: QColor
    literal_fg: QColor
    class_bg: QColor
    class_fg: QColor
    surface: QColor
    border: QColor
    accent: QColor
    look: QColor
    danger: QColor

    @classmethod
    def for_theme(cls, theme: str, field: str) -> "Colors":
        t = T.THEMES[theme]
        background, foreground = T.field_colors(field, theme)
        return cls(
            track=QColor(t["muted"]), text=QColor(t["text"]), muted=QColor(t["muted"]),
            literal_bg=QColor(background), literal_fg=QColor(foreground),
            class_bg=QColor(t["chipBg"]), class_fg=QColor(t["chipText"]),
            surface=QColor(t["surface"]), border=QColor(t["borderStrong"]),
            accent=QColor(t["accent"]), look=QColor(t["accentText"]), danger=QColor(t["danger"]),
        )


class Context:
    """Ce trebuie știut la desenare: fonturi, culori, pictorul."""

    def __init__(self, mono: QFont, small: QFont):
        self.mono, self.small = mono, small
        self.fm_mono, self.fm_small = QFontMetricsF(mono), QFontMetricsF(small)
        self.painter: QPainter | None = None
        self.colors: Colors | None = None

    def track_pen(self) -> QPen:
        pen = QPen(self.colors.track, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        return pen

    def line(self, x1: float, y1: float, x2: float, y2: float) -> None:
        if x1 == x2 and y1 == y2:
            return
        self.painter.setPen(self.track_pen())
        self.painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def path(self, path: QPainterPath) -> None:
        self.painter.setPen(self.track_pen())
        self.painter.setBrush(Qt.BrushStyle.NoBrush)
        self.painter.drawPath(path)


# --------------------------------------------------------------------------- #
# Elementele diagramei
# --------------------------------------------------------------------------- #
class Item:
    """Un element: ``w`` lățimea, ``up`` / ``down`` cât se întinde deasupra / sub linie."""

    w: float = 0
    up: float = 0
    down: float = 0
    node: R.Node | None = None

    def place(self, x: float, y: float, hits: list) -> None:
        self.x, self.y = x, y
        if self.node is not None:
            hits.append((QRectF(x, y - self.up, self.w, self.up + self.down), self.node))

    def paint(self, ctx: Context) -> None:
        raise NotImplementedError


class Cap(Item):
    """Începutul sau sfârșitul diagramei."""

    def __init__(self):
        self.w, self.up, self.down = 14, 8, 8

    def paint(self, ctx: Context) -> None:
        p = ctx.painter
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ctx.colors.track)
        p.drawEllipse(QPointF(self.x + 7, self.y), 5, 5)


class Box(Item):
    """O căsuță cu text: text exact, clasă de caractere, ancoră, referință."""

    def __init__(self, node: R.Node, text: str, style: str, ctx: Context):
        self.node, self.text, self.style = node, _short(text), style
        font_metrics = ctx.fm_small if style in ("anchor", "backref") else ctx.fm_mono
        self.w = max(font_metrics.horizontalAdvance(self.text) + 2 * PAD_X, BOX_H)
        self.up = self.down = BOX_H / 2

    def paint(self, ctx: Context) -> None:
        p, c = ctx.painter, ctx.colors
        rect = QRectF(self.x, self.y - BOX_H / 2, self.w, BOX_H)
        if self.style == "literal":
            p.setPen(QPen(c.literal_fg, 1))
            p.setBrush(c.literal_bg)
            p.drawRoundedRect(rect, 6, 6)
            p.setPen(c.literal_fg)
            p.setFont(ctx.mono)
        elif self.style == "class":
            p.setPen(QPen(c.class_fg, 1))
            p.setBrush(c.class_bg)
            p.drawRect(rect)
            p.setPen(c.class_fg)
            p.setFont(ctx.mono)
        else:  # ancoră / referință: pilulă cu contur
            p.setPen(QPen(c.accent if self.style == "backref" else c.border, 1.2))
            p.setBrush(c.surface)
            p.drawRoundedRect(rect, BOX_H / 2, BOX_H / 2)
            p.setPen(c.text if self.style == "backref" else c.muted)
            p.setFont(ctx.small)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text)


class Words(Item):
    """O listă lungă de variante (luni, tehnologii): primele câteva și câte mai sunt."""

    def __init__(self, node: R.WordList, ctx: Context):
        self.node = node
        shown = [_short(w) for w in node.words[: R.WORDLIST_SHOWN]]
        rest = len(node.words) - len(shown)
        self.lines = shown + ([f"… încă {rest}"] if rest else [])
        self.title = f"una dintre {len(node.words)}"
        width = max(ctx.fm_mono.horizontalAdvance(line) for line in self.lines)
        self.w = max(width + 2 * PAD_X, ctx.fm_small.horizontalAdvance(self.title) + 4)
        self.box_h = len(self.lines) * WORD_LINE + 8
        self.up = self.box_h / 2 + LABEL_H
        self.down = self.box_h / 2

    def paint(self, ctx: Context) -> None:
        p, c = ctx.painter, ctx.colors
        top = self.y - self.box_h / 2
        p.setPen(QPen(c.literal_fg, 1))
        p.setBrush(c.literal_bg)
        p.drawRoundedRect(QRectF(self.x, top, self.w, self.box_h), 6, 6)
        p.setFont(ctx.small)
        p.setPen(c.muted)
        p.drawText(QRectF(self.x, top - LABEL_H, self.w, LABEL_H), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)
        p.setFont(ctx.mono)
        for i, line in enumerate(self.lines):
            more = line.startswith("… încă")
            p.setPen(c.muted if more else c.literal_fg)
            p.drawText(
                QRectF(self.x + PAD_X, top + 4 + i * WORD_LINE, self.w - 2 * PAD_X, WORD_LINE),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line,
            )


class Seq(Item):
    def __init__(self, items: list[Item], node: R.Node | None = None):
        self.items, self.node = items, None  # o secvență nu are explicație proprie
        if not items:
            self.w, self.up, self.down = 2 * GAP, 0, 0
            return
        self.w = sum(i.w for i in items) + GAP * (len(items) - 1)
        self.up = max(i.up for i in items)
        self.down = max(i.down for i in items)

    def place(self, x, y, hits):
        super().place(x, y, hits)
        for item in self.items:
            item.place(x, y, hits)
            x += item.w + GAP

    def paint(self, ctx):
        if not self.items:
            ctx.line(self.x, self.y, self.x + self.w, self.y)
            return
        for n, item in enumerate(self.items):
            item.paint(ctx)
            if n + 1 < len(self.items):
                ctx.line(item.x + item.w, self.y, item.x + item.w + GAP, self.y)


class Choice(Item):
    """Variantele, una sub alta; prima stă pe linia principală."""

    def __init__(self, options: list[Item], node: R.Node):
        self.options, self.node = options, node
        self.inner = max(o.w for o in options)
        self.w = self.inner + 4 * ARC
        self.up = options[0].up
        self.offsets = [0.0]
        for prev, cur in zip(options, options[1:]):
            self.offsets.append(self.offsets[-1] + max(prev.down + VS + cur.up, 2 * ARC))
        self.down = self.offsets[-1] + options[-1].down

    def place(self, x, y, hits):
        super().place(x, y, hits)
        for option, dy in zip(self.options, self.offsets):
            option.place(x + 2 * ARC, y + dy, hits)

    def paint(self, ctx):
        x, y, right = self.x, self.y, self.x + 2 * ARC + self.inner
        for option, dy in zip(self.options, self.offsets):
            option.paint(ctx)
            oy = y + dy
            if dy == 0:
                ctx.line(x, y, x + 2 * ARC, y)
                ctx.line(option.x + option.w, y, x + self.w, y)
                continue
            path = QPainterPath(QPointF(x, y))
            path.quadTo(x + ARC, y, x + ARC, y + ARC)
            path.lineTo(x + ARC, oy - ARC)
            path.quadTo(x + ARC, oy, x + 2 * ARC, oy)
            path.moveTo(option.x + option.w, oy)
            path.lineTo(right, oy)
            path.quadTo(right + ARC, oy, right + ARC, oy - ARC)
            path.lineTo(right + ARC, y + ARC)
            path.quadTo(right + ARC, y, right + 2 * ARC, y)
            ctx.path(path)


class Optional(Item):
    """Elementul poate lipsi: o linie îl ocolește pe deasupra."""

    def __init__(self, child: Item, node: R.Node | None = None):
        self.child, self.node = child, node
        self.w = child.w + 4 * ARC
        self.bypass = max(child.up + VS, 2 * ARC)
        self.up, self.down = self.bypass, child.down

    def place(self, x, y, hits):
        super().place(x, y, hits)
        self.child.place(x + 2 * ARC, y, hits)

    def paint(self, ctx):
        x, y, w, b = self.x, self.y, self.w, self.bypass
        ctx.line(x, y, x + 2 * ARC, y)
        self.child.paint(ctx)
        ctx.line(x + 2 * ARC + self.child.w, y, x + w, y)
        path = QPainterPath(QPointF(x, y))
        path.quadTo(x + ARC, y, x + ARC, y - ARC)
        path.lineTo(x + ARC, y - b + ARC)
        path.quadTo(x + ARC, y - b, x + 2 * ARC, y - b)
        path.lineTo(x + w - 2 * ARC, y - b)
        path.quadTo(x + w - ARC, y - b, x + w - ARC, y - b + ARC)
        path.lineTo(x + w - ARC, y - ARC)
        path.quadTo(x + w - ARC, y, x + w, y)
        ctx.path(path)


class Loop(Item):
    """Elementul se repetă: bucla de dedesubt se întoarce la începutul lui."""

    MARGIN = ARC + 4

    def __init__(self, child: Item, text: str, ctx: Context, node: R.Node | None = None):
        self.child, self.text, self.node = child, text, node
        self.label_w = ctx.fm_small.horizontalAdvance(text) + 8 if text else 0
        self.w = max(child.w, self.label_w) + 2 * self.MARGIN
        self.loop = max(child.down + VS, 2 * ARC)
        self.up = child.up
        self.down = self.loop + (LABEL_H if text else 0)

    def place(self, x, y, hits):
        super().place(x, y, hits)
        self.child.place(x + (self.w - self.child.w) / 2, y, hits)

    def paint(self, ctx):
        p, c = ctx.painter, ctx.colors
        x, y, d = self.x, self.y, self.loop
        left, right = self.child.x, self.child.x + self.child.w
        ctx.line(x, y, left, y)
        self.child.paint(ctx)
        ctx.line(right, y, x + self.w, y)
        path = QPainterPath(QPointF(right, y))
        path.quadTo(right + ARC, y, right + ARC, y + ARC)
        path.lineTo(right + ARC, y + d - ARC)
        path.quadTo(right + ARC, y + d, right, y + d)
        path.lineTo(left, y + d)
        path.quadTo(left - ARC, y + d, left - ARC, y + d - ARC)
        path.lineTo(left - ARC, y + ARC)
        path.quadTo(left - ARC, y, left, y)
        ctx.path(path)
        # săgeata arată direcția de întoarcere
        mid = (left + right) / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c.track)
        p.drawPolygon(QPolygonF([QPointF(mid - 4, y + d), QPointF(mid + 3, y + d - 4), QPointF(mid + 3, y + d + 4)]))
        if self.text:
            p.setFont(ctx.small)
            p.setPen(c.muted)
            p.drawText(QRectF(x, y + d + 1, self.w, LABEL_H), Qt.AlignmentFlag.AlignCenter, self.text)


class Frame(Item):
    """Grup cu nume, grup numerotat, verificare înainte / înapoi, steaguri: chenar cu etichetă."""

    def __init__(self, child: Item, node: R.Group, title: str, ctx: Context):
        self.child, self.node, self.title = child, node, title
        self.w = max(child.w, ctx.fm_small.horizontalAdvance(title) + 6) + 2 * FRAME_PAD
        self.up = child.up + FRAME_PAD + LABEL_H
        self.down = child.down + FRAME_PAD

    def place(self, x, y, hits):
        super().place(x, y, hits)
        self.child.place(x + (self.w - self.child.w) / 2, y, hits)

    def color(self, ctx: Context) -> QColor:
        kind = self.node.kind
        if kind.startswith("neg_"):
            return ctx.colors.danger
        if kind in ("lookahead", "lookbehind"):
            return ctx.colors.look
        if kind == "flags":
            return ctx.colors.muted
        return ctx.colors.accent

    def paint(self, ctx):
        p = ctx.painter
        color = self.color(ctx)
        rect = QRectF(self.x, self.y - self.up, self.w, self.up + self.down)
        pen = QPen(color, 1.2, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 8, 8)
        p.setFont(ctx.small)
        p.setPen(color)
        p.drawText(
            QRectF(self.x + FRAME_PAD, self.y - self.up + 2, self.w - FRAME_PAD, LABEL_H),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title,
        )
        ctx.line(self.x, self.y, self.child.x, self.y)
        self.child.paint(ctx)
        ctx.line(self.child.x + self.child.w, self.y, self.x + self.w, self.y)


# --------------------------------------------------------------------------- #
# Arbore -> elemente
# --------------------------------------------------------------------------- #
def group_numbers(tree: R.Node) -> dict[int, int]:
    """Numărul fiecărui grup care memorează, în ordinea parantezelor deschise (ca la ``re``)."""
    found: list[R.Group] = []

    def walk(node: R.Node) -> None:
        if isinstance(node, R.Group) and node.kind in ("capture", "named"):
            found.append(node)
        for child in R.children(node):
            walk(child)

    walk(tree)
    return {id(g): n for n, g in enumerate(sorted(found, key=lambda g: g.start), 1)}


class Diagram:
    """Diagrama unei expresii: construită o dată, desenată de câte ori este nevoie."""

    def __init__(self, source: str):
        self.source = source
        self.tree = R.simplify(R.parse(source))
        self.numbers = group_numbers(self.tree)
        self.ctx = Context(*_fonts())
        body = self._build(self.tree)
        self.root = Seq([Cap(), body, Cap()])
        self.width = self.root.w + 2 * MARGIN
        self.height = self.root.up + self.root.down + 2 * MARGIN
        self.hits: list[tuple[QRectF, R.Node]] = []
        self.root.place(MARGIN, MARGIN + self.root.up, self.hits)

    def _build(self, node: R.Node) -> Item:
        ctx = self.ctx
        if isinstance(node, R.Literal):
            return Box(node, R.short_label(node), "literal", ctx)
        if isinstance(node, (R.CharClass, R.Any)):
            return Box(node, R.short_label(node), "class", ctx)
        if isinstance(node, (R.Anchor, R.GlobalFlags)):
            return Box(node, R.short_label(node), "anchor", ctx)
        if isinstance(node, R.Backref):
            return Box(node, R.short_label(node), "backref", ctx)
        if isinstance(node, R.WordList):
            return Words(node, ctx)
        if isinstance(node, R.Sequence):
            return Seq([self._build(n) for n in node.items])
        if isinstance(node, R.Alternation):
            return Choice([self._build(n) for n in node.options], node)
        if isinstance(node, R.Group):
            return Frame(self._build(node.child), node, self.group_title(node), ctx)
        if isinstance(node, R.Repeat):
            return self._repeat(node)
        raise TypeError(f"nod necunoscut: {node!r}")

    def _repeat(self, node: R.Repeat) -> Item:
        child = self._build(node.child)
        low, high = node.min, node.max
        if low == high == 1:
            return child
        if low == 0 and high == 1:
            return Optional(child, node)
        simple = node.raw.rstrip("?") in ("*", "+")
        text = ("cât mai puțin" if node.lazy else "") if simple else R.repeat_title(node)
        if low == 0:  # *, {0,n}: buclă care poate fi și ocolită
            return Optional(Loop(child, text, self.ctx), node)
        return Loop(child, text, self.ctx, node)

    def group_title(self, node: R.Group) -> str:
        if node.kind == "named":
            return f"«{node.name}»  #{self.numbers[id(node)]}"
        if node.kind == "capture":
            return f"grupul #{self.numbers[id(node)]}"
        if node.kind == "flags":
            return R.flag_title(node.flags)
        return R.GROUP_TITLES[node.kind]

    def node_at(self, point: QPointF) -> R.Node | None:
        """Nodul cel mai mic (cel mai adânc) care conține punctul."""
        best, best_area = None, float("inf")
        for rect, node in self.hits:
            if rect.contains(point):
                area = rect.width() * rect.height()
                if area < best_area:
                    best, best_area = node, area
        return best

    def rect_of(self, node: R.Node) -> QRectF | None:
        return next((rect for rect, n in self.hits if n is node), None)

    def paint(self, painter: QPainter, colors: Colors, hover: R.Node | None = None) -> None:
        self.ctx.painter, self.ctx.colors = painter, colors
        self.root.paint(self.ctx)
        rect = self.rect_of(hover) if hover is not None else None
        if rect is not None:
            painter.setPen(QPen(colors.accent, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 7, 7)
        self.ctx.painter = None


# --------------------------------------------------------------------------- #
# Componenta Qt
# --------------------------------------------------------------------------- #
ZOOMS = (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0)


class RailroadView(QWidget):
    """Desenează diagrama; anunță nodul de sub mouse (``hovered``) și clicul pe un nod (``clicked``)."""

    hovered = Signal(object)  # nodul (regex_ast.Node) sau None
    clicked = Signal(object)
    zoom_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.diagram: Diagram | None = None
        self.error = ""
        self.theme, self.field = "light", "contact"
        self.zoom = 1.0
        self._hover: R.Node | None = None
        self._cache: dict[str, Diagram] = {}

    # -- conținut ------------------------------------------------------------- #
    def set_regex(self, source: str, field: str) -> None:
        self.field = field
        self._hover = None
        self.error = ""
        try:
            if source not in self._cache:
                self._cache[source] = Diagram(source)
            self.diagram = self._cache[source]
        except R.RegexSyntaxError as exc:
            self.diagram, self.error = None, f"Expresia nu poate fi desenată: {exc}"
        self._resize()

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self.update()

    def factor(self) -> float:
        return self.zoom * T.get_scale()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = min(max(zoom, ZOOMS[0]), ZOOMS[-1])
        self._resize()
        self.zoom_changed.emit(self.zoom)

    def zoom_in(self) -> None:
        self.set_zoom(next((z for z in ZOOMS if z > self.zoom + 1e-6), ZOOMS[-1]))

    def zoom_out(self) -> None:
        self.set_zoom(next((z for z in reversed(ZOOMS) if z < self.zoom - 1e-6), ZOOMS[0]))

    def fit(self, width: int, height: int) -> None:
        """Mărirea la care diagrama încape în spațiul dat (fără să crească peste 100%)."""
        if not self.diagram:
            return
        scale = T.get_scale()
        zoom = min(width / (self.diagram.width * scale), height / (self.diagram.height * scale), 1.0)
        self.set_zoom(zoom)

    def _resize(self) -> None:
        if self.diagram:
            f = self.factor()
            self.setFixedSize(QSize(int(self.diagram.width * f) + 1, int(self.diagram.height * f) + 1))
        else:
            self.setFixedSize(QSize(T.px(300), T.px(60)))
        self.update()

    # -- desenare ------------------------------------------------------------- #
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        if not self.diagram:
            painter.setPen(QColor(T.THEMES[self.theme]["muted"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.error)
            return
        f = self.factor()
        painter.scale(f, f)
        self.diagram.paint(painter, Colors.for_theme(self.theme, self.field), self._hover)
        painter.end()

    def export_svg(self, path: str, title: str = "") -> None:
        from PySide6.QtSvg import QSvgGenerator

        if not self.diagram:
            return
        width, height = int(self.diagram.width), int(self.diagram.height)
        generator = QSvgGenerator()
        generator.setFileName(path)
        generator.setSize(QSize(width, height))
        generator.setViewBox(QRectF(0, 0, width, height))
        generator.setTitle(title or "Expresie regulată")
        colors = Colors.for_theme(self.theme, self.field)
        painter = QPainter(generator)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(QRectF(0, 0, width, height), colors.surface)
        self.diagram.paint(painter, colors)
        painter.end()

    # -- mouse ---------------------------------------------------------------- #
    def _node_at(self, pos) -> R.Node | None:
        if not self.diagram:
            return None
        f = self.factor()
        return self.diagram.node_at(QPointF(pos.x() / f, pos.y() / f))

    def mouseMoveEvent(self, event) -> None:
        node = self._node_at(event.position())
        if node is self._hover:
            return
        self._hover = node
        self.update()
        self.hovered.emit(node)
        self.setCursor(Qt.CursorShape.PointingHandCursor if isinstance(node, R.Group) else Qt.CursorShape.ArrowCursor)
        if node is None:
            QToolTip.hideText()
            return
        snippet = self.diagram.source[node.start:node.end]
        if len(snippet) > 160:
            snippet = snippet[:159] + "…"
        QToolTip.showText(event.globalPosition().toPoint(), f"{R.describe(node)}\n\n{snippet}", self)

    def leaveEvent(self, event) -> None:
        if self._hover is not None:
            self._hover = None
            self.update()
            self.hovered.emit(None)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._node_at(event.position()))

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            (self.zoom_in if event.angleDelta().y() > 0 else self.zoom_out)()
            event.accept()
        else:
            event.ignore()  # derularea obișnuită rămâne la QScrollArea
