"""Un mic translator pentru expresii regulate: sursă -> atomi lexicali -> arbore sintactic.

Arborele este folosit de ``railroad.py`` pentru diagrama expresiei selectate în interfață.

1. **Analiza lexicală**: expresia ``TOKEN`` (tot o expresie regulată) taie sursa în atomi:
   paranteze, alternative, cuantificatori, clase de caractere, secvențe ``\\x`` etc.
2. **Analiza sintactică**: un parser recursiv descendent, după gramatica

       alternativă := secvență ( "|" secvență )*
       secvență    := ( atom cuantificator? )*
       atom        := grup | clasă | secvență-escape | ancoră | "." | caracter | referință
       grup        := "(" deschidere? alternativă ")"

3. **Verificare**: ``unparse`` reconstruiește sursa din arbore; testele cer ca rezultatul
   să fie identic cu sursa, pentru fiecare expresie din ``patterns.py``.
4. **Simplificare** pentru afișare: caracterele alăturate devin un singur cuvânt, grupurile
   ``(?:…)`` cu un singur element dispar, iar listele lungi de variante devin un singur nod.

Modulul nu depinde de Qt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- #
# Analiza lexicală
# --------------------------------------------------------------------------- #
# Ordinea alternativelor contează: „\1” trebuie recunoscut înainte de „\x”, iar „(?P=nume)”
# înainte de „(”. Ultima alternativă („.”) prinde orice alt caracter, deci atomii acoperă
# toată sursa, fără goluri.
TOKEN = re.compile(
    r"(?P<backref>\\[1-9]\d?|\(\?P=\w+\))"                # \1, (?P=nume)
    r"|(?P<group_open>\("
    r"(?:\?(?:"
    r"P<(?P<name>\w+)>"                                    # (?P<nume>
    r"|(?P<look><[=!]|[=!])"                               # (?=  (?!  (?<=  (?<!
    r"|(?P<flags>[aiLmsux]*(?:-[imsx]+)?):"                # (?:  (?i:  (?-i:
    r"))?)"
    r"|(?P<global_flags>\(\?[aiLmsux]+\))"                 # (?i): steaguri pentru toată expresia
    r"|(?P<group_close>\))"
    r"|(?P<alt>\|)"
    r"|(?P<quant>(?:[*+?]|\{\d+(?:,\d*)?\}|\{,\d+\})\??)"  # * + ? {2} {2,} {2,5} {,5}, plus „?” leneș
    r"|(?P<cls>\[\^?\]?(?:\\.|[^\]\\])*\])"                # [a-z], [^\]\\], []abc]
    r"|(?P<escape>\\.)"                                    # \d \b \. \n
    r"|(?P<anchor>[\^$])"
    r"|(?P<dot>\.)"
    r"|(?P<char>.)",                                       # orice alt caracter
    re.DOTALL,
)

# Atomii care pot fi repetați de un cuantificator.
_REPEATABLE = {"group_open", "cls", "escape", "dot", "char", "backref"}


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int
    name: str = ""   # numele grupului, la (?P<nume>
    look: str = ""   # = ! <= <! la grupurile de căutare înainte / înapoi
    flags: str = ""  # i, -i, ... la (?i:


class RegexSyntaxError(ValueError):
    """Expresie greșită; ``pos`` este poziția din sursă unde a fost observată greșeala."""

    def __init__(self, pos: int, message: str):
        super().__init__(f"{message} (poziția {pos})")
        self.pos = pos
        self.message = message


def tokenize(source: str) -> list[Token]:
    tokens = []
    for m in TOKEN.finditer(source):
        kind = m.lastgroup
        text = m.group()
        if kind == "char" and text == "[":
            raise RegexSyntaxError(m.start(), "„[” fără „]” pereche")
        if kind == "char" and text == "\\":
            raise RegexSyntaxError(m.start(), "„\\” la sfârșitul expresiei")
        tokens.append(
            Token(kind, text, m.start(), m.end(), m.group("name") or "", m.group("look") or "", m.group("flags") or "")
        )
    return tokens


# --------------------------------------------------------------------------- #
# Arborele sintactic
# --------------------------------------------------------------------------- #
@dataclass
class Node:
    start: int
    end: int


@dataclass
class Literal(Node):
    text: str  # textul căutat, așa cum se vede: „.” pentru „\.”
    raw: str   # textul din sursă


@dataclass
class CharClass(Node):
    raw: str  # „[a-z]” sau „\d”


@dataclass
class Anchor(Node):
    raw: str  # ^ $ \b \B \A \Z


@dataclass
class Any(Node):
    pass


@dataclass
class Backref(Node):
    raw: str


@dataclass
class GlobalFlags(Node):
    raw: str


@dataclass
class Sequence(Node):
    items: list[Node] = field(default_factory=list)


@dataclass
class Alternation(Node):
    options: list[Node] = field(default_factory=list)


@dataclass
class Group(Node):
    kind: str   # capture | named | noncapture | flags | lookahead | neg_lookahead | lookbehind | neg_lookbehind
    opening: str  # „(?P<nume>”, „(?:” ...
    child: Node
    name: str = ""
    flags: str = ""


@dataclass
class Repeat(Node):
    child: Node
    raw: str  # cuantificatorul din sursă: „{2,5}?”
    min: int
    max: int | None  # None = oricâte
    lazy: bool = False


@dataclass
class WordList(Node):
    """O listă lungă de variante simple (luni, tehnologii, limbi), afișată ca un singur nod."""

    words: list[str]
    options: list[Node]


_LOOK_KINDS = {"=": "lookahead", "!": "neg_lookahead", "<=": "lookbehind", "<!": "neg_lookbehind"}
_ESCAPE_CLASSES = set("dDwWsS")
_ESCAPE_ANCHORS = set("bBAZ")
_ESCAPE_CHARS = {"n": "\n", "t": "\t", "r": "\r", "f": "\f", "v": "\v", "0": "\0"}


def _quantifier(text: str) -> tuple[int, int | None, bool]:
    lazy = len(text) > 1 and text.endswith("?")
    body = text[:-1] if lazy else text
    if body == "*":
        return 0, None, lazy
    if body == "+":
        return 1, None, lazy
    if body == "?":
        return 0, 1, lazy
    low, sep, high = body[1:-1].partition(",")
    minimum = int(low) if low else 0
    if not sep:
        return minimum, minimum, lazy
    return minimum, (int(high) if high else None), lazy


class Parser:
    """Parser recursiv descendent: câte o metodă pentru fiecare regulă din gramatică."""

    def __init__(self, source: str):
        self.source = source
        self.tokens = tokenize(source)
        self.i = 0

    def peek(self) -> Token | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self) -> Token:
        token = self.tokens[self.i]
        self.i += 1
        return token

    def here(self) -> int:
        token = self.peek()
        return token.start if token else len(self.source)

    # alternativă := secvență ( "|" secvență )*
    def parse(self) -> Node:
        node = self.alternation()
        token = self.peek()
        if token is not None:  # singurul atom care oprește o alternativă fără să fie consumat este „)”
            raise RegexSyntaxError(token.start, "„)” fără „(” pereche")
        return node

    def alternation(self) -> Node:
        start = self.here()
        options = [self.sequence()]
        while (token := self.peek()) and token.kind == "alt":
            self.take()
            options.append(self.sequence())
        if len(options) == 1:
            return options[0]
        return Alternation(start, options[-1].end, options)

    # secvență := ( atom cuantificator? )*
    def sequence(self) -> Node:
        start = self.here()
        items: list[Node] = []
        while (token := self.peek()) and token.kind not in ("alt", "group_close"):
            atom = self.atom()
            if (quant := self.peek()) and quant.kind == "quant":
                self.take()
                low, high, lazy = _quantifier(quant.text)
                atom = Repeat(atom.start, quant.end, atom, quant.text, low, high, lazy)
                if (again := self.peek()) and again.kind == "quant":
                    raise RegexSyntaxError(again.start, "doi cuantificatori la rând")
            items.append(atom)
        if len(items) == 1:
            return items[0]
        return Sequence(start, items[-1].end if items else start, items)

    def atom(self) -> Node:
        token = self.take()
        kind = token.kind
        if kind == "quant":
            raise RegexSyntaxError(token.start, f"„{token.text}” nu are ce repeta")
        if kind == "group_open":
            return self.group(token)
        if kind == "cls":
            return CharClass(token.start, token.end, token.text)
        if kind == "anchor":
            return Anchor(token.start, token.end, token.text)
        if kind == "dot":
            return Any(token.start, token.end)
        if kind == "backref":
            return Backref(token.start, token.end, token.text)
        if kind == "global_flags":
            return GlobalFlags(token.start, token.end, token.text)
        if kind == "escape":
            letter = token.text[1]
            if letter in _ESCAPE_CLASSES:
                return CharClass(token.start, token.end, token.text)
            if letter in _ESCAPE_ANCHORS:
                return Anchor(token.start, token.end, token.text)
            return Literal(token.start, token.end, _ESCAPE_CHARS.get(letter, letter), token.text)
        return Literal(token.start, token.end, token.text, token.text)

    # grup := "(" deschidere? alternativă ")"
    def group(self, opening: Token) -> Node:
        child = self.alternation()
        close = self.peek()
        if close is None or close.kind != "group_close":
            raise RegexSyntaxError(opening.start, "„(” fără „)” pereche")
        self.take()
        if opening.name:
            kind = "named"
        elif opening.look:
            kind = _LOOK_KINDS[opening.look]
        elif opening.text == "(":
            kind = "capture"
        elif opening.flags:
            kind = "flags"
        else:
            kind = "noncapture"
        return Group(opening.start, close.end, kind, opening.text, child, opening.name, opening.flags)


def parse(source: str) -> Node:
    return Parser(source).parse()


# --------------------------------------------------------------------------- #
# Arbore -> sursă
# --------------------------------------------------------------------------- #
def unparse(node: Node) -> str:
    if isinstance(node, (Literal, CharClass, Anchor, Backref, GlobalFlags)):
        return node.raw
    if isinstance(node, Any):
        return "."
    if isinstance(node, Sequence):
        return "".join(unparse(n) for n in node.items)
    if isinstance(node, Alternation):
        return "|".join(unparse(n) for n in node.options)
    if isinstance(node, WordList):
        return "|".join(unparse(n) for n in node.options)
    if isinstance(node, Group):
        return node.opening + unparse(node.child) + ")"
    if isinstance(node, Repeat):
        return unparse(node.child) + node.raw
    raise TypeError(f"nod necunoscut: {node!r}")


def count_groups(node: Node) -> int:
    """Câte grupuri care memorează (capture sau named) are arborele."""
    own = int(isinstance(node, Group) and node.kind in ("capture", "named"))
    return own + sum(count_groups(child) for child in children(node))


def children(node: Node) -> list[Node]:
    if isinstance(node, Sequence):
        return node.items
    if isinstance(node, (Alternation, WordList)):
        return node.options
    if isinstance(node, (Group, Repeat)):
        return [node.child]
    return []


# --------------------------------------------------------------------------- #
# Simplificarea pentru afișare
# --------------------------------------------------------------------------- #
WORDLIST_MIN = 9  # de la câte variante simple o alternativă devine o listă
WORDLIST_SHOWN = 6  # câte variante se văd în nodul listei


def _is_simple(node: Node) -> bool:
    if isinstance(node, (Literal, CharClass, Any)):
        return True
    if isinstance(node, Repeat):
        return _is_simple(node.child)
    if isinstance(node, Sequence):
        return all(_is_simple(n) for n in node.items)
    return False


def label(node: Node) -> str:
    """Textul scurt al unei variante simple: „C++” pentru „C\\+\\+”, „rom[âa]n[ăa]” rămâne la fel."""
    if isinstance(node, Literal):
        return node.text
    if isinstance(node, Sequence):
        return "".join(label(n) for n in node.items)
    if isinstance(node, Repeat):
        inner = label(node.child)
        return (f"({inner})" if len(inner) > 1 and not isinstance(node.child, CharClass) else inner) + node.raw
    return unparse(node)


def simplify(node: Node) -> Node:
    if isinstance(node, Sequence):
        items: list[Node] = []
        for item in (simplify(n) for n in node.items):
            parts = item.items if isinstance(item, Sequence) else [item]
            for part in parts:
                last = items[-1] if items else None
                if isinstance(part, Literal) and isinstance(last, Literal):
                    items[-1] = Literal(last.start, part.end, last.text + part.text, last.raw + part.raw)
                else:
                    items.append(part)
        if len(items) == 1:
            return items[0]
        return Sequence(node.start, node.end, items)
    if isinstance(node, Alternation):
        options: list[Node] = []
        for option in (simplify(n) for n in node.options):
            # (?:a|b)|c este același lucru cu a|b|c: variantele interioare urcă un nivel
            options.extend(option.options if isinstance(option, Alternation) else [option])
        if len(options) >= WORDLIST_MIN and all(_is_simple(o) for o in options):
            return WordList(node.start, node.end, [label(o) for o in options], options)
        return Alternation(node.start, node.end, options)
    if isinstance(node, Group):
        child = simplify(node.child)
        if node.kind == "noncapture":
            return child  # (?:…) doar grupează: în diagramă nu se vede
        return Group(node.start, node.end, node.kind, node.opening, child, node.name, node.flags)
    if isinstance(node, Repeat):
        return Repeat(node.start, node.end, simplify(node.child), node.raw, node.min, node.max, node.lazy)
    return node


# --------------------------------------------------------------------------- #
# Explicații în română (pentru diagramă)
# --------------------------------------------------------------------------- #
_CLASS_NAMES = {
    r"\d": "o cifră", r"\D": "orice în afară de cifre",
    r"\w": "o literă, cifră sau „_”", r"\W": "orice în afară de litere și cifre",
    r"\s": "un spațiu (spațiu, tab, rând nou)", r"\S": "orice în afară de spații",
}
_ANCHOR_NAMES = {
    "^": "începutul rândului (sau al textului)", "$": "sfârșitul rândului (sau al textului)",
    r"\b": "margine de cuvânt", r"\B": "nu este margine de cuvânt",
    r"\A": "începutul textului", r"\Z": "sfârșitul textului",
}
_FLAG_NAMES = {"i": "fără diferență între majuscule și minuscule", "-i": "majusculele contează"}
GROUP_TITLES = {
    "capture": "grup", "named": "grup", "flags": "steaguri",
    "lookahead": "urmat de", "neg_lookahead": "nu este urmat de",
    "lookbehind": "precedat de", "neg_lookbehind": "nu este precedat de",
}
_SHOW_CHARS = {" ": "␣", "\t": "⇥", "\n": "↵"}


def visible(text: str) -> str:
    """Spațiile și rândurile noi devin semne vizibile: „␣”, „⇥”, „↵”."""
    return "".join(_SHOW_CHARS.get(c, c) for c in text)


def flag_title(flags: str) -> str:
    return _FLAG_NAMES.get(flags, f"steaguri „{flags}”")


def short_label(node: Node) -> str:
    """Textul scris în căsuța nodului."""
    if isinstance(node, Literal):
        return visible(node.text)
    if isinstance(node, CharClass):
        if node.raw in _CLASS_NAMES:
            return {"\\d": "cifră", "\\D": "non-cifră", "\\w": "literă", "\\W": "non-literă",
                    "\\s": "spațiu", "\\S": "non-spațiu"}[node.raw]
        return visible(node.raw)
    if isinstance(node, Anchor):
        return {"^": "început", "$": "sfârșit", r"\b": "margine", r"\B": "non-margine",
                r"\A": "început text", r"\Z": "sfârșit text"}.get(node.raw, node.raw)
    if isinstance(node, Any):
        return "orice caracter"
    if isinstance(node, Backref):
        ref = node.raw[4:-1] if node.raw.startswith("(?P=") else node.raw[1:]
        return f"la fel ca grupul {ref}"
    if isinstance(node, GlobalFlags):
        return node.raw
    return ""


def repeat_title(node: Repeat) -> str:
    low, high = node.min, node.max
    if high is None:
        text = "o dată sau de mai multe ori" if low == 1 else ("de oricâte ori" if low == 0 else f"de cel puțin {low} ori")
    elif low == high:
        text = f"de {low} ori"
    elif low == 0 and high == 1:
        text = "opțional"
    elif low == 0:
        text = f"de cel mult {high} ori"
    else:
        text = f"de {low}–{high} ori"
    return text + (", cât mai puțin" if node.lazy else "")


def describe(node: Node) -> str:
    """O propoziție care explică nodul."""
    if isinstance(node, Literal):
        return f"Textul exact „{visible(node.text)}”."
    if isinstance(node, CharClass):
        if node.raw in _CLASS_NAMES:
            return f"Un caracter: {_CLASS_NAMES[node.raw]}."
        if node.raw.startswith("[^"):
            return f"Un caracter care NU este în lista {node.raw}."
        return f"Un caracter din lista {node.raw}."
    if isinstance(node, Anchor):
        return f"Poziție, nu caracter: {_ANCHOR_NAMES.get(node.raw, node.raw)}."
    if isinstance(node, Any):
        return "Orice caracter (fără rândul nou)."
    if isinstance(node, Backref):
        return f"Același text care a fost găsit de grupul {short_label(node).rsplit(' ', 1)[-1]} (referință inversă)."
    if isinstance(node, GlobalFlags):
        return f"Steaguri pentru toată expresia: {node.raw}."
    if isinstance(node, WordList):
        return f"Una dintre cele {len(node.words)} variante: " + ", ".join(node.words) + "."
    if isinstance(node, Alternation):
        return f"Una dintre cele {len(node.options)} variante."
    if isinstance(node, Repeat):
        return f"Elementul se repetă {repeat_title(node)} ({node.raw})."
    if isinstance(node, Group):
        if node.kind == "named":
            return f"Grup cu nume «{node.name}»: textul găsit aici poate fi citit separat (m.group('{node.name}'))."
        if node.kind == "capture":
            return "Grup numerotat: textul găsit aici este memorat (folosit de \\1)."
        if node.kind == "flags":
            return f"În interiorul grupului: {flag_title(node.flags)}."
        what = GROUP_TITLES[node.kind]
        return f"Verificare fără a consuma text: în acest punct textul {what} ce este în chenar."
    return ""
