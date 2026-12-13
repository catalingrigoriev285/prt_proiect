"""Pagina „Comparare”: mai multe CV-uri alăturate, cu statistici și cu verdictul modelului local.

Calculele și întrebările pentru model sunt în ``compare.py``; aici doar se afișează. Fișierele sunt
analizate și modelul este întrebat pe un fir separat, ca fereastra să nu se blocheze.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .chat import MODEL, ChatError
from .compare import MAX_CVS, MIN_CVS, Candidate, Verdict, cell, compare, leaders, load, shown_metrics
from .readers import FILE_FILTER

COLUMNS = 3  # câte fișiere sau carduri de candidat încap pe un rând


def _label(text: str = "", name: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # textul vine din CV-uri și de la model
    if selectable:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def _card(title: str = "", badge: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    box = QVBoxLayout(card)
    box.setContentsMargins(20, 16, 20, 18)
    box.setSpacing(10)
    if title:
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_label(title.upper(), "CardTitle"))
        if badge:
            head.addWidget(_label(badge, "Badge"))
        head.addStretch(1)
        box.addLayout(head)
    return card, box


def _button(text: str, name: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear(item.layout())


# --------------------------------------------------------------------------- #
# Firul pe care se analizează fișierele și se întreabă modelul
# --------------------------------------------------------------------------- #
class CompareWorker(QThread):
    parsed = Signal(object, object)  # candidații și mesajele pentru fișierele care nu au putut fi citite
    step = Signal(str)  # ce face modelul acum
    done = Signal(object)  # verdictul
    failed = Signal(str)

    def __init__(self, paths: list[str], criteria: str, parent=None):
        super().__init__(parent)
        self.paths = list(paths)
        self.criteria = criteria
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._stopped = False

    def stop(self) -> None:
        """Apelată din firul interfeței, la închiderea ferestrei."""
        with self._lock:
            self._stopped = True
            if self._loop is not None and self._task is not None:
                self._loop.call_soon_threadsafe(self._task.cancel)
        self.wait(5000)

    def run(self) -> None:
        try:
            candidates, errors = load(self.paths, self.criteria)
            self.parsed.emit(candidates, errors)
            if len(candidates) < MIN_CVS:
                self.failed.emit(f"Pentru comparație este nevoie de cel puțin {MIN_CVS} CV-uri care pot fi citite.")
                return
            verdict = asyncio.run(self._compare(candidates))
        except asyncio.CancelledError:
            return  # oprit la închiderea ferestrei
        except ChatError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # orice altă eroare ajunge în pagină, nu închide aplicația
            self.failed.emit(f"Eroare neașteptată la comparare: {exc}")
        else:
            self.done.emit(verdict)

    async def _compare(self, candidates: list[Candidate]) -> Verdict:
        with self._lock:
            if self._stopped:
                raise asyncio.CancelledError
            self._loop, self._task = asyncio.get_running_loop(), asyncio.current_task()
        try:
            return await compare(candidates, self.criteria, on_step=self.step.emit)
        finally:
            with self._lock:
                self._loop = self._task = None


# --------------------------------------------------------------------------- #
# Pagina
# --------------------------------------------------------------------------- #
class ComparePage(QWidget):
    def __init__(self):
        super().__init__()
        self.theme = "light"
        self.paths: list[str] = []
        self.candidates: list[Candidate] = []
        self.errors: list[str] = []
        self.verdict: Verdict | None = None
        self.error = ""  # de ce nu există verdict
        self.progress = ""  # ce face modelul acum
        self.busy = False
        self.worker: CompareWorker | None = None
        self.progress_label: QLabel | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # -- fișierele și cerința ------------------------------------------- #
        top, box = _card()
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_label("CV-URI DE COMPARAT", "CardTitle"))
        self.count = _label("0", "Badge")
        head.addWidget(self.count)
        head.addStretch(1)
        self.clear_button = _button("Golește lista", "Secondary")
        self.clear_button.clicked.connect(self.clear)
        head.addWidget(self.clear_button)
        self.add_button = _button(" Adaugă CV-uri", "Secondary")
        self.add_button.clicked.connect(self.choose_files)
        head.addWidget(self.add_button)
        box.addLayout(head)
        self.files = QGridLayout()
        self.files.setSpacing(8)
        box.addLayout(self.files)
        self.files_hint = _label(
            f"Adaugă între {MIN_CVS} și {MAX_CVS} CV-uri (PDF, DOCX, HTML, TXT). Le poți trage și peste fereastră.",
            "Hint", wrap=True,
        )
        box.addWidget(self.files_hint)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.criteria = QLineEdit()
        self.criteria.setObjectName("ChatInput")
        self.criteria.setPlaceholderText("Post sau cerință (opțional), de exemplu: Programator Python cu Docker și SQL")
        self.criteria.returnPressed.connect(self.start)
        row.addWidget(self.criteria, 1)
        self.compare_button = _button(" Compară", "Primary")
        self.compare_button.clicked.connect(self.start)
        row.addWidget(self.compare_button)
        box.addLayout(row)
        layout.addWidget(top)

        # -- rezultatele ----------------------------------------------------- #
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        # La mărimi mari ale interfeței, tabelul cu 6 candidați poate fi mai lat decât fereastra.
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        body = QWidget()
        body.setObjectName("ScrollBody")
        self.cards = QVBoxLayout(body)
        self.cards.setContentsMargins(0, 0, 6, 0)
        self.cards.setSpacing(14)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll, 1)

        self._show_files()
        self._render()

    # -- stare ---------------------------------------------------------------- #
    def apply_theme(self, theme: str) -> None:
        self.theme = theme
        tokens = T.THEMES[theme]
        self.add_button.setIcon(T.icon("plus", tokens["text"], size=16))
        self.add_button.setIconSize(T.icon_size(16))
        self.compare_button.setIcon(T.icon("compare", "#FFFFFF", size=16))
        self.compare_button.setIconSize(T.icon_size(16))
        self._render()  # avatarele au dimensiuni fixe, care depind de mărimea interfeței

    def shutdown(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        for widget in (self.add_button, self.clear_button, self.criteria):
            widget.setEnabled(not busy)
        for i in range(self.files.count()):
            self.files.itemAt(i).widget().setEnabled(not busy)
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.compare_button.setEnabled(not self.busy and len(self.paths) >= MIN_CVS)
        self.clear_button.setVisible(bool(self.paths))

    # -- fișiere -------------------------------------------------------------- #
    def choose_files(self) -> None:
        start = str(Path(self.paths[-1]).parent) if self.paths else ""
        paths, _ = QFileDialog.getOpenFileNames(self, "Adaugă CV-uri", start, FILE_FILTER)
        self.add_files(paths)

    def add_files(self, paths: list[str]) -> None:
        """Adaugă fișiere în listă (fără repetări, cel mult ``MAX_CVS``)."""
        if self.busy:
            return
        added = False
        for path in paths:
            if path and path not in self.paths and len(self.paths) < MAX_CVS:
                self.paths.append(path)
                added = True
        if added:
            self._files_changed()

    def remove_file(self, path: str) -> None:
        if not self.busy and path in self.paths:
            self.paths.remove(path)
            self._files_changed()

    def clear(self) -> None:
        if not self.busy and self.paths:
            self.paths.clear()
            self._files_changed()

    def _files_changed(self) -> None:
        # Rezultatul vechi nu mai corespunde listei de fișiere.
        self.candidates, self.errors, self.verdict, self.error, self.progress = [], [], None, "", ""
        self._show_files()
        self._render()

    def _show_files(self) -> None:
        _clear(self.files)
        for i, path in enumerate(self.paths):
            button = _button(f"{Path(path).name}   ×", "Suggest")
            button.setToolTip(f"{path}\nClic pentru a scoate fișierul din listă")
            button.clicked.connect(lambda _checked=False, p=path: self.remove_file(p))
            self.files.addWidget(button, i // COLUMNS, i % COLUMNS)
        self.count.setText(str(len(self.paths)))
        if len(self.paths) >= MAX_CVS:
            self.files_hint.setText(f"Lista este plină: se pot compara cel mult {MAX_CVS} CV-uri odată.")
        else:
            self.files_hint.setText(
                f"Adaugă între {MIN_CVS} și {MAX_CVS} CV-uri (PDF, DOCX, HTML, TXT). Le poți trage și peste fereastră."
            )
        self.files_hint.setVisible(len(self.paths) < MIN_CVS or len(self.paths) >= MAX_CVS)
        self._update_buttons()

    # -- comparația ----------------------------------------------------------- #
    def start(self) -> None:
        if self.busy or len(self.paths) < MIN_CVS:
            return
        self.candidates, self.errors, self.verdict, self.error = [], [], None, ""
        self.progress = "Se analizează fișierele…"
        self._set_busy(True)
        self._render()
        self.worker = CompareWorker(self.paths, self.criteria.text().strip(), self)
        self.worker.parsed.connect(self._on_parsed)
        self.worker.step.connect(self._on_step)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_parsed(self, candidates: list[Candidate], errors: list[str]) -> None:
        # Statisticile apar imediat; verdictul modelului durează câteva secunde pentru fiecare CV.
        self.candidates, self.errors = candidates, errors
        self.progress = "Modelul pornește…"
        self._render()

    def _on_step(self, text: str) -> None:
        self.progress = text
        if self.progress_label is not None:
            self.progress_label.setText(text)

    def _on_done(self, verdict: Verdict) -> None:
        self.verdict, self.progress = verdict, ""
        self._set_busy(False)
        self._render()
        self.scroll.verticalScrollBar().setValue(0)

    def _on_failed(self, message: str) -> None:
        self.error, self.progress = message, ""
        self._set_busy(False)
        self._render()

    # -- afișare -------------------------------------------------------------- #
    def _render(self) -> None:
        _clear(self.cards)
        self.progress_label = None
        if self.candidates or self.busy or self.error:
            self.cards.addWidget(self._verdict_card())
        for message in self.errors:
            self.cards.addWidget(_label(f"Fișier ignorat – {message}", "ErrorText", wrap=True))
        if self.candidates:
            self.cards.addWidget(self._stats_card())
            self.cards.addLayout(self._candidate_cards())
        elif not (self.busy or self.error):
            hint = _label(
                "Alege CV-urile și apasă „Compară”. Statisticile sunt calculate din datele extrase cu expresii "
                f"regulate, iar modelul local ({MODEL}) analizează fiecare CV și recomandă un candidat. "
                "Dacă scrii postul sau cerința, CV-urile sunt judecate după ea.",
                "Hint", wrap=True,
            )
            self.cards.addWidget(hint)
        self.cards.addStretch(1)

    def _by_id(self) -> dict[str, Candidate]:
        return {c.id: c for c in self.candidates}

    def _verdict_card(self) -> QFrame:
        card, box = _card("Verdictul modelului", f"{MODEL} · local")
        if self.verdict:
            by_id = self._by_id()
            winner = by_id[self.verdict.winner]
            box.addWidget(_label("Candidatul recomandat", "Hint"))
            box.addWidget(_label(winner.name, "Winner", wrap=True, selectable=True))
            if self.verdict.summary:
                box.addWidget(_label(self.verdict.summary, wrap=True, selectable=True))
            line = QFrame()
            line.setObjectName("Sep")
            line.setFixedHeight(1)
            box.addWidget(line)
            for place, cid in enumerate(self.verdict.ranking, 1):
                c = by_id[cid]
                row = QHBoxLayout()
                row.setSpacing(10)
                row.addWidget(_label(str(place), "Place" if place == 1 else "Badge"))
                row.addWidget(_label(c.name, "EntryTitle"))
                row.addWidget(_label(c.file, "Hint"))
                row.addStretch(1)
                if c.score is not None:
                    row.addWidget(_label(f"nota {c.score}/10", "Best" if place == 1 else "Hint"))
                box.addLayout(row)
            box.addWidget(_label(
                "Recomandarea este opinia unui model de limbaj mic și poate greși. Clasamentul urmează nota dată "
                "de model fiecărui CV; la note egale decid cifrele din tabel. Verifică-le înainte de a decide.",
                "Hint", wrap=True,
            ))
        elif self.error:
            box.addWidget(_label(self.error, "ErrorText", wrap=True, selectable=True))
            if self.candidates:
                box.addWidget(_label("Statisticile de mai jos nu depind de model.", "Hint", wrap=True))
        else:
            self.progress_label = _label(self.progress, wrap=True)
            box.addWidget(self.progress_label)
            box.addWidget(_label("Modelul rulează pe acest calculator; durează câteva secunde pentru fiecare CV.", "Hint",
                                 wrap=True))
        return card

    def _stats_card(self) -> QFrame:
        card, box = _card("Statistici", "calculate din CV, fără model")
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 0)
        for column, c in enumerate(self.candidates, 1):
            grid.setColumnStretch(column, 1)
            head = QVBoxLayout()
            head.setSpacing(0)
            head.addWidget(_label(c.name, "EntryTitle", wrap=True))
            head.addWidget(_label(c.file, "Hint", wrap=True))
            grid.addLayout(head, 0, column, Qt.AlignmentFlag.AlignTop)
        best = leaders(self.candidates)
        row = 1
        for key, title, _direction in shown_metrics(self.candidates):
            line = QFrame()
            line.setObjectName("Sep")
            line.setFixedHeight(1)
            grid.addWidget(line, row, 0, 1, len(self.candidates) + 1)
            grid.addWidget(_label(title, "EntryOrg", wrap=True), row + 1, 0, Qt.AlignmentFlag.AlignTop)
            for column, c in enumerate(self.candidates, 1):
                value = _label(cell(c, key), "Best" if c.id in best[key] else "", wrap=True, selectable=True)
                grid.addWidget(value, row + 1, column, Qt.AlignmentFlag.AlignTop)
            row += 2
        box.addLayout(grid)
        box.addWidget(_label("Valoarea cea mai bună de pe un rând este evidențiată; la egalitate nu este evidențiat nimeni.",
                             "Hint", wrap=True))
        return card

    def _candidate_cards(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(14)
        by_id = self._by_id()
        order = [by_id[cid] for cid in self.verdict.ranking] if self.verdict else self.candidates
        columns = 2 if len(order) in (2, 4) else COLUMNS  # 4 candidați: două rânduri egale
        for i, c in enumerate(order):
            grid.addWidget(self._candidate_card(c, i + 1 if self.verdict else 0), i // columns, i % columns)
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        return grid

    def _candidate_card(self, c: Candidate, place: int) -> QFrame:
        card, box = _card()
        card.setProperty("winner", "true" if place == 1 else "false")
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self._avatar(c), 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        if place:
            names.addWidget(_label(f"Locul {place}", "Place" if place == 1 else "Badge"), 0, Qt.AlignmentFlag.AlignLeft)
        names.addWidget(_label(c.name, "EntryTitle", wrap=True, selectable=True))
        if c.role:
            names.addWidget(_label(c.role, "EntryOrg", wrap=True))
        names.addWidget(_label(c.file, "Hint", wrap=True))
        top.addLayout(names, 1)
        box.addLayout(top)
        if not self.verdict:
            return card
        if c.score is not None:
            box.addWidget(_label(f"Nota modelului: {c.score}/10", "Best" if place == 1 else "Hint"))
        for title, points, sign in (
            ("PUNCTE FORTE", self.verdict.strengths.get(c.id, []), "+"),
            ("PUNCTE SLABE", self.verdict.weaknesses.get(c.id, []), "–"),
        ):
            if points:
                box.addWidget(_label(title, "CardTitle"))
                for point in points:
                    box.addWidget(_label(f"{sign}  {point}", wrap=True, selectable=True))
        box.addStretch(1)
        return card

    def _avatar(self, c: Candidate) -> QLabel:
        from .gui import round_photo  # importat aici: gui.py importă la rândul lui această pagină

        size = T.px(44)
        photo = round_photo(c.result.photo, size) if c.result.photo else None
        if photo:
            avatar = QLabel()
            avatar.setPixmap(photo)
        else:
            initials = "".join(part[0] for part in c.name.replace("-", " ").split()[:2]).upper() or "?"
            avatar = _label(initials, "SmallAvatar")
        avatar.setFixedSize(size, size)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return avatar
