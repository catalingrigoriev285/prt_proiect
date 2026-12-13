"""Teste pentru radiografia PDF: găsirea potrivirilor pe pagina desenată de QtPdf.

Rulare:  python -m pytest tests
"""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cvparser import parse_file  # noqa: E402
from cvparser.extractor import Span  # noqa: E402
from cvparser.xray import SKIP, locate, squeeze  # noqa: E402

SAMPLES = ROOT / "samples"


def span(text, word, nth=0, pattern="tech"):
    start = -1
    for _ in range(nth + 1):
        start = text.index(word, start + 1)
    return Span(pattern, "skill", start, start + len(word))


def found(text, pages, spans):
    out = []
    for placement in locate(spans, text, pages):
        out.append(None if placement is None else (placement.page, pages[placement.page][placement.start:placement.start + placement.length]))
    return out


def test_squeeze_ignores_whitespace_and_case():
    chars, index = squeeze("Ştefan  Popescu\n– C1")
    assert chars == "stefanpopescu-c1"
    assert [index[0], index[6]] == [0, 8]


def test_spacing_and_line_breaks_do_not_matter():
    text = "Graph ic De sign\nPython, Docker"
    pages = ["Graph ic Design\r\nPython,\r\nDocker"]
    assert found(text, pages, [span(text, "Graph ic De sign"), span(text, "Docker")]) == [
        (0, "Graph ic Design"), (0, "Docker"),
    ]


def test_repeated_words_keep_their_order():
    text = "Python la Alfa\nPython la Beta"
    pages = ["Python la Alfa", "Python la Beta"]
    assert found(text, pages, [span(text, "Python"), span(text, "Python", 1)]) == [(0, "Python"), (1, "Python")]


def test_reordered_columns_are_still_found():
    text = "Stânga A\nDreapta B"
    pages = ["Dreapta B Stânga A"]  # QtPdf citește coloanele în altă ordine
    assert found(text, pages, [span(text, "Stânga A"), span(text, "Dreapta B")]) == [(0, "Stânga A"), (0, "Dreapta B")]


def test_missing_text_and_section_titles():
    text = "Experiență\nRust"
    result = found(text, ["Experiență Go"], [span(text, "Experiență", pattern="section"), span(text, "Rust")])
    assert result == [None, None]


def test_diacritics_and_dashes_are_unified():
    text = "2020 – 2022 Licență"
    pages = ["2020 - 2022 Licenţă"]  # cratimă simplă și ț cu sedilă
    assert found(text, pages, [span(text, "2020 – 2022"), span(text, "Licență")]) == [
        (0, "2020 - 2022"), (0, "Licenţă"),
    ]


# ------------------------------------------------------------------ PDF-uri reale, prin QtPdf
@pytest.fixture(scope="module")
def qt_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    pytest.importorskip("PySide6.QtPdf")
    return widgets.QApplication.instance() or widgets.QApplication([])


def open_pdf(name):
    from PySide6.QtPdf import QPdfDocument

    document = QPdfDocument()
    assert document.load(str(SAMPLES / name)) == QPdfDocument.Error.None_
    return document


@pytest.mark.parametrize("name", sorted(p.name for p in SAMPLES.glob("*.pdf")))
def test_real_pdfs(qt_app, name):
    result = parse_file(SAMPLES / name)
    document = open_pdf(name)
    pages = [document.getAllText(p).text() for p in range(document.pageCount())]
    spans = [s for s in result.spans if s.pattern not in SKIP]
    placements = locate(spans, result.text, pages)
    located = [p for p in placements if p]
    assert len(located) >= 0.9 * len(spans)
    for p in located:  # QtPdf selectează exact textul potrivirii (fără spații)
        selected = document.getSelectionAtIndex(p.page, p.start, p.length).text()
        assert squeeze(selected)[0] == squeeze(result.text[p.span.start:p.span.end])[0]


def test_email_box_is_on_the_page(qt_app):
    from cvparser.xray_page import XrayPage

    page = XrayPage()
    page.show_result(parse_file(SAMPLES / "cv_elena_rusu.pdf"), "light")
    size = page.document.pagePointSize(0)
    email = next(b for b in page.canvas.boxes if b.key == "email")
    assert email.text == "elena.rusu@example.md"
    assert len(email.rects) == 1  # literele de pe același rând sunt unite într-un singur chenar
    rect = email.rects[0]
    assert 0 < rect.left() < rect.right() < size.width() and 0 < rect.top() < rect.bottom() < size.height()


def test_non_pdf_shows_explanation(qt_app):
    from cvparser.xray_page import XrayPage

    page = XrayPage()
    page.show_result(parse_file(SAMPLES / "cv_john_smith.html"), "light")
    assert page.stack.currentIndex() == 1 and "PDF" in page.empty_hint.text()


def test_merge_line_rects(qt_app):
    from PySide6.QtCore import QRectF

    from cvparser.xray_page import merge_line_rects

    letters = [QRectF(10 + 6 * i, 100 + (i % 2), 5, 8 + (i % 3)) for i in range(5)]  # un cuvânt, literă cu literă
    other_line = QRectF(10, 130, 30, 9)
    merged = merge_line_rects(letters + [other_line])
    assert len(merged) == 2
    assert merged[0].left() == 10 and merged[0].right() == 39
