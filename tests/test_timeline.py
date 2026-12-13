"""Teste pentru cronologie: citirea perioadelor, experiența totală, pauzele și suprapunerile.

Rulare:  python -m pytest tests
"""

import datetime
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cvparser import parse_file  # noqa: E402
from cvparser.export import to_timeline_text  # noqa: E402
from cvparser.extractor import CVData, Education, Experience  # noqa: E402
from cvparser.timeline import build_timeline, format_months, month_index, parse_period  # noqa: E402

TODAY = datetime.date(2026, 12, 13)
SAMPLES = ROOT / "samples"


def months(text):
    return parse_period(text, TODAY).months


# ------------------------------------------------------------------ perioade
@pytest.mark.parametrize(
    "text, start, end, ongoing",
    [
        ("03/2020 – prezent", (2020, 3), (2027, 1), True),        # sfârșitul: luna de după azi
        ("Ian. 2021 – Mar 2022", (2021, 1), (2022, 4), False),     # luna de sfârșit este inclusă
        ("Sept 2018 to Present", (2018, 9), (2027, 1), True),
        ("iunie 2019 – septembrie 2019", (2019, 6), (2019, 10), False),
        ("15.03.2021 – 2022", (2021, 3), (2022, 1), False),         # zi.lună.an, apoi doar anul
        ("01/10/2023 – în curs", (2023, 10), (2027, 1), True),
    ],
)
def test_parse_period(text, start, end, ongoing):
    iv = parse_period(text, TODAY)
    assert (iv.start, iv.end, iv.ongoing) == (month_index(*start), month_index(*end), ongoing)


def test_year_only_periods_are_approximate():
    iv = parse_period("2019 – 2021", TODAY)
    assert iv.months == 24 and iv.approx_start and iv.approx_end  # „2019 – 2021” = 2 ani, nu 3
    assert months("2020 – 2020") == 12  # același an: tot anul
    assert months("03/2020 – 2020") == 10  # până la sfârșitul anului de final


@pytest.mark.parametrize("text", ["20XX – 20XX", "MAR 20XX – PRESENT", "2023 – 2019", "", "fără dată"])
def test_unusable_periods(text):
    assert parse_period(text, TODAY) is None


def test_single_date_is_a_point():
    iv = parse_period("May 2011", TODAY)
    assert iv.point and iv.months == 0 and iv.start == month_index(2011, 5)


@pytest.mark.parametrize(
    "n, text",
    [(0, "sub o lună"), (1, "1 lună"), (7, "7 luni"), (12, "1 an"), (14, "1 an 2 luni"), (240, "20 de ani"),
     (12 * 21 + 1, "21 de ani 1 lună")],
)
def test_format_months(n, text):
    assert format_months(n) == text


# ------------------------------------------------------------------ cronologie
def cv(jobs=(), studies=()):
    return CVData(
        experience=[Experience(period=p, title=f"Job {i}") for i, p in enumerate(jobs)],
        education=[Education(period=p, title=f"Studii {i}") for i, p in enumerate(studies)],
    )


def test_total_counts_overlapping_months_once():
    tl = build_timeline(cv(["01/2020 – 12/2020", "07/2020 – 06/2021"]), TODAY)
    assert tl.total_experience == 18
    assert len(tl.overlaps) == 1 and tl.overlaps[0].months == 6


def test_gap_between_jobs():
    tl = build_timeline(cv(["01/2018 – 12/2018", "09/2019 – prezent"]), TODAY)
    assert [(g.months, g.trailing) for g in tl.gaps] == [(8, False)]


def test_studying_is_not_a_gap():
    tl = build_timeline(cv(["01/2015 – 08/2016", "09/2020 – prezent"], ["2016 – 2020"]), TODAY)
    assert tl.gaps == []


def test_year_only_gap_needs_to_be_long():
    # „2015 – 2018” se poate termina oricând în 2018, deci pauza până în 2019 poate fi de doar o lună
    assert build_timeline(cv(["2015 – 2018", "2019 – prezent"]), TODAY).gaps == []
    gap = build_timeline(cv(["2015 – 2018", "2021 – prezent"]), TODAY).gaps
    assert len(gap) == 1 and gap[0].approx


def test_year_only_overlap_is_ignored():
    # „2019 – 2020” și „2020 – 2022” se ating doar din cauza preciziei de un an
    assert build_timeline(cv(["2019 – 2020", "2020 – 2022"]), TODAY).overlaps == []
    assert build_timeline(cv(["Mar 2019 – 2021", "2020 – 2022"]), TODAY).overlaps == []
    assert len(build_timeline(cv(["03/2019 – 10/2021", "01/2020 – 2022"]), TODAY).overlaps) == 1


def test_trailing_gap_until_today():
    tl = build_timeline(cv(["01/2015 – 12/2019"]), TODAY)
    assert len(tl.gaps) == 1 and tl.gaps[0].trailing
    assert build_timeline(cv(["01/2015 – 07/2026"]), TODAY).gaps == []  # încheiat de mai puțin de 6 luni


def test_sample_cv():
    tl = build_timeline(parse_file(SAMPLES / "cv_andrei_popescu.txt").data, TODAY)
    jobs = {e.title: e.interval.months for e in tl.jobs}
    assert jobs["Stagiar"] == 4 and jobs["Programator Junior"] == 20
    assert tl.gaps == [] and tl.overlaps == []
    assert tl.total_experience == 4 + 20 + 58


def test_template_cv_has_no_dates():
    tl = build_timeline(parse_file(SAMPLES / "resume_04.pdf").data, TODAY)
    assert tl.dated == [] and len(tl.undated) == 3
    assert "Nicio perioadă" in to_timeline_text(tl)


def test_overlapping_jobs_in_sample():
    tl = build_timeline(parse_file(SAMPLES / "resume_03.pdf").data, TODAY)
    assert len(tl.overlaps) == 1 and tl.overlaps[0].months == 21


def test_cli_text():
    text = to_timeline_text(build_timeline(parse_file(SAMPLES / "resume_02.pdf").data, TODAY))
    assert "Experiență totală: 6 ani" in text and "█" in text and "◆" in text
