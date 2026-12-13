"""Radiografia PDF-ului: unde se află pe pagină fiecare potrivire găsită în text.

Textul analizat vine din pypdf, iar pagina este desenată de QtPdf, care are propriul text
(cu pozițiile fiecărui caracter). Cele două texte diferă doar prin spații și rânduri noi
(„Graph ic De sign” față de „Graph ic Design”), așa că sunt comparate **fără spații**:

1. ``squeeze`` păstrează doar caracterele care nu sunt spații, aduse la aceeași formă
   (litere mici, fără diacritice, cratime și ghilimele unificate) și ține minte poziția
   fiecăruia în textul inițial;
2. ``locate`` caută fiecare potrivire, astfel comprimată, în textul comprimat al paginilor
   și transformă poziția găsită înapoi în (pagină, început, lungime) pentru QtPdf.

Modulul nu depinde de Qt.
"""

from __future__ import annotations

import bisect
import unicodedata
from dataclasses import dataclass

from .extractor import _TRANSLATE, Span

# Variante ale aceluiași semn, scrise diferit de cele două biblioteci.
_SAME = str.maketrans({
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
    "’": "'", "‘": "'", "`": "'", "“": '"', "”": '"', "„": '"',
    "▪": "•", "●": "•", "◦": "•", "■": "•", "·": "•",
})
SKIP = {"section"}  # titlurile de secțiune nu primesc chenar: ar acoperi pagina cu dreptunghiuri


def _canon(c: str) -> str:
    c = c.translate(_TRANSLATE)
    if not c:
        return ""
    if "" <= c <= "":
        return "•"
    c = unicodedata.normalize("NFKD", c)  # „ﬁ” -> „fi”, „ș” -> „s” + virgulă
    c = "".join(ch for ch in c if not unicodedata.combining(ch))
    return c.lower().translate(_SAME)


def squeeze(text: str) -> tuple[str, list[int]]:
    """Textul fără spații, adus la o formă comună, și poziția fiecărui caracter în ``text``."""
    chars: list[str] = []
    index: list[int] = []
    for i, c in enumerate(text):
        for ch in _canon(c):
            if not ch.isspace():
                chars.append(ch)
                index.append(i)
    return "".join(chars), index


@dataclass(frozen=True)
class Placement:
    span: Span
    page: int
    start: int  # în textul QtPdf al paginii
    length: int


def locate(spans: list[Span], text: str, page_texts: list[str]) -> list[Placement | None]:
    """Pentru fiecare potrivire: unde este în textul paginilor (``None`` dacă nu a fost găsită)."""
    doc_parts, owners = [], []
    for page, page_text in enumerate(page_texts):
        chars, index = squeeze(page_text)
        doc_parts.append(chars)
        owners += [(page, i) for i in index]
    doc = "".join(doc_parts)
    text_chars, text_index = squeeze(text)

    result: list[Placement | None] = []
    anchor_text, anchor_doc = 0, 0  # ultima pereche (poziție în text, poziție în pagini) găsită
    for span in spans:
        needle = squeeze(text[span.start:span.end])[0]
        if not needle or span.pattern in SKIP:
            result.append(None)
            continue
        here = bisect.bisect_left(text_index, span.start)  # al câtelea caracter (fără spații) din text
        # Unde ar trebui să fie, dacă paginile au același text ca pypdf de la ultima potrivire încoace.
        expected = max(0, anchor_doc + (here - anchor_text))
        pos = doc.find(needle, max(0, expected - 2))
        if pos < 0:
            pos = doc.find(needle)  # ordine diferită (două coloane): se caută de la început
        if pos < 0:
            result.append(None)
            continue
        anchor_text, anchor_doc = here, pos
        page, first = owners[pos]
        last_page, last = owners[pos + len(needle) - 1]
        if last_page != page:  # potrivire ruptă între două pagini: rămâne partea de pe prima
            last = max(i for p, i in owners[pos:pos + len(needle)] if p == page)
        result.append(Placement(span, page, first, last - first + 1))
    return result
