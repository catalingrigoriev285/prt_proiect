"""Harta vectorilor: fragmentele din pgvector aduse la două dimensiuni.

Un vector are 1024 de numere și nu poate fi desenat. ``project`` îl proiectează pe cele două direcții
în care fragmentele diferă cel mai mult (analiza componentelor principale, prin descompunerea SVD din
``numpy``). Fragmentele cu sens apropiat ajung aproape unul de altul. O întrebare este așezată pe aceeași
hartă cu ``place``, iar vecinii ei sunt căutați cu ``nearest`` în spațiul complet, nu pe hartă: sunt
aceleași fragmente pe care le-ar întoarce pgvector cu operatorul ``<=>``.

Modulul nu depinde de Qt; este folosit de pagina „Harta vectorilor”.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from . import store

SELECT_CHUNKS = """
SELECT c.name, c.source, k.kind, k.content, k.embedding::text
FROM cv_chunks k JOIN cvs c ON c.id = k.cv_id
ORDER BY c.name, k.id
"""
# Fragmentele se grupează pe hartă după ce descriu; fiecare grup primește o etichetă.
OTHER_GROUP = "Experiență și competențe"
GROUPS = {"educație": "Studii", "limbi": "Limbi străine"}


@dataclass
class Fragment:
    name: str
    source: str
    kind: str
    content: str

    @property
    def group(self) -> str:
        return GROUPS.get(self.kind, OTHER_GROUP)


@dataclass
class Projection:
    vectors: Any  # n × d, fiecare rând cu lungimea 1
    points: Any  # n × 2, pozițiile pe hartă
    mean: Any  # d
    axes: Any  # 2 × d, direcțiile hărții
    explained: tuple[float, float]  # cât din variația fragmentelor păstrează fiecare axă


def _numpy():
    try:
        import numpy
    except ImportError as exc:
        raise store.StoreError("Lipsește biblioteca „numpy”. Rulați: pip install -r requirements.txt") from exc
    return numpy


def _unit(np, vectors):
    vectors = np.asarray(vectors, dtype=float)
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.where(norms == 0, 1.0, norms)


def load(conn: Any = None) -> tuple[list[Fragment], list[list[float]]]:
    """Toate fragmentele din baza de date, cu vectorii lor."""
    own = conn is None
    conn = store.connect() if own else conn
    try:
        rows = conn.execute(SELECT_CHUNKS).fetchall()
    finally:
        if own:
            conn.close()
    fragments = [Fragment(name or "", source, kind, " ".join(content.split())) for name, source, kind, content, _ in rows]
    return fragments, [json.loads(row[4]) for row in rows]


def project(vectors) -> Projection:
    """Proiectează vectorii pe primele două componente principale."""
    np = _numpy()
    unit = _unit(np, vectors)
    if unit.ndim != 2 or not len(unit):
        raise store.StoreError("Niciun fragment în baza de date. Deschideți un CV sau rulați: python main.py --index FIȘIER")
    mean = unit.mean(axis=0)
    _, singular, rows = np.linalg.svd(unit - mean, full_matrices=False)
    axes = np.zeros((2, unit.shape[1]))
    axes[: min(2, len(rows))] = rows[:2]
    total = float(np.sum(singular**2)) or 1.0
    share = [float(s**2) / total for s in singular[:2]] + [0.0, 0.0]
    return Projection(unit, (unit - mean) @ axes.T, mean, axes, (share[0], share[1]))


def place(projection: Projection, vector) -> tuple[float, float]:
    """Poziția pe hartă a unui vector nou (de exemplu al unei întrebări)."""
    np = _numpy()
    x, y = (_unit(np, vector) - projection.mean) @ projection.axes.T
    return float(x), float(y)


def nearest(projection: Projection, vector, k: int = 5) -> list[tuple[int, float]]:
    """Cele mai apropiate ``k`` fragmente de ``vector``: (indice, asemănare cosinus), în spațiul complet."""
    np = _numpy()
    scores = projection.vectors @ _unit(np, vector)
    order = np.argsort(-scores)[:k]
    return [(int(i), float(scores[i])) for i in order]


def bounds(projection: Projection, extra: list[tuple[float, float]] = (), pad: float = 0.12) -> tuple[float, float, float, float]:
    """Marginile hărții (x0, y0, x1, y1), cu loc pentru punctele din ``extra`` și puțin spațiu în jur."""
    np = _numpy()
    pts = np.vstack([projection.points, *[np.array([p]) for p in extra]]) if len(extra) else projection.points
    (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
    dx, dy = max(x1 - x0, 1e-6) * pad, max(y1 - y0, 1e-6) * pad
    return float(x0 - dx), float(y0 - dy), float(x1 + dx), float(y1 + dy)


def density(projection: Projection, box: tuple[float, float, float, float], cols: int = 160, rows: int = 120):
    """Cât de îngrămădite sunt fragmentele în fiecare celulă a hărții: matrice ``rows × cols`` cu valori între 0 și 1.

    Fiecare punct adaugă o pată gaussiană în jurul lui. Primul rând este partea de jos a hărții.
    """
    np = _numpy()
    pts = projection.points
    x0, y0, x1, y1 = box
    spread = float(pts.std(axis=0).mean()) or max(x1 - x0, y1 - y0) / 10
    h = spread * len(pts) ** (-1 / 6) * 0.8
    gx, gy = np.meshgrid(np.linspace(x0, x1, cols), np.linspace(y0, y1, rows))
    d2 = (gx[..., None] - pts[:, 0]) ** 2 + (gy[..., None] - pts[:, 1]) ** 2
    grid = np.exp(-d2 / (2 * h * h)).sum(axis=-1)
    return grid / (grid.max() or 1.0)


def group_anchors(fragments: list[Fragment], projection: Projection) -> list[tuple[str, float, float]]:
    """Unde se scrie numele fiecărui grup: (nume, x, y), în mijlocul fragmentelor grupului."""
    np = _numpy()
    out = []
    for group in dict.fromkeys(f.group for f in fragments):
        pts = projection.points[[f.group == group for f in fragments]]
        if len(pts) >= 2:  # un singur fragment nu este un grup
            out.append((group, float(pts[:, 0].mean()), float(pts[:, 1].mean())))
    return out
