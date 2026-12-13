"""Teste pentru mărimea interfeței (foaia de stil și dimensiunile scalate)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from cvparser import theme as T  # noqa: E402


@pytest.fixture(autouse=True)
def reset_scale():
    yield
    T.set_scale(1.0)


def test_points_become_pixels_as_on_windows():
    # 10pt = 13,3 px la 96 dpi; pe macOS (72 dpi) „10pt” ar ieși 10 px
    assert T._scale_qss("font-size: 10pt;") == "font-size: 13px;"
    assert T._scale_qss("font-size: 8.5pt;") == "font-size: 11px;"


def test_sizes_follow_the_scale():
    T.set_scale(1.5)
    assert T._scale_qss("font-size: 10pt; padding: 10px 12px;") == "font-size: 20px; padding: 15px 18px;"
    assert T.px(232) == 348
    assert T.icon_size(16).width() == 24


def test_hairlines_stay_thin():
    T.set_scale(2.0)
    assert T._scale_qss("border: 1px solid; max-height: 1px; border: 2px dashed") == (
        "border: 1px solid; max-height: 1px; border: 4px dashed"
    )


def test_scale_is_clamped():
    T.set_scale(5)
    assert T.get_scale() == T.SCALES[-1]
    T.set_scale(0.1)
    assert T.get_scale() == T.SCALES[0]


def test_whole_stylesheet_has_no_points_left():
    for theme in T.THEMES:
        assert "pt;" not in T.stylesheet(theme)
