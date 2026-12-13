"""Extragerea informațiilor din textul unui CV, folosind expresiile din patterns.py."""

from __future__ import annotations

import bisect
import datetime
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import patterns as P
from .images import find_photo
from .readers import read_file


# --------------------------------------------------------------------------- #
# Modelul de date
# --------------------------------------------------------------------------- #
@dataclass
class Link:
    kind: str  # linkedin | github | gitlab | social | web
    url: str


@dataclass
class Education:
    period: str = ""
    title: str = ""
    institution: str = ""
    level: str = ""
    details: str = ""


@dataclass
class Experience:
    period: str = ""
    title: str = ""
    organisation: str = ""
    details: str = ""


@dataclass
class Language:
    language: str
    level: str = ""


@dataclass
class CVData:
    name: str = ""
    birth_date: str = ""
    address: str = ""
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    summary: str = ""
    education: list[Education] = field(default_factory=list)
    experience: list[Experience] = field(default_factory=list)
    languages: list[Language] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Span:
    """O potrivire în text: ce expresie a găsit-o și unde."""

    pattern: str
    field: str
    start: int
    end: int


@dataclass(frozen=True)
class Section:
    kind: str
    title: str
    start: int
    body_start: int
    end: int


@dataclass
class Result:
    source: str
    text: str
    data: CVData
    spans: list[Span]
    sections: list[Section]
    elapsed_ms: float = 0.0
    html_cleanups: int = 0
    photo: bytes | None = None  # fotografia din CV (PNG/JPEG), dacă există
    raw: str = ""  # textul dat de cititor, înainte de normalizare (pentru pagina „Etape analiză”)

    def matches(self, pattern_key: str) -> list[Span]:
        return [s for s in self.spans if s.pattern == pattern_key]

    def count(self, pattern_key: str) -> int:
        if pattern_key == "html":
            return self.html_cleanups
        return sum(1 for s in self.spans if s.pattern == pattern_key)

    @property
    def field_count(self) -> int:
        d = self.data
        scalars = sum(bool(v) for v in (d.name, d.birth_date, d.address, d.summary))
        lists = (d.emails, d.phones, d.links, d.education, d.experience, d.languages, d.skills, d.certifications)
        return scalars + sum(len(v) for v in lists)


# --------------------------------------------------------------------------- #
# Normalizarea textului
# --------------------------------------------------------------------------- #
_TRANSLATE = str.maketrans(
    {
        "ş": "ș", "Ş": "Ș", "ţ": "ț", "Ţ": "Ț",          # sedilă -> virgulă
        " ": " ", " ": " ", " ": " ", " ": " ", " ": " ", " ": " ",
        "​": None, "‌": None, "‍": None, "﻿": None, "­": None,
        "\x0c": "\n",
        "": "•", "": "•", "•": "•", "●": "•", "‣": "•",
    }
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").translate(_TRANSLATE)
    text = re.sub(r"[\x00-\x08\x0b\x0e-\x1f]", "", text)
    text = re.sub(r"[\ue000-\uf8ff]", "•", text)  # glife private din PDF: de obicei marcatori de listă
    text = re.sub(r"[^\S\n\t]+", " ", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n")


def fold(text: str) -> str:
    """Litere mici, fără diacritice: pentru comparații."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


_MONTHS = {
    "ian": 1, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "mai": 5, "may": 5, "iun": 6, "jun": 6,
    "iul": 7, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "noi": 11, "nov": 11, "dec": 12,
}
_TRIM = " \t|,;:()–—-•·"
_PART_SPLIT = re.compile(r"\s+[|–—-]\s+|\s+@\s+|\s+(?:at|la)\s+|,\s+|\t+|\s{3,}")
_PERIOD_LABEL = re.compile(r"^\s*(?:perioada|period|dates?)\b", re.IGNORECASE)
# „asp.net” scris cu litere mici arată a domeniu, dar este o tehnologie.
# Localitate + stat american la sfârșit de rând: „Experion, New York, NY”.
_US_LOCATION = re.compile(r"(?:^|,\s*|\s+[|–—-]\s+)[A-Z][A-Za-z.' ]+,\s[A-Z]{2}\.?$")
_NOT_A_DOMAIN = {"asp.net", "vb.net", "ado.net", "ml.net", "socket.io", "draw.io", "nuxt.dev"}


def split_skills(chunk: str) -> list[tuple[int, int, str]]:
    """Împarte o listă de competențe; întoarce (început, sfârșit, text) pentru fiecare."""
    items: list[tuple[int, int, str]] = []
    pos = 0
    bounds = [(m.start(), m.end()) for m in P.SKILL_SPLIT.finditer(chunk)] + [(len(chunk), len(chunk))]
    for sep_start, sep_end in bounds:
        raw = chunk[pos:sep_start]
        lead = len(raw) - len(raw.lstrip(" \t"))
        bullet = P.BULLET.match(raw)
        if bullet:
            lead = bullet.end()
        value = raw[lead:].rstrip(" \t.")
        if _is_skill(value):
            items.append((pos + lead, pos + lead + len(value), value))
        pos = sep_end
    return items


def _is_skill(value: str) -> bool:
    if not value or len(value) > 40 or len(value.split()) > 5:
        return False
    if not re.search(r"[^\W\d_]", value):  # măcar o literă
        return False
    return len(value) > 1 or value.upper() in {"C", "R"}


# --------------------------------------------------------------------------- #
# Extractorul
# --------------------------------------------------------------------------- #
class Extractor:
    def __init__(self, text: str):
        self.text = normalize(text)
        self.spans: list[Span] = []
        self.data = CVData()
        self.sections: list[Section] = []

    # -- utilitare ---------------------------------------------------------- #
    def _mark(self, key: str, start: int, end: int) -> None:
        if end > start:
            self.spans.append(Span(key, P.PATTERN_BY_KEY[key].field, start, end))

    def _section(self, kind: str) -> Section | None:
        return next((s for s in self.sections if s.kind == kind), None)

    def _sections(self, kind: str) -> list[Section]:
        return [s for s in self.sections if s.kind == kind]

    def _overlaps(self, start: int, end: int, keys: tuple[str, ...]) -> bool:
        return any(s.pattern in keys and s.start < end and start < s.end for s in self.spans)

    # -- pașii -------------------------------------------------------------- #
    def run(self) -> CVData:
        self._find_sections()
        self._emails()
        self._links()
        self._phones()
        self._name()
        self._birth_date()
        self._address()
        self._experience()
        self._education()
        self._languages()
        self._skills()
        self._summary_and_certifications()
        self.spans.sort(key=lambda s: (s.start, s.end))
        return self.data

    def _find_sections(self) -> None:
        text = self.text
        heads = [(m.start(), m.end(), m.lastgroup, m.group()) for m in P.SECTION.finditer(text)]
        # Titluri cu litere spațiate („Edu ca t io n”): se compară fără spații.
        pos = 0
        for line in text.split("\n"):
            stripped = line.strip()
            if stripped.count(" ") >= 2 and len(stripped) <= 60 and not P.SECTION.match(line):
                squeezed = P.SECTION_SPACED.fullmatch(stripped.replace(" ", ""))
                if squeezed:
                    heads.append((pos, pos + len(line), squeezed.lastgroup, line))
            pos += len(line) + 1
        heads.sort()
        for i, (start, end, kind, raw) in enumerate(heads):
            stop = heads[i + 1][0] if i + 1 < len(heads) else len(text)
            self.sections.append(Section(kind, raw.strip(" \t:"), start, end, stop))
            lead = len(raw) - len(raw.lstrip())
            self._mark("section", start + lead, start + len(raw.rstrip()))

    def _emails(self) -> None:
        seen = set()
        for m in P.EMAIL.finditer(self.text):
            domain = re.sub(r"\s?[\[({]\s?dot\s?[\])}]\s?", ".", m.group("domain"), flags=re.IGNORECASE)
            email = f"{m.group('local')}@{domain}".lower()
            self._mark("email", m.start(), m.end())
            if email not in seen:
                seen.add(email)
                self.data.emails.append(email)

    def _links(self) -> None:
        seen = set()
        for m in P.URL.finditer(self.text):
            url = m.group("url")
            if self._overlaps(m.start(), m.end(), ("email",)) or url.lower() in _NOT_A_DOMAIN:
                continue
            key = re.sub(r"^https?://", "", url.lower())
            key = re.sub(r"^www\.", "", key).rstrip("/")
            self._mark("url", m.start("url"), m.end("url"))
            if key in seen:
                continue
            seen.add(key)
            profile = P.PROFILE.search(url)
            self.data.links.append(Link(profile.lastgroup if profile else "web", url.rstrip("/")))

    def _phones(self) -> None:
        # Un număr din descrierea unui loc de muncă este al firmei, nu al candidatului:
        # numerele din aceste secțiuni se folosesc doar dacă nu există altele.
        foreign = [s for s in self.sections if s.kind in ("experience", "education", "projects", "other")]
        own, other = [], []
        for m in P.PHONE.finditer(self.text):
            digits = re.sub(r"\D", "", m.group())
            valid = 9 <= len(digits) <= 15 if m.group("intl") else 9 <= len(digits) <= 10
            if not valid or self._overlaps(m.start(), m.end(), ("url", "email")):
                continue
            inside = any(s.body_start <= m.start() < s.end for s in foreign)
            (other if inside else own).append(m)
        seen = set()
        for m in own or other:
            self._mark("phone", m.start(), m.end())
            key = re.sub(r"\D", "", m.group())[-9:]  # +40 745… și 0745… sunt același număr
            if key not in seen:
                seen.add(key)
                self.data.phones.append(" ".join(m.group().split()))

    def _name(self) -> None:
        text = self.text
        m = P.NAME_LABEL.search(text)
        if m and 1 < len(m.group("name").split()) <= 5:
            self.data.name = _tidy_name(m.group("name"))
            self._mark("name_label", m.start("name"), m.end("name"))
            return

        header_end = self.sections[0].start if self.sections else len(text)
        local_parts = [fold(e.split("@")[0]) for e in self.data.emails]
        listing = [s for s in self.sections if s.kind not in ("personal", "summary")]

        candidates = []
        for c in P.NAME_LINE.finditer(text):
            name = c.group("name")
            if P.NOT_A_NAME.search(name) or P.SECTION.fullmatch(c.group()) or P.INSTITUTION.search(name):
                continue
            candidates.append(c)
            if len(candidates) == 40:
                break

        def matches_email(c: re.Match) -> bool:
            tokens = [t for t in re.split(r"[\s'’-]+", fold(c.group("name"))) if len(t) >= 3]
            return any(t in local for t in tokens for local in local_parts)

        # 1. un rând care seamănă cu adresa de e-mail, oriunde în document;
        # 2. primul rând potrivit din antet;
        # 3. primul rând potrivit de la început, dar nu dintr-o listă (competențe, studii).
        best = next((c for c in candidates if matches_email(c)), None)
        if not best:
            best = next((c for c in candidates if c.start() < header_end), None)
        if not best:
            best = next(
                (c for c in candidates if c.start() < 1000
                 and not any(s.body_start <= c.start() < s.end for s in listing)),
                None,
            )
        if best:
            self.data.name = _tidy_name(best.group("name"))
            self._mark("name_line", best.start("name"), best.end("name"))
            return

        # 4. numele și funcția pe același rând: „JORDAN LEE OPERATIONS ANALYST”.
        #    Nu se poate ști unde începe funcția; se iau primele două cuvinte.
        pos = 0
        for line in text.split("\n")[:8]:
            words = line.split()
            if (3 <= len(words) <= 6 and P.JOB_TITLE.search(line)
                    and all(w[0].isupper() and w.isalpha() for w in words)
                    and not P.JOB_TITLE.search(" ".join(words[:2]))):
                start = pos + line.index(words[0])
                end = pos + line.index(words[1], len(words[0])) + len(words[1])
                self.data.name = _tidy_name(" ".join(words[:2]))
                self._mark("name_line", start, end)
                return
            pos += len(line) + 1

    def _birth_date(self) -> None:
        m = P.BIRTH_DATE.search(self.text)
        if not m:
            return
        g = m.groupdict()
        if g["d"]:
            day, month, year = g["d"], g["m"], g["y"]
        elif g["y2"]:
            day, month, year = g["d2"], g["m2"], g["y2"]
        elif g["d3"]:
            day, month, year = g["d3"], _MONTHS[g["mon3"][:3].lower()], g["y3"]
        else:
            day, month, year = g["d4"], _MONTHS[g["mon4"][:3].lower()], g["y4"]
        try:
            date = datetime.date(int(year), int(month), int(day))  # respinge 31.02
        except ValueError:
            return
        self.data.birth_date = date.strftime("%d.%m.%Y")
        self._mark("birth_date", m.start(), m.end())

    def _address(self) -> None:
        m = P.ADDRESS.search(self.text)
        if not m:
            return
        group = "labelled" if m.group("labelled") else "street"
        self.data.address = m.group(group).strip(" ,;")
        self._mark("address", m.start(group), m.end(group))

    # -- experiență și studii ------------------------------------------------ #
    def _blocks(self, sec: Section) -> list["_Block"]:
        """Împarte o secțiune în intrări, câte una pentru fiecare perioadă găsită."""
        text = self.text
        lines: list[tuple[int, str]] = []
        pos = sec.body_start
        for raw in text[sec.body_start:sec.end].split("\n"):
            lines.append((pos, raw))
            pos += len(raw) + 1
        starts = [p for p, _ in lines]

        anchors: dict[int, re.Match] = {}
        key = "date_range"
        for key, regex in (("date_range", P.DATE_RANGE), ("single_date", P.SINGLE_DATE)):
            for m in regex.finditer(text, sec.body_start, sec.end):
                idx = bisect.bisect_right(starts, m.start()) - 1
                line_start, line = lines[idx]
                if key == "single_date":
                    # un an din mijlocul unei propoziții nu începe o intrare nouă
                    before = _PERIOD_LABEL.sub("", line[: m.start() - line_start]).strip(_TRIM)
                    after = line[m.end() - line_start:].strip(_TRIM)
                    if before and after:
                        continue
                    # o dată singură pe rând, imediat sub altă intrare, este sfârșitul perioadei ei
                    if idx - 1 in anchors and P.PERIOD_END.fullmatch(line.strip()):
                        continue
                anchors.setdefault(idx, m)
            if anchors:
                break
        if not anchors:
            return []

        dated = sorted(anchors)

        def plain(i: int) -> bool:
            line = lines[i][1]
            if not line.strip() or P.BULLET.match(line) or len(line) > 160:
                return False
            # un rând lung este o descriere, nu un titlu (cu excepția numelor lungi de instituții)
            return len(line.split()) <= 10 or bool(P.INSTITUTION.search(line))

        # Dacă există rânduri înaintea primei perioade, titlul stă deasupra datei.
        above = any(plain(i) for i in range(dated[0]))
        head_start = []
        for n, d in enumerate(dated):
            start = d
            if above:
                floor = dated[n - 1] if n else -1
                while start - 1 > floor and d - start < 4 and plain(start - 1):
                    start -= 1
            head_start.append(start)

        blocks = []
        for n, d in enumerate(dated):
            m = anchors[d]
            line_start, line = lines[d]
            stop = head_start[n + 1] if n + 1 < len(dated) else len(lines)
            inline = line[: m.start() - line_start] + " " + line[m.end() - line_start:]
            inline = _PERIOD_LABEL.sub("", inline).strip(_TRIM)
            head = [lines[i][1].strip() for i in range(head_start[n], d)]
            if inline:
                head.append(inline)
            fields: dict[str, str] = {}
            rest = []
            for i in range(d + 1, stop):
                row_start, raw = lines[i]
                f = P.EUROPASS_FIELD.match(raw)
                if f:
                    kind = _field_kind(f)
                    fields.setdefault(kind, f.group("value").strip())
                    self._mark("europass", row_start + f.start(kind), row_start + f.end(kind))
                else:
                    rest.append(raw)
            period = " ".join(m.group().split())
            while rest and not rest[0].strip():
                rest.pop(0)
            # Perioadă ruptă pe două rânduri: „May 2019 Designer” urmat de „Present”.
            if key == "single_date" and rest and P.PERIOD_END.fullmatch(rest[0].strip()):
                period += " - " + rest.pop(0).strip()
                while rest and not rest[0].strip():
                    rest.pop(0)
            # Fără titlu deasupra: funcția / compania pot fi pe rândurile următoare.
            if not above:
                while rest and len(head) < 2 and _looks_like_heading_line(rest[0]):
                    if len(head) == 1 and len(_PART_SPLIT.split(head[0])) > 1:
                        break
                    head.append(rest.pop(0).strip())
            details = [re.sub(r"\t+", ": ", P.BULLET.sub("", r).strip()) for r in rest if r.strip()]
            block_start = lines[head_start[n]][0]
            block_end = lines[stop][0] - 1 if stop < len(lines) else sec.end
            head = [h for h in (_US_LOCATION.sub("", line).strip(_TRIM) for line in head) if h]
            period = re.sub(r"\s*[-–—−]+\s*", " – ", period)
            self._mark(key, m.start(), m.end())
            blocks.append(_Block(period, head, details[:6], fields, block_start, block_end))
        return blocks

    def _experience(self) -> None:
        for sec in self._sections("experience"):
            for block in self._blocks(sec):
                parts = block.parts()
                # Forma juridică arată angajatorul, iar un cuvânt ca „Developer” arată funcția.
                company = next((p for p in parts if P.COMPANY.search(p[1])), None)
                titled = next((p for p in parts if p is not company and P.JOB_TITLE.search(p[1])), None)

                def other(than):
                    rest = [p for p in parts if p is not than]
                    return (([p for p in rest if p[0] != than[0]] or rest) or [(0, "")])[0][1]

                title = organisation = ""
                if company and titled:
                    title, organisation = titled[1], company[1]
                elif company:
                    title, organisation = other(company), company[1]
                elif titled:
                    title, organisation = titled[1], other(titled)
                elif parts:
                    title, organisation = parts[0][1], other(parts[0])
                for key, regex in (("company", P.COMPANY), ("job_title", P.JOB_TITLE)):
                    found = regex.search(self.text, block.start, block.end)
                    if found:
                        self._mark(key, found.start(), found.end())
                title = block.fields.get("title", title)
                organisation = block.fields.get("org", organisation)
                self.data.experience.append(
                    Experience(block.period, title, organisation, "\n".join(block.details))
                )

    def _education(self) -> None:
        for sec in self._sections("education"):
            self._education_section(sec)

    def _education_section(self, sec: Section) -> None:
        blocks = self._blocks(sec)
        if not blocks:  # fără date: câte o intrare pentru fiecare paragraf cu diplomă/instituție
            for pm in re.compile(r"(?:[^\n]+\n?)+").finditer(self.text, sec.body_start, sec.end):
                para = pm.group()
                if P.INSTITUTION.search(para) or P.DEGREE.search(para):
                    rows = [r.strip() for r in para.split("\n") if r.strip()]
                    blocks.append(_Block("", rows[:2], rows[2:6], {}, pm.start(), pm.end()))
        shared = None  # o instituție scrisă o singură dată, deasupra mai multor diplome
        previous_end = sec.body_start
        for block in blocks:
            inst = P.INSTITUTION.search(self.text, block.start, block.end)
            if inst:
                shared = None
            else:
                above = P.INSTITUTION.search(self.text, previous_end, block.start)
                if above:
                    shared = above
                    self._mark("institution", above.start("inst"), above.end("inst"))
            previous_end = block.end
            chosen = inst or shared
            institution = chosen.group("inst").strip(" .\"”„") if chosen else ""
            degree = P.DEGREE.search(self.text, block.start, block.end)

            title = ""
            details = list(block.details)
            for i, line in enumerate(block.head):  # rândul cu diploma, plus continuarea lui
                if P.DEGREE.search(line) and not P.INSTITUTION.search(line):
                    title = line
                    for extra in block.head[i + 1:]:
                        if len(extra.split()) > 3 or P.INSTITUTION.search(extra):
                            break
                        title += " " + extra
                    break
            parts = [p[1] for p in block.parts()]
            if not title:
                title = next((p for p in parts if P.DEGREE.search(p) and not P.INSTITUTION.match(p)), "")
            if not title:  # diploma este pe un rând de listă, sub instituție
                title = next((d for d in details if P.DEGREE.search(d) and not P.INSTITUTION.search(d)), "")
                details = [d for d in details if d != title]
            if not title:
                title = next((p for p in parts if not P.INSTITUTION.search(p)), "")
            title = block.fields.get("degree", title).strip(_TRIM)
            institution = block.fields.get("inst", institution)
            level_match = P.DEGREE.search(title) or degree
            level = P.DEGREE_LEVELS.get(level_match.lastgroup, "") if level_match else ""
            if inst:
                self._mark("institution", inst.start("inst"), inst.end("inst"))
            if degree:
                self._mark("degree", degree.start(), degree.end())
            details = [d for d in details if d != institution]
            self.data.education.append(
                Education(block.period, title, institution, level, "\n".join(details))
            )

    # -- limbi, competențe, restul ------------------------------------------- #
    def _languages(self) -> None:
        sections = self._sections("languages")
        ranges = [(s.body_start, s.end) for s in sections] or [(0, len(self.text))]
        found: dict[str, Language] = {}
        for start, end in ranges:
            for m in P.LANGUAGE.finditer(self.text, start, end):
                if m.group("native_lang"):
                    name, level = m.group("native_lang"), "Nativ"
                else:
                    name, level = m.group("lang"), _tidy_level(m.group("level") or "")
                if not sections and not level:  # în afara secțiunii, „English” singur nu spune nimic
                    continue
                self._mark("language", m.start(), m.end())
                key = fold(name)
                if key not in found:
                    found[key] = Language(name.capitalize(), level)
                elif level and not found[key].level:
                    found[key].level = level
        self.data.languages = list(found.values())

    def _skills(self) -> None:
        seen = set()

        def add(value: str) -> bool:
            key = value.lower()
            if key in seen:
                return False
            seen.add(key)
            self.data.skills.append(value)
            return True

        for sec in self._sections("skills"):
            pos = sec.body_start
            for line in self.text[sec.body_start:sec.end].split("\n"):
                label = P.SKILL_LABEL.match(line)
                offset = label.end() if label else 0
                chunk = line[offset:]
                items = split_skills(chunk)
                words = chunk.split()
                if not items and len(words) >= 4 and all(w[0].isupper() or w[0].isdigit() for w in words):
                    # listă separată doar prin spații: „Figma HTML CSS Blender”
                    items = [(w.start(), w.end(), w.group()) for w in re.finditer(r"\S+", chunk) if _is_skill(w.group())]
                elif not items and len(words) >= 8:
                    break  # un rând de proză: lista de competențe s-a terminat
                if len(items) == 1 and chunk.rstrip().endswith(","):
                    items = []  # „Stimate domn,”: început de frază, nu competență
                for a, b, value in items:
                    add(value)
                    self._mark("skill_split", pos + offset + a, pos + offset + b)
                pos += len(line) + 1
        if not self.data.skills:
            for m in P.TECH.finditer(self.text):
                add(m.group())
                self._mark("tech", m.start(), m.end())

    def _summary_and_certifications(self) -> None:
        sec = self._section("summary")
        if sec:
            summary = " ".join(self.text[sec.body_start:sec.end].split())
            self.data.summary = summary if len(summary) <= 600 else summary[:597].rstrip() + "..."
        sec = self._section("certifications")
        if sec:
            body = self.text[sec.body_start:sec.end].strip("\n")
            lines = body.split("\n")
            # Fără marcatori, dar cu rânduri goale între ele: fiecare paragraf este o certificare
            # scrisă pe mai multe rânduri.
            if "\n\n" in body and not any(P.BULLET.match(line) for line in lines):
                lines = [" ".join(para.split()) for para in body.split("\n\n")]
            for line in lines:
                value = P.BULLET.sub("", line).strip()
                if value and len(value) <= 140 and len(self.data.certifications) < 12:
                    self.data.certifications.append(value)


@dataclass
class _Block:
    period: str
    head: list[str]
    details: list[str]
    fields: dict[str, str]
    start: int
    end: int

    def parts(self) -> list[tuple[int, str]]:
        """Bucățile din rândurile de titlu: (numărul rândului, text)."""
        out = []
        for i, line in enumerate(self.head):
            for part in _PART_SPLIT.split(line):
                part = part.strip(_TRIM)
                if part:
                    out.append((i, part))
        return out


def _field_kind(match: re.Match) -> str:
    return next(k for k in ("period", "title", "org", "degree", "inst") if match.group(k))


def _looks_like_heading_line(line: str) -> bool:
    stripped = line.strip()
    return (
        bool(stripped)
        and not P.BULLET.match(line)
        and not stripped.endswith(".")
        and len(stripped) <= 90
        and len(stripped.split()) <= 9
    )


def _tidy_name(name: str) -> str:
    words = [w.title() if w.isupper() and len(w) > 2 else w for w in name.split()]
    return " ".join(words).strip(" ,;")


def _tidy_level(level: str) -> str:
    level = " ".join(level.split())
    if re.fullmatch(r"[ABCabc][12](?:\s?/\s?[ABCabc][12])?", level):
        return level.upper().replace(" ", "")
    return level.capitalize()


# --------------------------------------------------------------------------- #
# API public
# --------------------------------------------------------------------------- #
def parse_text(text: str, source: str = "") -> Result:
    started = time.perf_counter()
    extractor = Extractor(text)
    data = extractor.run()
    elapsed = (time.perf_counter() - started) * 1000
    spans = [s for s in extractor.spans if s.end > s.start]
    return Result(source, extractor.text, data, spans, extractor.sections, elapsed, raw=text)


def parse_file(path: str | Path) -> Result:
    path = Path(path)
    started = time.perf_counter()
    raw = read_file(path)
    result = parse_text(raw, str(path))
    result.photo = find_photo(path)
    if path.suffix.lower() in (".html", ".htm"):
        source = path.read_text(encoding="utf-8", errors="replace")
        result.html_cleanups = sum(1 for _ in P.HTML_TAG.finditer(source))
    result.elapsed_ms = (time.perf_counter() - started) * 1000
    return result
