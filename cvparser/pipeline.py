"""Etapele analizei, pentru pagina „Etape analiză”: ce schimbă fiecare pas în text.

    1. Citire       fișier -> text (pypdf, python-docx sau expresiile HTML_*)
    2. Normalizare  diacritice, spații speciale, glife PDF, rânduri goale
    3. Secțiuni     expresia SECTION împarte textul
    4. Expresii     potrivirile tuturor expresiilor
    5. Date         obiectul CVData

Funcțiile de aici calculează ce trebuie evidențiat la fiecare pas; desenarea este în
``pipeline_page.py``. Modulul nu depinde de Qt.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

from . import patterns as P
from .extractor import _TRANSLATE, Result

STAGES = (
    ("read", "Citire", "Fișierul devine text simplu. Fiecare format are cititorul lui; pentru HTML, curățarea se face "
                       "tot cu expresii regulate."),
    ("normalize", "Normalizare", "Textul este adus la o formă unică, ca expresiile să nu trebuiască să trateze fiecare "
                                 "variantă: ș și ț cu virgulă, spații obișnuite, marcatori de listă „•”, fără rânduri "
                                 "goale repetate."),
    ("sections", "Secțiuni", "Expresia SECTION găsește titlurile care ocupă un rând întreg; textul de până la "
                             "următorul titlu aparține secțiunii. Ce este înaintea primului titlu este antetul."),
    ("matches", "Expresii", "Fiecare expresie caută în partea potrivită a textului: contactele peste tot, numele în "
                            "antet, perioadele și diplomele în secțiunile lor."),
    ("data", "Date", "Potrivirile devin câmpuri: o perioadă începe o intrare nouă, iar funcția și angajatorul se iau "
                     "din rândurile de lângă ea. Rezultatul este obiectul CVData, exportat ca JSON."),
)

READERS = {
    ".pdf": "pypdf extrage textul fiecărei pagini, în ordinea în care este scris în PDF. La două coloane, "
            "ordinea poate fi amestecată.",
    ".docx": "python-docx parcurge paragrafele și tabelele în ordinea din document; celulele unui rând sunt "
             "separate prin tab (formatul Europass ține totul în tabele).",
    ".html": "Expresiile HTML_* lucrează direct pe sursă: elimină comentariile și blocurile <script>/<style>, "
             "păstrează adresele din href și transformă tagurile de bloc în rânduri noi.",
    ".txt": "Fișierul text este citit direct; codificarea este încercată pe rând: UTF-8, UTF-16, CP1250.",
}
READERS[".htm"] = READERS[".html"]
READERS[".md"] = READERS[".txt"]


def reader_note(source: str) -> str:
    return READERS.get(Path(source).suffix.lower(), "")


# --------------------------------------------------------------------------- #
# 2. Normalizare: ce reguli s-au aplicat și unde s-a schimbat textul
# --------------------------------------------------------------------------- #
def _chars(predicate) -> str:
    """Clasa de caractere cu cheile din tabelul de normalizare care îndeplinesc condiția."""
    return "[" + "".join(re.escape(chr(k)) for k, v in _TRANSLATE.items() if predicate(chr(k), v)) + "]"


NORMALIZATION_RULES = (
    ("ș / ț cu sedilă → cu virgulă", re.compile(_chars(lambda k, v: k in "şŞţŢ"))),
    ("spații speciale → spațiu", re.compile(_chars(lambda k, v: v == " "))),
    ("caractere invizibile eliminate", re.compile(_chars(lambda k, v: v is None))),
    ("marcatori și glife PDF → „•”", re.compile(_chars(lambda k, v: v == "•" and k != "•") + "|[-]")),
    ("salt de pagină → rând nou", re.compile("\x0c")),
    ("„\\r” (rânduri Windows) eliminat", re.compile("\r")),
    ("caractere de control eliminate", re.compile(r"[\x00-\x08\x0b\x0e-\x1f]")),
    ("spații repetate → unul", re.compile(r"[^\S\n\t\r]{2,}")),
    ("spații la sfârșit de rând", re.compile(r"[ \t]+(?=\r?\n)")),
    ("rânduri goale repetate", re.compile(r"(?:\r?\n){3,}")),
)


def normalization_report(raw: str) -> list[tuple[str, int]]:
    """Câte locuri a schimbat fiecare regulă de normalizare (doar regulile folosite)."""
    report = [(label, sum(1 for _ in regex.finditer(raw))) for label, regex in NORMALIZATION_RULES]
    return [(label, n) for label, n in report if n]


def _offsets(lines: list[str]) -> list[int]:
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    return offsets


def diff_ranges(before: str, after: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Ce s-a eliminat din ``before`` și ce s-a schimbat în ``after``: liste de (început, sfârșit).

    Întâi se compară rândurile, apoi, doar în rândurile diferite, caracterele; așa comparația
    rămâne rapidă și pentru CV-uri lungi.
    """
    a_lines, b_lines = before.splitlines(keepends=True), after.splitlines(keepends=True)
    a_off, b_off = _offsets(a_lines), _offsets(b_lines)
    removed: list[tuple[int, int]] = []
    changed: list[tuple[int, int]] = []
    # Rândurile sunt potrivite după conținut, fără să conteze spațiile (un rând cu spații la final
    # este „același” rând); diferențele de caractere se caută apoi în fiecare pereche.
    keys_a = [" ".join(line.split()) for line in a_lines]
    keys_b = [" ".join(line.split()) for line in b_lines]
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, keys_a, keys_b, autojunk=False).get_opcodes():
        a0, a1, b0, b1 = a_off[i1], a_off[i2], b_off[j1], b_off[j2]
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if a_lines[i] != b_lines[j]:
                    _diff_chars(before, after, a_off[i], a_off[i + 1], b_off[j], b_off[j + 1], removed, changed)
            continue
        if tag == "delete":
            removed.append((a0, a1))
            continue
        if tag == "insert":
            changed.append((b0, b1))
            continue
        # Același număr de rânduri (cazul obișnuit: în fiecare rând s-au schimbat câteva caractere):
        # rândurile se compară două câte două. Altfel, tot blocul deodată.
        if i2 - i1 == j2 - j1:
            pairs = [(a_off[i], a_off[i + 1], b_off[j], b_off[j + 1]) for i, j in zip(range(i1, i2), range(j1, j2))]
        else:
            pairs = [(a0, a1, b0, b1)]
        for x0, x1, y0, y1 in pairs:
            _diff_chars(before, after, x0, x1, y0, y1, removed, changed)
    return removed, changed


def _diff_chars(before, after, a0, a1, b0, b1, removed, changed) -> None:
    old, new = before[a0:a1], after[b0:b1]
    if len(old) * len(new) > 4_000_000:  # bucăți uriașe: se marchează întregi
        removed.append((a0, a1))
        changed.append((b0, b1))
        return
    for t, x1, x2, y1, y2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if t in ("replace", "delete"):
            removed.append((a0 + x1, a0 + x2))
        if t in ("replace", "insert"):
            changed.append((b0 + y1, b0 + y2))


# --------------------------------------------------------------------------- #
# 1. Citire: ce elimină expresiile HTML_* din sursa unei pagini web
# --------------------------------------------------------------------------- #
def html_ranges(source: str) -> list[tuple[int, int, str]]:
    """(început, sfârșit, tip) în sursa HTML; tip: comment | hidden | href | tag."""
    found: list[tuple[int, int, str]] = []

    def free(start: int, end: int) -> bool:
        return not any(s < end and start < e for s, e, kind in found if kind in ("comment", "hidden"))

    for kind, regex in (("comment", P.HTML_COMMENT), ("hidden", P.HTML_HIDDEN)):
        found += [(m.start(), m.end(), kind) for m in regex.finditer(source) if free(m.start(), m.end())]
    hrefs = [(m.start("href"), m.end("href")) for m in P.HTML_LINK.finditer(source) if free(m.start(), m.end())]
    found += [(s, e, "href") for s, e in hrefs]
    for m in P.HTML_TAG.finditer(source):
        if not free(m.start(), m.end()):
            continue
        # <a href="…">: adresa păstrată are culoarea ei, tagul este împărțit în jurul ei
        pos = m.start()
        for s, e in hrefs:
            if m.start() <= s and e <= m.end():
                found.append((pos, s, "tag"))
                pos = e
        found.append((pos, m.end(), "tag"))
    return sorted(found)


# --------------------------------------------------------------------------- #
# Cifrele afișate la fiecare etapă
# --------------------------------------------------------------------------- #
def stage_stats(result: Result) -> dict[str, list[str]]:
    def n(value: int) -> str:
        return f"{value:,}".replace(",", ".")

    patterns_used = len({s.pattern for s in result.spans})
    return {
        "read": [f"{n(len(result.raw))} caractere citite", f"{n(result.raw.count(chr(10)) + 1)} rânduri"],
        "normalize": [f"{n(len(result.raw))} → {n(len(result.text))} caractere"],
        "sections": [f"{len(result.sections)} secțiuni"],
        "matches": [f"{n(len(result.spans))} potriviri", f"{patterns_used} expresii cu potriviri"],
        "data": [f"{result.field_count} valori extrase", f"{result.elapsed_ms:.0f} ms în total"],
    }
