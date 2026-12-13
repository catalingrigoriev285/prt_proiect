"""Teste pentru etapele analizei (pipeline.py) și pagina lor.

Rulare:  python -m pytest tests
"""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cvparser import parse_file, parse_text  # noqa: E402
from cvparser.extractor import normalize  # noqa: E402
from cvparser.pipeline import STAGES, diff_ranges, html_ranges, normalization_report, reader_note, stage_stats  # noqa: E402

SAMPLES = ROOT / "samples"


def test_raw_text_is_kept():
    result = parse_text("Ion  Popescu \r\nŞtefan")
    assert result.raw == "Ion  Popescu \r\nŞtefan"
    assert result.text == "Ion Popescu\nȘtefan"


def test_normalization_report():
    raw = "Ştefan Ţară­ item\r\n\n\n\nx  y \nz\x0c"
    report = dict(normalization_report(raw))
    assert report["ș / ț cu sedilă → cu virgulă"] == 2
    assert report["spații speciale → spațiu"] == 1
    assert report["caractere invizibile eliminate"] == 1
    assert report["marcatori și glife PDF → „•”"] == 1
    assert report["„\\r” (rânduri Windows) eliminat"] == 1
    assert report["rânduri goale repetate"] == 1
    assert report["spații repetate → unul"] == 1
    assert report["salt de pagină → rând nou"] == 1


def test_clean_text_has_no_report():
    assert normalization_report("Ion Popescu\nProgramator") == []


@pytest.mark.parametrize(
    "before, after, removed, changed",
    [
        ("abc", "abc", [], []),
        ("Ştefan", "Ștefan", ["Ş"], ["Ș"]),
        ("a  b \nc", "a b\nc", [" ", " "], []),
        ("a\n\n\n\nb", "a\n\nb", ["\n\n"], []),
    ],
)
def test_diff_ranges(before, after, removed, changed):
    got_removed, got_changed = diff_ranges(before, after)
    assert [before[s:e] for s, e in got_removed] == removed
    assert [after[s:e] for s, e in got_changed] == changed


@pytest.mark.parametrize("sample", sorted(p.name for p in SAMPLES.iterdir()))
def test_diff_accounts_for_every_change(sample):
    """Ce s-a eliminat și ce s-a adăugat explică exact diferența de lungime dintre texte."""
    result = parse_file(SAMPLES / sample)
    removed, changed = diff_ranges(result.raw, result.text)
    assert len(result.raw) - sum(e - s for s, e in removed) + sum(e - s for s, e in changed) == len(result.text)
    assert normalize(result.raw) == result.text


def test_html_ranges():
    source = (SAMPLES / "cv_john_smith.html").read_text(encoding="utf-8")
    ranges = html_ranges(source)
    kinds = {kind for *_, kind in ranges}
    assert kinds == {"comment", "hidden", "href", "tag"}
    hidden = [source[s:e] for s, e, kind in ranges if kind in ("hidden", "comment")]
    assert any("tracking@analytics.example" in h for h in hidden)  # <script> eliminat
    assert any("old phone" in h for h in hidden)  # comentariu eliminat
    assert "https://github.com/jasmith" in [source[s:e] for s, e, kind in ranges if kind == "href"]
    # nimic nu este numărat de două ori: taguri din blocurile eliminate nu apar separat
    spans = sorted((s, e) for s, e, _ in ranges)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))


def test_stage_texts():
    result = parse_file(SAMPLES / "cv_andrei_popescu.txt")
    stats = stage_stats(result)
    assert set(stats) == {key for key, _title, _text in STAGES}
    assert stats["sections"] == [f"{len(result.sections)} secțiuni"]
    assert "pypdf" in reader_note("cv.pdf") and "HTML_" in reader_note("CV.HTM")


@pytest.fixture(scope="module")
def qt_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.mark.parametrize("sample", ["cv_john_smith.html", "resume_01.pdf", "cv_europass_maria_ionescu.docx"])
def test_pipeline_page_shows_every_stage(qt_app, sample):
    from cvparser.pipeline_page import PipelinePage

    page = PipelinePage()
    page.show_result(parse_file(SAMPLES / sample), "light")
    for index in range(len(STAGES)):
        page.go(index)
        page.animation.setCurrentTime(10_000)  # sfârșitul animației: totul este evidențiat
        assert page.right_view.toPlainText()
        assert len(page.right_view.extraSelections()) == len(page.right_view.marks)
    assert page.left_card.isHidden() is False  # ultima etapă are două coloane
    page.go(99)
    assert page.index == len(STAGES) - 1


def test_presentation_stops_at_the_end(qt_app):
    from cvparser.pipeline_page import PipelinePage

    page = PipelinePage()
    page.show_result(parse_file(SAMPLES / "cv_andrei_popescu.txt"), "dark")
    page.toggle_play()
    assert page.timer.isActive()
    for _ in range(len(STAGES) + 2):
        page._tick()
    assert page.index == len(STAGES) - 1 and not page.timer.isActive()
