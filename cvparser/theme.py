"""Tema interfeței: culori, foaia de stil Qt (QSS) și pictograme SVG desenate din cod."""

from __future__ import annotations

import re

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

LIGHT = {
    "bg": "#F3F5F9", "surface": "#FFFFFF", "hover": "#F1F5F9", "border": "#E2E8F0", "borderStrong": "#CBD5E1",
    "text": "#0F172A", "muted": "#64748B", "disabled": "#A8B3C4",
    "accent": "#4F46E5", "accentHover": "#4338CA", "accentPressed": "#3730A3", "accentText": "#4338CA",
    "chipBg": "#EEF2FF", "chipText": "#3730A3", "scroll": "#CBD5E1", "danger": "#DC2626",
    "side": "#0F172A", "sideHover": "#1E293B", "sideText": "#CBD5E1", "sideMuted": "#7C8AA0",
}
DARK = {
    "bg": "#0B1120", "surface": "#131B2C", "hover": "#1C2638", "border": "#243044", "borderStrong": "#3A4A63",
    "text": "#E6EAF2", "muted": "#94A3B8", "disabled": "#55627A",
    "accent": "#6366F1", "accentHover": "#7477F5", "accentPressed": "#4F46E5", "accentText": "#A5B4FC",
    "chipBg": "#262B55", "chipText": "#C7D2FE", "scroll": "#334155", "danger": "#F87171",
    "side": "#070C18", "sideHover": "#151E30", "sideText": "#CBD5E1", "sideMuted": "#6B7A92",
}
THEMES = {"light": LIGHT, "dark": DARK}

# Culorile de evidențiere din text: câmp -> (etichetă, fundal/text luminos, fundal/text întunecat)
FIELDS = {
    "name": ("Nume", ("#FDE68A", "#713F12"), ("#854D0E", "#FEF9C3")),
    "contact": ("Contact", ("#BFDBFE", "#1E3A8A"), ("#1E40AF", "#DBEAFE")),
    "personal": ("Date personale", ("#E9D5FF", "#581C87"), ("#6B21A8", "#F3E8FF")),
    "section": ("Titluri de secțiuni", ("#E2E8F0", "#0F172A"), ("#475569", "#F8FAFC")),
    "date": ("Perioade", ("#BBF7D0", "#14532D"), ("#166534", "#DCFCE7")),
    "experience": ("Experiență", ("#FED7AA", "#7C2D12"), ("#9A3412", "#FFEDD5")),
    "education": ("Studii", ("#FBCFE8", "#831843"), ("#9D174D", "#FCE7F3")),
    "language": ("Limbi", ("#99F6E4", "#134E4A"), ("#115E59", "#CCFBF1")),
    "skill": ("Competențe", ("#C7D2FE", "#312E81"), ("#3730A3", "#E0E7FF")),
}


def field_colors(field: str, theme: str) -> tuple[str, str]:
    _, light, dark = FIELDS[field]
    return dark if theme == "dark" else light


QSS = """
QWidget { color: @text; font-size: 10pt; }
#Root, QMainWindow { background: @bg; }
QLabel { background: transparent; }
QToolTip { background: @side; color: #FFFFFF; border: none; padding: 5px 8px; }

#Sidebar { background: @side; }
#Brand { color: #FFFFFF; font-size: 15pt; font-weight: 700; }
#BrandSub { color: @sideMuted; font-size: 8.5pt; }
#NavLabel { color: @sideMuted; font-size: 8pt; font-weight: 700; }
QPushButton#Nav {
    text-align: left; padding: 10px 12px; border: none; border-radius: 8px;
    color: @sideText; background: transparent; font-size: 10.5pt; font-weight: 500;
}
QPushButton#Nav:hover { background: @sideHover; color: #FFFFFF; }
QPushButton#Nav:checked { background: @accent; color: #FFFFFF; font-weight: 600; }

#Header { background: @surface; border-bottom: 1px solid @border; }
#Title { font-size: 14pt; font-weight: 600; }
#Subtitle { color: @muted; font-size: 9pt; }
#StatusBar { background: @surface; border-top: 1px solid @border; }
#StatusBar QLabel { color: @muted; font-size: 9pt; }

QPushButton#Primary {
    background: @accent; color: #FFFFFF; border: none; border-radius: 8px;
    padding: 9px 16px; font-weight: 600;
}
QPushButton#Primary:hover { background: @accentHover; }
QPushButton#Primary:pressed { background: @accentPressed; }
QPushButton#Secondary {
    background: @surface; color: @text; border: 1px solid @border; border-radius: 8px;
    padding: 8px 14px; font-weight: 500;
}
QPushButton#Secondary:hover { background: @hover; border-color: @borderStrong; }
QPushButton#Secondary:disabled { color: @disabled; }

#Card, #Stat { background: @surface; border: 1px solid @border; border-radius: 12px; }
#CardTitle { color: @muted; font-size: 8.5pt; font-weight: 700; }
#Name { font-size: 18pt; font-weight: 700; }
#Role { color: @muted; font-size: 10.5pt; }
#Avatar { background: @accent; color: #FFFFFF; border-radius: 30px; font-size: 16pt; font-weight: 700; }
#Summary { color: @muted; }
#StatValue { font-size: 17pt; font-weight: 700; color: @accentText; }
#StatLabel { color: @muted; font-size: 9pt; }
#Chip { background: @chipBg; color: @chipText; border-radius: 12px; padding: 4px 11px; font-size: 9.5pt; }
#Chip[kind="plain"] { background: @hover; color: @text; border: 1px solid @border; }
#Badge { background: @chipBg; color: @chipText; border-radius: 9px; padding: 2px 8px; font-size: 8.5pt; font-weight: 600; }
#Period { color: @accentText; font-size: 9.5pt; font-weight: 600; }
#EntryTitle { font-size: 10.5pt; font-weight: 600; }
#EntryOrg { color: @muted; }
#EntryDetails { color: @muted; font-size: 9.5pt; }
#Sep { background: @border; border: none; max-height: 1px; min-height: 1px; }
#Hint { color: @muted; font-size: 9.5pt; }

#DropZone { background: @surface; border: 2px dashed @borderStrong; border-radius: 18px; }
#DropZone[active="true"] { border-color: @accent; background: @chipBg; }
#DropTitle { font-size: 15pt; font-weight: 600; }

QTextEdit, QPlainTextEdit {
    background: @surface; color: @text; border: 1px solid @border; border-radius: 10px;
    padding: 8px; selection-background-color: @accent; selection-color: #FFFFFF;
}
QTextEdit#Flat, QPlainTextEdit#Flat { border: none; padding: 0; background: transparent; }

QTableWidget {
    background: transparent; border: none; gridline-color: transparent; outline: none;
    alternate-background-color: transparent;
}
QTableWidget::item { padding: 7px 8px; border-bottom: 1px solid @border; }
QTableWidget::item:selected { background: @chipBg; color: @text; }
QHeaderView { background: transparent; }
QHeaderView::section {
    background: transparent; color: @muted; border: none; border-bottom: 1px solid @border;
    padding: 6px 8px; font-size: 8.5pt; font-weight: 700;
}
QTableCornerButton::section { background: transparent; border: none; }

QScrollArea, #ScrollBody { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: @scroll; border-radius: 3px; min-height: 32px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: @scroll; border-radius: 3px; min-width: 32px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QAbstractScrollArea::corner { background: transparent; border: none; }
QSplitter::handle { background: transparent; }

QMessageBox, QFileDialog { background: @surface; }

#Bubble { border-radius: 12px; }
#Bubble[role="user"] { background: @accent; }
#Bubble[role="assistant"] { background: @surface; border: 1px solid @border; }
#Bubble[role="error"] { background: @surface; border: 1px solid @danger; }
#BubbleText[role="user"] { color: #FFFFFF; }
#ToolNote { color: @accentText; font-size: 8.5pt; font-weight: 600; }
QLineEdit#ChatInput {
    background: @surface; color: @text; border: 1px solid @border; border-radius: 10px;
    padding: 10px 12px; selection-background-color: @accent; selection-color: #FFFFFF;
}
QLineEdit#ChatInput:focus { border-color: @accent; }
QLineEdit#ChatInput:disabled { color: @disabled; }
QPushButton#Primary:disabled { background: @borderStrong; }
#SettingTitle { font-size: 11pt; font-weight: 600; }
QPushButton#Segment {
    background: @surface; color: @text; border: 1px solid @border; border-radius: 8px;
    padding: 7px 14px; font-weight: 500;
}
QPushButton#Segment:hover { background: @hover; border-color: @borderStrong; }
QPushButton#Segment:checked { background: @accent; color: #FFFFFF; border-color: @accent; }
QPushButton#Suggest {
    background: @chipBg; color: @chipText; border: none; border-radius: 13px;
    padding: 6px 12px; font-size: 9.5pt;
}
QPushButton#Suggest:hover { background: @accent; color: #FFFFFF; }
QPushButton#Suggest:disabled { color: @disabled; }
#Winner { font-size: 17pt; font-weight: 700; color: @accentText; }
#Card[winner="true"] { border: 2px solid @accent; }
#Best { color: @accentText; font-weight: 700; }
#ErrorText { color: @danger; }
#Place { background: @accent; color: #FFFFFF; border-radius: 9px; padding: 2px 8px; font-size: 8.5pt; font-weight: 700; }
#SmallAvatar { background: @accent; color: #FFFFFF; border-radius: 22px; font-size: 12pt; font-weight: 700; }
"""


# --------------------------------------------------------------------------- #
# Mărimea interfeței
# --------------------------------------------------------------------------- #
SCALES = (0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)  # variantele din Setări
_scale = 1.0


def set_scale(value: float) -> None:
    global _scale
    _scale = min(max(float(value), SCALES[0]), SCALES[-1])


def get_scale() -> float:
    return _scale


def px(value: float) -> int:
    """O dimensiune în pixeli, înmulțită cu mărimea aleasă în Setări."""
    return round(value * _scale)


def icon_size(value: int = 18) -> QSize:
    return QSize(px(value), px(value))


def _scale_qss(qss: str) -> str:
    """Înmulțește mărimile din foaia de stil cu mărimea interfeței și transformă punctele în pixeli.

    Punctele tipografice depind de sistem: Windows socotește 96 de pixeli pe inch, macOS 72, deci
    pe Mac același „10pt” iese cu un sfert mai mic. Mărimile textului sunt scrise în pt așa cum arată
    pe Windows și devin aici pixeli, ca textul să aibă aceeași mărime pe orice sistem.
    """

    def convert(match: re.Match) -> str:
        value, unit = float(match[1]), match[2]
        if unit == "pt":
            return f"{round(value * 96 / 72 * _scale)}px"
        return f"{value:g}px" if value <= 1 else f"{px(value)}px"  # liniile de 1px rămân subțiri

    return re.sub(r"(\d+(?:\.\d+)?)(pt|px)\b", convert, qss)


def stylesheet(theme: str) -> str:
    qss = QSS
    # cheile lungi întâi, ca „@accentHover” să nu fie înlocuit de „@accent”
    for key, value in sorted(THEMES[theme].items(), key=lambda kv: -len(kv[0])):
        qss = qss.replace("@" + key, value)
    return _scale_qss(qss)


# Pictograme (viewBox 24x24, doar contur).
ICONS = {
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 20c0-3.6 3.6-6 8-6s8 2.4 8 6"/>',
    "regex": '<path d="M16 3v10M11.7 5.5l8.6 5M20.3 5.5l-8.6 5"/><circle cx="6" cy="18" r="2"/>',
    "braces": '<path d="M8 4c-2 0-3 1-3 3v2.5C5 11 4 12 3 12c1 0 2 1 2 2.5V17c0 2 1 3 3 3"/>'
              '<path d="M16 4c2 0 3 1 3 3v2.5c0 1.500 1 2.500 2 2.500-1 0-2 1-2 2.500V17c0 2-1 3-3 3"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "download": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500'
           'M17.500 17.500 19 19M5 19l1.500-1.500M17.500 6.500 19 5"/>',
    "chat": '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.700 1.700 0 0 0 .3 1.800l.1.100a2 2 0 1 1-2.800 '
                '2.800l-.1-.1a1.700 1.700 0 0 0-1.800-.3 1.700 1.700 0 0 0-1 1.500V21a2 2 0 1 1-4 0v-.1a1.700 1.700 0 0 0-1.100-1.500 '
                '1.700 1.700 0 0 0-1.800.3l-.1.1a2 2 0 1 1-2.800-2.800l.1-.1a1.700 1.700 0 0 0 .3-1.800 1.700 1.700 0 0 0-1.500-1H3a2 '
                '2 0 1 1 0-4h.1a1.700 1.700 0 0 0 1.500-1.100 1.700 1.700 0 0 0-.3-1.800l-.1-.1a2 2 0 1 1 2.800-2.800l.1.1a1.700 1.700 '
                '0 0 0 1.800.3H9a1.700 1.700 0 0 0 1-1.500V3a2 2 0 1 1 4 0v.1a1.700 1.700 0 0 0 1 1.500 1.700 1.700 0 0 0 1.800-.3l.1-.1a2 '
                '2 0 1 1 2.800 2.800l-.1.1a1.700 1.700 0 0 0-.3 1.800V9a1.700 1.700 0 0 0 1.500 1H21a2 2 0 1 1 0 4h-.1a1.700 1.700 0 0 '
                '0-1.500 1z"/>',
    "timeline": '<path d="M4 6h9M8 12h10M6 18h7"/><path d="M3 3v18h18"/>',
    "pipeline": '<circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/>'
                '<path d="M7 12h3M14 12h3"/>',
    "scan": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5"/><path d="M14 3v5h5v3"/>'
            '<circle cx="16.500" cy="16.500" r="3"/><path d="M21 21l-2.300-2.300"/>',
    "zoomin": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.300-4.300M8 11h6M11 8v6"/>',
    "zoomout": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.300-4.300M8 11h6"/>',
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "send": '<path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/>',
    "compare": '<path d="M12 3v18M7 21h10M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/>'
               '<path d="M2 16l3-8 3 8a5 5 0 0 1-6 0zM16 16l3-8 3 8a5 5 0 0 1-6 0z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "map": '<path d="M3 3v18h18"/><circle cx="8" cy="15" r="1.500"/><circle cx="11" cy="9" r="1.500"/>'
           '<circle cx="15" cy="13" r="1.500"/><circle cx="18" cy="7" r="1.500"/>',
    "database": '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.700 3.600 3 8 3s8-1.300 8-3V6"/>'
                '<path d="M4 12v6c0 1.700 3.600 3 8 3s8-1.300 8-3v-6"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
}


def pixmap(name: str, color: str, size: int = 18) -> QPixmap:
    """Pictograma desenată la ``size`` pixeli, înmulțit cu mărimea interfeței."""
    size = px(size)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'
    )
    scale = 3  # desenat mai mare, pentru ecrane cu densitate ridicată
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pm.setDevicePixelRatio(scale)
    return pm


def icon(name: str, color: str, checked_color: str | None = None, size: int = 18) -> QIcon:
    result = QIcon()
    result.addPixmap(pixmap(name, color, size), QIcon.Mode.Normal, QIcon.State.Off)
    if checked_color:
        result.addPixmap(pixmap(name, checked_color, size), QIcon.Mode.Normal, QIcon.State.On)
    return result
