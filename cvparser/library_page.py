"""Pagina „CV-uri salvate”: lista CV-urilor din baza de date (Postgres + pgvector).

Fiecare CV deschis în aplicație este salvat aici automat, cu vectorii pentru căutarea semantică
(vezi ``store.py``). Lucrul cu baza de date și cu modelul se face într-un fir separat, pe rând:
întâi salvările cerute, apoi citirea listei.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import store as S
from . import theme as T
from .chat import ChatError
from .extractor import Result

EMPTY = "Niciun CV salvat încă. Deschideți un CV și va apărea aici."
HINT = "Fiecare CV deschis este salvat automat. Dublu clic pe un rând deschide CV-ul."


def first_line(message: str) -> str:
    return message.strip().splitlines()[0] if message.strip() else ""


class LibraryWorker(QThread):
    """Salvează un CV (dacă primește unul), apoi citește lista din baza de date."""

    done = Signal(object, str, str, str)  # lista (sau None), sursa CV-ului salvat, ce s-a întâmplat cu el, eroarea

    def __init__(self, result: Result | None = None, parent=None):
        super().__init__(parent)
        self.result = result

    def run(self) -> None:
        source = self.result.source if self.result else ""
        note = ""
        try:
            if self.result is not None:
                try:
                    count = S.save_result(self.result)
                    note = "deja în baza de date" if count is None else "salvat în baza de date"
                except ChatError as exc:  # modelul lipsește sau Ollama este oprit: lista se poate citi oricum
                    note = f"nesalvat în baza de date: {first_line(str(exc))}"
            self.done.emit(S.list_cvs(), source, note, "")
        except S.StoreError as exc:
            self.done.emit(None, source, "nesalvat: baza de date este oprită" if self.result else "", str(exc))
        except Exception as exc:  # orice altă eroare ajunge pe pagină, nu închide aplicația
            self.done.emit(None, source, "nesalvat în baza de date" if self.result else "", f"Eroare la baza de date: {exc}")


class LibraryPage(QWidget):
    open_requested = Signal(str)  # calea CV-ului pe care s-a făcut dublu clic
    saved = Signal(str, str)  # sursa CV-ului și ce s-a întâmplat la salvare

    COLUMNS = ("Nume", "Fișier", "E-mail", "Locuri de muncă", "Competențe", "Salvat la")

    def __init__(self):
        super().__init__()
        self.rows: list[S.StoredCV] = []
        self.worker: LibraryWorker | None = None
        self.pending: list[Result | None] = []  # None = doar citește lista

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame()
        card.setObjectName("Card")
        box = QVBoxLayout(card)
        box.setContentsMargins(20, 16, 20, 18)
        box.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("CV-URI SALVATE")
        title.setObjectName("CardTitle")
        header.addWidget(title)
        self.count = QLabel("0")
        self.count.setObjectName("Badge")
        header.addWidget(self.count)
        header.addStretch(1)
        self.refresh_button = QPushButton("Reîncarcă lista")
        self.refresh_button.setObjectName("Secondary")
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button)
        box.addLayout(header)

        self.message = QLabel(HINT)
        self.message.setObjectName("Hint")
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.message)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([c.upper() for c in self.COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        head = self.table.horizontalHeader()
        head.setHighlightSections(False)
        head.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column in range(len(self.COLUMNS)):
            mode = QHeaderView.ResizeMode.Stretch if column == 1 else QHeaderView.ResizeMode.ResizeToContents
            head.setSectionResizeMode(column, mode)  # numele fișierului primește spațiul rămas
        self.table.cellDoubleClicked.connect(self._open)
        box.addWidget(self.table, 1)
        outer.addWidget(card)

    # -- cereri --------------------------------------------------------------- #
    def save(self, result: Result) -> None:
        """Salvează în fundal CV-ul tocmai deschis, apoi reîncarcă lista."""
        self.pending.append(result)
        self._next()

    def refresh(self) -> None:
        if None not in self.pending:
            self.pending.append(None)
        self._next()

    def shutdown(self) -> None:
        self.pending.clear()
        if self.worker and self.worker.isRunning():
            self.worker.wait(15000)

    def _next(self) -> None:
        if not self.pending or (self.worker and self.worker.isRunning()):
            return
        self.refresh_button.setEnabled(False)
        self.worker = LibraryWorker(self.pending.pop(0), self)
        self.worker.done.connect(self._done)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _finished(self) -> None:
        self.refresh_button.setEnabled(True)
        self._next()

    def _done(self, rows, source: str, note: str, error: str) -> None:
        if note:
            self.saved.emit(source, note)
        if rows is not None:
            self.rows = rows
            self._fill()
        self._set_message(error or (EMPTY if not self.rows else HINT), bool(error))

    # -- afișare -------------------------------------------------------------- #
    def _set_message(self, text: str, error: bool = False) -> None:
        self.message.setObjectName("ErrorText" if error else "Hint")
        self.message.setText(text)
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)

    def _fill(self) -> None:
        self.count.setText(str(len(self.rows)))
        self.table.setRowCount(len(self.rows))
        for row, cv in enumerate(self.rows):
            path = Path(cv.source)
            values = (
                cv.name or "(fără nume)",
                path.name,
                cv.email or "–",
                str(cv.jobs),
                str(cv.skills),
                cv.indexed_at.astimezone().strftime("%d.%m.%Y %H:%M"),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (3, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setToolTip(cv.source)
                self.table.setItem(row, column, item)

    def _open(self, row: int, _column: int) -> None:
        source = self.rows[row].source
        if Path(source).is_file():
            self.open_requested.emit(source)
        else:
            self._set_message(f"Fișierul nu mai există pe disc: {source}", error=True)

    def apply_theme(self, theme: str) -> None:
        self.refresh_button.setIcon(T.icon("database", T.THEMES[theme]["text"], size=16))
        self.refresh_button.setIconSize(T.icon_size(16))
