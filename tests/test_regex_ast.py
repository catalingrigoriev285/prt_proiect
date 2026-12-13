"""Teste pentru translatorul de expresii regulate (regex_ast.py) și diagrama lor (railroad.py).

Rulare:  python -m pytest tests
"""

import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cvparser import patterns as P  # noqa: E402
from cvparser import regex_ast as R  # noqa: E402


def kinds(source):
    return [t.kind for t in R.tokenize(source)]


# ------------------------------------------------------------------ analiza lexicală
@pytest.mark.parametrize(
    "source, expected",
    [
        (r"[^\]\\]", ["cls"]),                                       # ] și \ scăpate în clasă
        (r"[]a]", ["cls"]),                                          # ] la începutul clasei e caracter
        (r"(?<![\w.])", ["group_open", "cls", "group_close"]),       # privire înapoi negativă
        (r"(?-i:MFA)", ["group_open", "char", "char", "char", "group_close"]),
        (r"<(a)>.*?</\1>", ["char", "group_open", "char", "group_close", "char", "dot", "quant",
                            "char", "char", "backref", "char"]),
        (r"a{2,5}?b{3}c{2,}", ["char", "quant", "char", "quant", "char", "quant"]),
        (r"\d+\.\b", ["escape", "quant", "escape", "escape"]),
        (r"(?P<an>\d{4})|(?P=an)", ["group_open", "escape", "quant", "group_close", "alt", "backref"]),
        ("{x}", ["char", "char", "char"]),                           # acoladă fără număr: caracter obișnuit
    ],
)
def test_tokens(source, expected):
    assert kinds(source) == expected


def test_tokens_cover_the_whole_source():
    for info in P.PATTERNS:
        tokens = R.tokenize(info.source)
        assert "".join(t.text for t in tokens) == info.source
        assert all(a.end == b.start for a, b in zip(tokens, tokens[1:]))


# ------------------------------------------------------------------ analiza sintactică
@pytest.mark.parametrize("info", P.PATTERNS, ids=lambda i: i.key)
def test_round_trip_every_pattern(info):
    """Arborele reconstruiește exact sursa, iar numărul de grupuri este cel văzut de modulul re."""
    tree = R.parse(info.source)
    assert R.unparse(tree) == info.source
    assert R.count_groups(tree) == info.regex.groups


def test_tree_shape():
    tree = R.parse(r"(?P<y>\d{4})-(?:ab|c)?$")
    assert isinstance(tree, R.Sequence)
    group, dash, optional, end = tree.items
    assert (group.kind, group.name) == ("named", "y")
    assert isinstance(group.child, R.Repeat) and (group.child.min, group.child.max) == (4, 4)
    assert isinstance(dash, R.Literal) and dash.text == "-"
    assert isinstance(optional, R.Repeat) and (optional.min, optional.max) == (0, 1)
    assert isinstance(optional.child.child, R.Alternation)
    assert isinstance(end, R.Anchor)


@pytest.mark.parametrize(
    "source, quant, expected",
    [("a*", "*", (0, None, False)), ("a+?", "+?", (1, None, True)), ("a??", "??", (0, 1, True)),
     ("a{3}", "{3}", (3, 3, False)), ("a{2,}", "{2,}", (2, None, False)), ("a{,4}", "{,4}", (0, 4, False))],
)
def test_quantifiers(source, quant, expected):
    node = R.parse(source)
    assert node.raw == quant and (node.min, node.max, node.lazy) == expected


@pytest.mark.parametrize(
    "source, pos",
    [("(ab", 0), ("ab)", 2), ("*a", 0), ("a|+", 2), ("a**", 2), ("[abc", 0), ("ab\\", 2), ("x(?:a(b)", 1)],
)
def test_syntax_errors_have_a_position(source, pos):
    with pytest.raises(re.error):  # modulul re respinge și el expresia
        re.compile(source)
    with pytest.raises(R.RegexSyntaxError) as error:
        R.parse(source)
    assert error.value.pos == pos


def test_spans_point_into_the_source():
    source = P.EMAIL.pattern
    tree = R.parse(source)
    named = [n for n in tree.items if isinstance(n, R.Group) and n.kind == "named"]
    assert [source[n.start:n.end].split(">")[0] for n in named] == ["(?P<local", "(?P<domain"]


# ------------------------------------------------------------------ simplificare și explicații
def test_simplify_merges_literals_and_drops_plain_groups():
    tree = R.simplify(R.parse("(?:abc)d"))
    assert isinstance(tree, R.Literal) and tree.text == "abcd"


def test_simplify_flattens_nested_alternatives():
    tree = R.simplify(R.parse("(?:a|b)|c"))
    assert isinstance(tree, R.Alternation) and len(tree.options) == 3


def test_long_word_lists_become_one_node():
    tree = R.simplify(R.parse(P.TECH.pattern))
    words = next(n for n in tree.items if isinstance(n, R.WordList))
    assert len(words.words) == len(P.TECH_WORDS)
    assert words.words[:3] == ["C++", "C#", ".NET"]  # fără backslash-urile din re.escape


def test_short_alternatives_stay_visible():
    assert isinstance(R.simplify(R.parse("a|b|c")), R.Alternation)


@pytest.mark.parametrize(
    "source, phrase",
    [(r"(?<!\w)", "nu este precedat de"), (r"(?P<x>a)", "«x»"), (r"a{2,5}", "de 2–5 ori"),
     (r"(?-i:A)", "majusculele contează"), (r"\d", "cifră"), (r"[^a]", "NU")],
)
def test_describe(source, phrase):
    assert phrase in R.describe(R.parse(source))


# ------------------------------------------------------------------ diagrama
@pytest.fixture(scope="module")
def qt_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.mark.parametrize("info", P.PATTERNS, ids=lambda i: i.key)
def test_every_pattern_has_a_diagram(qt_app, info):
    from cvparser.railroad import Diagram

    diagram = Diagram(info.source)
    assert diagram.width > 100 and diagram.height > 30
    assert sorted(diagram.numbers.values()) == list(range(1, info.regex.groups + 1))
    for rect, node in diagram.hits:  # fiecare nod de pe diagramă e în interiorul ei
        assert 0 <= rect.left() and rect.right() <= diagram.width
        assert 0 <= rect.top() and rect.bottom() <= diagram.height


def test_node_under_the_mouse(qt_app):
    from cvparser.railroad import Diagram

    diagram = Diagram(P.EMAIL.pattern)
    rect, node = next((r, n) for r, n in diagram.hits if isinstance(n, R.Literal) and n.text == "@")
    assert diagram.node_at(rect.center()) is node  # căsuța cea mai mică, nu chenarul din jur
