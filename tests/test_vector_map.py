"""Teste pentru harta vectorilor (fără Docker: conexiunea este falsă; vectorii sunt construiți aici)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")

from cvparser import store  # noqa: E402
from cvparser import vector_map as V  # noqa: E402


def cluster(center, count, seed):
    """``count`` vectori de 16 numere în jurul unei direcții."""
    rng = np.random.default_rng(seed)
    return np.asarray(center, dtype=float) + rng.normal(0, 0.03, (count, 16))


A, B = np.eye(16)[0], np.eye(16)[5]
VECTORS = np.vstack([cluster(A, 6, 1), cluster(B, 6, 2)])


def test_projection_keeps_groups_apart():
    proj = V.project(VECTORS)
    assert proj.points.shape == (12, 2)
    first, second = proj.points[:6], proj.points[6:]
    gap = np.linalg.norm(first.mean(axis=0) - second.mean(axis=0))
    spread = max(first.std(axis=0).max(), second.std(axis=0).max())
    assert gap > 5 * spread  # cele două grupuri rămân despărțite pe hartă
    assert proj.explained[0] > 0.8 and proj.explained[0] >= proj.explained[1] >= 0
    assert np.allclose(np.linalg.norm(proj.vectors, axis=1), 1)


def test_place_puts_a_known_vector_on_its_point():
    proj = V.project(VECTORS)
    assert np.allclose(V.place(proj, VECTORS[3] * 7), proj.points[3])  # lungimea vectorului nu contează


def test_nearest_uses_the_full_space():
    proj = V.project(VECTORS)
    hits = V.nearest(proj, B, 4)
    assert len(hits) == 4 and all(index >= 6 for index, _ in hits)
    scores = [score for _, score in hits]
    assert scores == sorted(scores, reverse=True) and scores[0] > 0.95
    assert V.nearest(proj, A, 1)[0][0] < 6


def test_bounds_include_the_query():
    proj = V.project(VECTORS)
    x0, y0, x1, y1 = V.bounds(proj)
    assert x0 < proj.points[:, 0].min() and x1 > proj.points[:, 0].max()
    far = (x1 + 1.0, y1 + 1.0)
    bx0, by0, bx1, by1 = V.bounds(proj, [far])
    assert bx1 > far[0] and by1 > far[1] and bx0 <= x0


def test_density_peaks_where_the_points_are():
    proj = V.project(VECTORS)
    box = V.bounds(proj)
    grid = V.density(proj, box, cols=40, rows=30)
    assert grid.shape == (30, 40) and grid.max() == pytest.approx(1.0) and grid.min() >= 0
    x0, y0, x1, y1 = box
    cx, cy = proj.points[:6].mean(axis=0)
    col, row = int((cx - x0) / (x1 - x0) * 39), int((cy - y0) / (y1 - y0) * 29)
    assert grid[row, col] > 0.5 > grid[0, 20]  # dens lângă un grup, gol la margine, între grupuri


def test_few_fragments_do_not_break_the_projection():
    one = V.project([A])
    assert one.points.tolist() == [[0.0, 0.0]] and one.explained == (0.0, 0.0)
    two = V.project([A, B])
    assert two.points.shape == (2, 2) and two.explained[1] == pytest.approx(0.0, abs=1e-9)
    with pytest.raises(store.StoreError, match="Niciun fragment"):
        V.project([])


def test_load_reads_fragments_and_vectors():
    rows = [
        ("Ana", "/cv/ana.pdf", "educație", "Licență  în\nInformatică", json.dumps([0.5, 1.0])),
        (None, "/cv/x.txt", "experiență", "Programator", "[1,0]"),
    ]
    closed = []
    conn = SimpleNamespace(execute=lambda sql: SimpleNamespace(fetchall=lambda: rows), close=lambda: closed.append(1))
    fragments, vectors = V.load(conn)
    assert vectors == [[0.5, 1.0], [1, 0]] and not closed  # conexiunea primită nu este închisă
    assert fragments[0] == V.Fragment("Ana", "/cv/ana.pdf", "educație", "Licență în Informatică")
    assert (fragments[0].group, fragments[1].group, fragments[1].name) == ("Studii", V.OTHER_GROUP, "")


def test_group_anchors_sit_inside_their_group():
    proj = V.project(VECTORS)
    fragments = [V.Fragment("x", "/x", "educație" if i < 6 else "experiență", "") for i in range(12)]
    fragments.append(V.Fragment("x", "/x", "limbi", ""))  # un singur fragment nu primește etichetă
    proj = V.project(np.vstack([VECTORS, A + B]))
    anchors = V.group_anchors(fragments, proj)
    assert [name for name, _x, _y in anchors] == ["Studii", V.OTHER_GROUP]
    name, x, y = anchors[0]
    assert np.allclose((x, y), proj.points[:6].mean(axis=0))
