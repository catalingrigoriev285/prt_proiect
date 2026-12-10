"""Citirea fișierelor: PDF, DOCX, HTML și text simplu -> text."""

from __future__ import annotations

import html
import logging
import re
from pathlib import Path

from . import patterns as P

SUPPORTED = (".pdf", ".docx", ".html", ".htm", ".txt", ".md")
FILE_FILTER = "CV (*.pdf *.docx *.html *.htm *.txt *.md);;Toate fișierele (*)"


class ReaderError(Exception):
    """Fișierul nu poate fi citit; mesajul este afișat utilizatorului."""


def read_file(path: str | Path) -> str:
    path = Path(path)
    if not path.is_file():
        raise ReaderError(f"Fișierul nu există: {path}")
    ext = path.suffix.lower()
    if ext == ".pdf":
        text = _read_pdf(path)
    elif ext == ".docx":
        text = _read_docx(path)
    elif ext in (".html", ".htm"):
        text = html_to_text(_read_text(path))
    elif ext in (".txt", ".md"):
        text = _read_text(path)
    elif ext == ".doc":
        raise ReaderError("Formatul vechi .doc nu este suportat. Salvați documentul ca .docx sau .pdf.")
    else:
        raise ReaderError(f"Tip de fișier nesuportat: „{ext or path.name}”.\nFormate acceptate: {', '.join(SUPPORTED)}")
    if not text.strip():
        raise ReaderError("Fișierul nu conține text.")
    return text


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1250"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            continue
    return raw.decode("latin-1")


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as exc:
        raise ReaderError("Lipsește biblioteca „pypdf”. Rulați: pip install -r requirements.txt") from exc
    try:
        logging.getLogger("pypdf").setLevel(logging.ERROR)  # avertismentele despre PDF-uri imperfecte
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ReaderError("PDF-ul este protejat cu parolă.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except ReaderError:
        raise
    except (PyPdfError, OSError, ValueError, KeyError) as exc:
        raise ReaderError(f"PDF-ul nu poate fi citit: {exc}") from exc
    text = "\n".join(pages)
    if not text.strip():
        raise ReaderError(
            "PDF-ul nu conține text. Probabil este scanat (imagini); "
            "este nevoie de OCR înainte de analiză."
        )
    return text


def _read_docx(path: Path) -> str:
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise ReaderError("Lipsește biblioteca „python-docx”. Rulați: pip install -r requirements.txt") from exc
    try:
        document = docx.Document(str(path))
    except Exception as exc:  # python-docx ridică tipuri diferite pentru arhive invalide
        raise ReaderError(f"Documentul Word nu poate fi citit: {exc}") from exc

    lines: list[str] = []
    # Paragrafele și tabelele sunt parcurse în ordinea din document (CV-urile
    # Europass țin aproape tot conținutul în tabele).
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            lines.append(Paragraph(child, document).text)
        elif tag == "tbl":
            for row in Table(child, document).rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = " ".join(cell.text.split())
                    if value and (not cells or cells[-1] != value):  # celulele unite se repetă
                        cells.append(value)
                if cells:
                    lines.append("\t".join(cells))
    return "\n".join(lines)


def html_to_text(source: str) -> str:
    """Transformă HTML în text folosind doar expresii regulate."""
    text = P.HTML_COMMENT.sub("", source)
    text = P.HTML_HIDDEN.sub("", text)
    text = re.sub(r"\s+", " ", text)  # rândurile din sursa HTML nu au semnificație

    def keep_href(match: re.Match) -> str:
        href = html.unescape(match.group("href")).strip()
        label = match.group("text")
        href = re.sub(r"^(?:mailto|tel):", "", href, flags=re.IGNORECASE).split("?")[0]
        if not href or href.startswith(("#", "javascript:")):
            return label
        visible = html.unescape(P.HTML_TAG.sub("", label))
        bare = re.sub(r"^https?://(?:www\.)?", "", href).rstrip("/")
        if bare.lower() in visible.lower():  # adresa este deja în textul vizibil
            return label
        return f"{label} ({href})"

    text = P.HTML_LINK.sub(keep_href, text)
    text = P.HTML_CELL.sub("\t", text)
    text = P.HTML_BLOCK.sub("\n", text)
    text = P.HTML_TAG.sub("", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \xa0]+", " ", line).strip(" \t") for line in text.split("\n")]
    return "\n".join(line for line in lines if line)  # fără rândurile goale lăsate de taguri
