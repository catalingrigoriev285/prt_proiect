"""Cronologia unui CV: perioadele de experiență și studii transformate în intervale de luni.

Perioadele sunt textele găsite de ``DATE_RANGE`` / ``SINGLE_DATE`` la extragere
(„03/2020 – prezent”, „Ian. 2021 – Mar 2022”, „2019 – 2023”). Aici sunt citite din nou,
cu ``DATE_PARTS``, ca să afle luna și anul fiecărui capăt. Din intervale rezultă:

- experiența totală (reuniunea perioadelor de lucru, fără să numere de două ori lunile suprapuse);
- pauzele mai lungi de 6 luni în care nu apare nicio activitate (nici lucru, nici studii);
- locurile de muncă suprapuse.

Convenții: lunile sunt numărate ca ``an * 12 + lună - 1``; un interval ``[start, end)`` include
luna de început și exclude ``end``. Un an fără lună la început înseamnă ianuarie, iar la sfârșit
tot începutul anului, deci „2019 – 2021” are 2 ani. Capetele fără lună sunt marcate „aproximative”.

Modulul nu depinde de Qt.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from . import patterns as P
from .extractor import _MONTHS, CVData, fold

GAP_MONTHS = 6  # de la câte luni fără activitate apare o pauză
APPROX_SLACK = 11  # cât poate greși un an fără lună: oricare dintre cele 12 luni
MONTH_NAMES = ["ian.", "feb.", "mar.", "apr.", "mai", "iun.", "iul.", "aug.", "sep.", "oct.", "noi.", "dec."]


def month_index(year: int, month: int) -> int:
    return year * 12 + month - 1


def today_index(today: datetime.date | None = None) -> int:
    today = today or datetime.date.today()
    return month_index(today.year, today.month)


def month_label(index: int, approx: bool = False) -> str:
    year, month = divmod(index, 12)
    return str(year) if approx else f"{MONTH_NAMES[month]} {year}"


def plural(n: int, one: str, many: str) -> str:
    if n == 1:
        return f"1 {one}"
    if n % 100 >= 20 or (n and n % 100 == 0):  # 20 de ani, 100 de luni
        return f"{n} de {many}"
    return f"{n} {many}"


def format_months(n: int) -> str:
    """„3 ani 5 luni”, „1 an”, „7 luni”."""
    if n <= 0:
        return "sub o lună"
    years, months = divmod(n, 12)
    parts = []
    if years:
        parts.append(plural(years, "an", "ani"))
    if months:
        parts.append(plural(months, "lună", "luni"))
    return " ".join(parts)


# --------------------------------------------------------------------------- #
# Perioadă (text) -> interval
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Interval:
    start: int  # prima lună (inclusiv)
    end: int  # luna de după ultima (exclusiv)
    ongoing: bool = False  # „prezent”: se termină azi
    approx_start: bool = False  # începutul are doar anul
    approx_end: bool = False  # sfârșitul are doar anul
    point: bool = False  # o singură dată (de obicei anul absolvirii), nu un interval

    @property
    def months(self) -> int:
        return 0 if self.point else self.end - self.start

    def label(self) -> str:
        if self.point:
            return month_label(self.start, self.approx_start)
        end = "prezent" if self.ongoing else month_label(self.end - (0 if self.approx_end else 1), self.approx_end)
        return f"{month_label(self.start, self.approx_start)} – {end}"


def parse_date(text: str) -> tuple[int, bool] | None:
    """O dată („Mar 2021”, „03/2021”, „15.03.2021”, „2021”) -> (indexul lunii, doar anul?)."""
    m = P.DATE_PARTS.match(text.strip())
    if not m:
        return None
    year_text = m.group("year1") or m.group("year2") or m.group("year3")
    if "X" in year_text.upper():  # „20XX”: an necompletat în șablon
        return None
    year = int(year_text)
    if m.group("month_name"):
        return month_index(year, _MONTHS[fold(m.group("month_name"))[:3]]), False
    if m.group("month"):
        return month_index(year, int(m.group("month"))), False
    return year * 12, True


def parse_period(text: str, today: datetime.date | None = None) -> Interval | None:
    """Textul unei perioade -> ``Interval``; ``None`` dacă perioada lipsește sau este necompletată."""
    if not text:
        return None
    now = today_index(today)
    m = P.DATE_RANGE.search(text)
    if m:
        start = parse_date(m.group("start"))
        if start is None:
            return None
        start_index, approx_start = start
        end_text = m.group("end")
        if P.NOW_WORD.match(end_text.strip()):
            end_index, approx_end, ongoing = now + 1, False, True
        else:
            end = parse_date(end_text)
            if end is None:
                return None
            end_index, approx_end = end
            ongoing = False
            if not approx_end:
                end_index += 1  # luna de sfârșit este inclusă
            elif end_index <= start_index:
                end_index += 12  # „2020 – 2020” sau „03/2020 – 2020”: tot anul de sfârșit
        if end_index <= start_index:  # „2023 – 2019”: perioadă imposibilă
            return None
        return Interval(start_index, end_index, ongoing, approx_start, approx_end)
    m = P.SINGLE_DATE.search(text)
    if m:
        date = parse_date(m.group("start"))
        if date is None:
            return None
        index, approx = date
        if approx:
            index += 5  # anul singur: mijlocul anului
        return Interval(index, index + 1, approx_start=approx, approx_end=approx, point=True)
    return None


# --------------------------------------------------------------------------- #
# Cronologia
# --------------------------------------------------------------------------- #
@dataclass
class Entry:
    kind: str  # experience | education
    title: str
    organisation: str
    period: str  # textul din CV
    interval: Interval | None

    @property
    def name(self) -> str:
        return self.title or self.organisation or "(fără titlu)"


@dataclass
class Gap:
    start: int
    end: int
    approx: bool = False  # un capăt are doar anul
    trailing: bool = False  # de la ultima activitate până azi

    @property
    def months(self) -> int:
        return self.end - self.start


@dataclass
class Overlap:
    first: Entry
    second: Entry
    start: int
    end: int

    @property
    def months(self) -> int:
        return self.end - self.start


@dataclass
class Timeline:
    entries: list[Entry]
    today: int
    total_experience: int = 0  # luni
    gaps: list[Gap] = field(default_factory=list)
    overlaps: list[Overlap] = field(default_factory=list)

    @property
    def bars(self) -> list[Entry]:
        return [e for e in self.entries if e.interval and not e.interval.point]

    @property
    def dated(self) -> list[Entry]:
        return [e for e in self.entries if e.interval]

    @property
    def undated(self) -> list[Entry]:
        return [e for e in self.entries if not e.interval]

    @property
    def jobs(self) -> list[Entry]:
        return [e for e in self.bars if e.kind == "experience"]

    def span(self) -> tuple[int, int] | None:
        """Prima și ultima lună din cronologie (pentru axa graficului)."""
        dated = self.dated
        if not dated:
            return None
        return min(e.interval.start for e in dated), max(e.interval.end for e in dated)


def merge(intervals: list[Interval]) -> list[tuple[int, int, bool, bool]]:
    """Reuniunea intervalelor: (start, end, începutul e aproximativ, sfârșitul e aproximativ)."""
    merged: list[list] = []
    for iv in sorted(intervals, key=lambda i: (i.start, i.end)):
        if merged and iv.start <= merged[-1][1]:
            if iv.end > merged[-1][1]:
                merged[-1][1], merged[-1][3] = iv.end, iv.approx_end
        else:
            merged.append([iv.start, iv.end, iv.approx_start, iv.approx_end])
    return [tuple(m) for m in merged]


def build_timeline(data: CVData, today: datetime.date | None = None) -> Timeline:
    entries = [Entry("experience", e.title, e.organisation, e.period, parse_period(e.period, today)) for e in data.experience]
    entries += [Entry("education", e.title, e.institution, e.period, parse_period(e.period, today)) for e in data.education]
    entries.sort(key=lambda e: (e.interval is None, e.interval.start if e.interval else 0))
    tl = Timeline(entries, today_index(today))

    jobs = [e.interval for e in tl.jobs]
    tl.total_experience = sum(end - start for start, end, _, _ in merge(jobs))

    # Pauze: lunile dintre activități (lucru sau studii). Un sfârșit fără lună poate fi oricând
    # în acel an, deci pauza poate fi cu până la 11 luni mai scurtă; se raportează doar dacă
    # și varianta cea mai scurtă depășește pragul.
    activity = merge([e.interval for e in tl.bars])
    for (_, end, _, approx_end), (start, _, approx_start, _) in zip(activity, activity[1:]):
        shortest = start - end - (APPROX_SLACK if approx_end else 0)
        if shortest > GAP_MONTHS:
            tl.gaps.append(Gap(end, start, approx_end or approx_start))
    if activity and not any(e.interval.ongoing for e in tl.bars):
        _, end, _, approx_end = activity[-1]
        shortest = tl.today + 1 - end - (APPROX_SLACK if approx_end else 0)
        if shortest > GAP_MONTHS:
            tl.gaps.append(Gap(end, tl.today + 1, approx_end, trailing=True))

    # Suprapuneri între locuri de muncă: cel puțin 2 luni comune. Dacă un capăt al suprapunerii
    # are doar anul și suprapunerea e sub un an, ea poate fi doar efectul preciziei: se ignoră.
    for i, a in enumerate(tl.jobs):
        for b in tl.jobs[i + 1:]:
            ia, ib = a.interval, b.interval
            start, end = max(ia.start, ib.start), min(ia.end, ib.end)
            if end - start < 2:
                continue
            later_start = ia if ia.start >= ib.start else ib
            earlier_end = ia if ia.end <= ib.end else ib
            if (later_start.approx_start or earlier_end.approx_end) and end - start <= 12:
                continue
            tl.overlaps.append(Overlap(a, b, start, end))
    return tl


# --------------------------------------------------------------------------- #
# Texte comune pentru interfață, linia de comandă și serverul MCP
# --------------------------------------------------------------------------- #
def gap_text(gap: Gap) -> str:
    about = "aproximativ " if gap.approx else ""
    since = month_label(gap.start, gap.approx)
    if gap.trailing:
        return f"Nicio activitate după {since}: {about}{format_months(gap.months)} până azi."
    return f"Pauză de {about}{format_months(gap.months)}: {since} – {month_label(gap.end, gap.approx)}."


def overlap_text(o: Overlap) -> str:
    return f"„{o.first.name}” și „{o.second.name}” se suprapun {format_months(o.months)}."


def observations(tl: Timeline) -> list[str]:
    notes = [gap_text(g) for g in tl.gaps]
    notes += [overlap_text(o) for o in tl.overlaps]
    for e in tl.undated:
        what = "Experiență" if e.kind == "experience" else "Studii"
        reason = f"perioadă necompletată („{e.period}”)" if e.period else "fără perioadă"
        notes.append(f"{what} „{e.name}”: {reason}, nu apare în grafic.")
    if any(e.interval.approx_start or e.interval.approx_end for e in tl.bars):
        notes.append("Unele perioade au doar anul; duratele lor sunt aproximative.")
    return notes


def to_dict(tl: Timeline) -> dict:
    """Pentru serverul MCP: date simple, în engleză (le citește modelul)."""

    def entry(e: Entry) -> dict:
        iv = e.interval
        return {
            "type": "job" if e.kind == "experience" else "education",
            "title": e.title,
            "organisation": e.organisation,
            "period": e.period,
            "duration": format_months(iv.months) if iv and not iv.point else "",
            "ongoing": bool(iv and iv.ongoing),
        }

    return {
        "total_work_experience": format_months(tl.total_experience),
        "total_work_experience_months": tl.total_experience,
        "entries": [entry(e) for e in tl.entries],
        "gaps_over_6_months": [gap_text(g) for g in tl.gaps],
        "overlapping_jobs": [overlap_text(o) for o in tl.overlaps],
    }
