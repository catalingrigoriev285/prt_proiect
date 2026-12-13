"""Fotografia din CV: căutată în PDF, DOCX și HTML.

Un CV poate avea multe imagini (iconițe, logouri, fundaluri). Păstrăm doar una
care arată a fotografie:
  * cel puțin 100 px pe latura mică;
  * aproape pătrată (raport între 0.6 și 1.7);
  * multe culori diferite: o fotografie are mii, o iconiță are câteva sute.
Dintre acestea o alegem pe cea mai mare.
"""

from __future__ import annotations

import base64
import io
import logging
from pathlib import Path

from . import patterns as P

MIN_SIDE = 100
MIN_RATIO, MAX_RATIO = 0.6, 1.7
MIN_COLORS = 2000


IMAGE_FORMATS = (".pdf", ".docx", ".html", ".htm")


def pillow_installed() -> bool:
    """Pillow citește imaginile; fără el nu putem găsi fotografia."""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


def find_photo(path: str | Path) -> bytes | None:
    """Întoarce fotografia (PNG/JPEG) sau None dacă CV-ul nu are una."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in IMAGE_FORMATS or not pillow_installed():
        return None
    try:
        if ext == ".pdf":
            images = _pdf_images(path)
        elif ext == ".docx":
            images = _docx_images(path)
        else:
            images = _html_images(path)
    except Exception:  # o imagine stricată nu trebuie să oprească analiza CV-ului
        return None

    best, best_area = None, 0
    for data in images:
        size = _photo_size(data)
        if size and size[0] * size[1] > best_area:
            best, best_area = data, size[0] * size[1]
    return best


def _photo_size(data: bytes) -> tuple[int, int] | None:
    """Mărimea imaginii, dacă arată a fotografie; altfel None."""
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(data))
        width, height = image.size
        if min(width, height) < MIN_SIDE or not MIN_RATIO <= width / height <= MAX_RATIO:
            return None
        colors = image.convert("RGB").getcolors(maxcolors=width * height)
        if len(colors) < MIN_COLORS:
            return None  # iconiță, logo sau imagine goală
        return width, height
    except Exception:
        return None


def _pdf_images(path: Path) -> list[bytes]:
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = PdfReader(str(path))
    if not reader.pages:
        return []
    # Doar prima pagină: acolo este fotografia.
    return [image.data for image in reader.pages[0].images]


def _docx_images(path: Path) -> list[bytes]:
    import docx

    document = docx.Document(str(path))
    # Imaginile din document și din antetul paginii (Europass pune adesea poza în antet).
    parts = [document.part]
    for section in document.sections:
        if not section.header.is_linked_to_previous:  # secțiunea are antetul ei
            parts.append(section.header.part)
    images = []
    for part in parts:
        for rel in part.rels.values():
            if "image" in rel.reltype and not rel.is_external:
                images.append(rel.target_part.blob)
    return images


def _html_images(path: Path) -> list[bytes]:
    source = path.read_text(encoding="utf-8", errors="replace")
    images = []
    for match in P.HTML_IMG.finditer(source):
        src = match.group("src").strip()
        embedded = P.DATA_URI.match(src)
        if embedded:                                  # imagine pusă direct în pagină
            images.append(base64.b64decode(embedded.group("data")))
        elif "://" not in src:                        # fișier lângă pagină; linkurile web sunt sărite
            file = path.parent / src
            if file.is_file():
                images.append(file.read_bytes())
    return images
