"""Pagina „Chat” din interfața grafică: întrebări despre CV-ul deschis.

Conversația propriu-zisă (modelul Ollama și serverul MCP) este în ``chat.py`` și
rulează pe un fir separat, cu propria buclă asyncio, ca fereastra să nu se blocheze.
"""

from __future__ import annotations

import asyncio
import threading

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .chat import DB_SUGGESTIONS, MODEL, SUGGESTIONS, ChatError, ChatSession
from .settings_page import Segmented


# --------------------------------------------------------------------------- #
# Firul pe care rulează conversația
# --------------------------------------------------------------------------- #
class ChatWorker(QThread):
    """Ține deschise serverul MCP și sesiunea de chat; primește comenzi din firul interfeței.

    Fiecare semnal poartă numărul conversației (``gen``), ca răspunsurile sosite
    după ce utilizatorul a schimbat CV-ul să poată fi ignorate.
    """

    token = Signal(int, str)  # o bucată din răspuns
    tool_used = Signal(int, str)  # modelul a apelat o unealtă MCP
    answered = Signal(int)
    failed = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._pending: list[tuple] = []  # comenzi primite înainte ca bucla asyncio să pornească
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue | None = None
        self._task: asyncio.Task | None = None
        self._gen = 0

    # -- apelate din firul interfeței ----------------------------------------- #
    def submit(self, *job) -> None:
        with self._lock:
            self._gen = job[1]
            if self._loop is None:
                self._pending.append(job)
            else:
                self._loop.call_soon_threadsafe(self._queue.put_nowait, job)

    def stop(self) -> None:
        with self._lock:
            if self._loop is not None and self._task is not None:
                self._loop.call_soon_threadsafe(self._task.cancel)
        self.wait(5000)

    # -- firul propriu -------------------------------------------------------- #
    def run(self) -> None:
        try:
            asyncio.run(self._main())
        except asyncio.CancelledError:
            pass  # oprit la închiderea ferestrei
        except ChatError as exc:
            self.failed.emit(self._gen, str(exc))
        except Exception as exc:  # orice altă eroare ajunge în pagină, nu închide aplicația
            self.failed.emit(self._gen, f"Eroare neașteptată în chat: {exc}")

    async def _main(self) -> None:
        queue: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._queue = queue
            self._task = asyncio.current_task()
            self._loop = asyncio.get_running_loop()
            for job in self._pending:
                queue.put_nowait(job)
            self._pending.clear()
        try:
            async with ChatSession() as session:
                while True:
                    kind, gen, *args = await queue.get()
                    try:
                        if kind == "load":
                            await session.load_cv(args[0])
                        elif kind == "reset":  # conversație nouă în domeniul dat; lista din baza de date este recitită
                            await session.set_scope(args[0])
                        elif kind == "ask":
                            if session.scope != args[1]:
                                await session.set_scope(args[1])
                            await session.ask(
                                args[0],
                                on_token=lambda text, g=gen: self.token.emit(g, text),
                                on_tool=lambda text, g=gen: self.tool_used.emit(g, text),
                            )
                            self.answered.emit(gen)
                    except ChatError as exc:
                        self.failed.emit(gen, str(exc))
        finally:
            with self._lock:
                self._loop = None


# --------------------------------------------------------------------------- #
# Un mesaj din conversație
# --------------------------------------------------------------------------- #
class Bubble(QFrame):
    def __init__(self, role: str, text: str = ""):
        super().__init__()
        self.setObjectName("Bubble")
        self.setProperty("role", role)
        self.role = role
        self.raw = text
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(6)
        self.tools = QLabel()
        self.tools.setObjectName("ToolNote")
        self.tools.setWordWrap(True)
        self.tools.hide()
        box.addWidget(self.tools)
        self.body = QLabel()
        self.body.setObjectName("BubbleText")
        self.body.setProperty("role", role)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # Răspunsul modelului folosește des liste și text îngroșat în Markdown.
        self.body.setTextFormat(Qt.TextFormat.MarkdownText if role == "assistant" else Qt.TextFormat.PlainText)
        self.body.setWordWrap(role != "user" or len(text) > 60)
        box.addWidget(self.body)
        self._tool_names: list[str] = []
        self.body.setText(text or "…")

    def append(self, text: str) -> None:
        self.raw += text
        self.body.setText(self.raw)

    def set_text(self, text: str) -> None:
        self.raw = text
        self.body.setText(text)

    def add_tool(self, name: str) -> None:
        self._tool_names.append(name)
        self.tools.setText("Unelte MCP: " + "  ·  ".join(self._tool_names))
        self.tools.show()


# --------------------------------------------------------------------------- #
# Pagina
# --------------------------------------------------------------------------- #
class ChatPage(QWidget):
    def __init__(self):
        super().__init__()
        self.worker: ChatWorker | None = None
        self.path = ""
        self.scope = "database"  # până la deschiderea unui CV se poate discuta doar despre cele salvate
        self.gen = 0  # numărul conversației curente
        self.busy = False
        self.answer: Bubble | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.scope_switch = Segmented([("cv", "Acest CV"), ("database", "Toate CV-urile")])
        self.scope_switch.chosen.connect(self.set_scope)
        self.scope_switch.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        top.addWidget(self.scope_switch)
        self.info = QLabel()
        self.info.setObjectName("Hint")
        top.addWidget(self.info, 1)
        self.new_button = QPushButton(" Conversație nouă")
        self.new_button.setObjectName("Secondary")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.clicked.connect(self.new_conversation)
        top.addWidget(self.new_button)
        layout.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ScrollBody")
        self.messages = QVBoxLayout(body)
        self.messages.setContentsMargins(0, 0, 8, 0)
        self.messages.setSpacing(10)
        self.messages.addStretch(1)
        self.scroll.setWidget(body)
        # La fiecare rând nou, lista coboară la ultimul mesaj.
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _min, maximum: bar.setValue(maximum))
        layout.addWidget(self.scroll, 1)

        self.suggestions = QWidget()
        self.suggestion_row = QHBoxLayout(self.suggestions)
        self.suggestion_row.setContentsMargins(0, 0, 0, 0)
        self.suggestion_row.setSpacing(8)
        layout.addWidget(self.suggestions)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.returnPressed.connect(self.send)
        bottom.addWidget(self.input, 1)
        self.send_button = QPushButton(" Trimite")
        self.send_button.setObjectName("Primary")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.clicked.connect(lambda: self.send())
        bottom.addWidget(self.send_button)
        layout.addLayout(bottom)
        self._show_scope()

    # -- stare ---------------------------------------------------------------- #
    def apply_theme(self, theme: str) -> None:
        tokens = T.THEMES[theme]
        self.send_button.setIcon(T.icon("send", "#FFFFFF", size=16))
        self.send_button.setIconSize(T.icon_size(16))
        self.new_button.setIcon(T.icon("chat", tokens["text"], size=16))
        self.new_button.setIconSize(T.icon_size(16))

    def set_cv(self, path: str) -> None:
        """Un CV nou a fost deschis: conversația despre CV începe de la zero.

        O conversație începută despre toate CV-urile salvate nu este întreruptă.
        """
        self.path = path
        if self.scope == "database" and self.messages.count() > 1:
            self._show_scope()  # „Acest CV” devine disponibil
            if self.worker and self.worker.isRunning():
                self.worker.submit("load", self.gen, path)
            return
        self.scope = "cv"
        self._show_scope()
        self._clear()
        if self.worker and self.worker.isRunning():
            self.worker.submit("load", self.gen, path)

    def set_scope(self, scope: str) -> None:
        """Alege despre ce se discută: CV-ul deschis sau toate CV-urile din baza de date."""
        if scope == self.scope or (scope == "cv" and not self.path):
            self._show_scope()
            return
        self.scope = scope
        self._show_scope()
        self.new_conversation()

    def _show_scope(self) -> None:
        in_db = self.scope == "database"
        self.scope_switch.select(self.scope)
        cv_button = self.scope_switch.buttons["cv"]
        cv_button.setEnabled(bool(self.path))
        cv_button.setToolTip("" if self.path else "Deschide mai întâi un CV")
        source = "caută în CV-urile salvate (pgvector)" if in_db else "răspunde din CV-ul deschis"
        self.info.setText(f"{MODEL} (Ollama)  ·  {source}")
        self.info.setToolTip("Model local; citește datele prin uneltele serverului MCP")
        self.input.setPlaceholderText(
            "Caută sau compară CV-urile salvate…" if in_db else "Întreabă ceva despre acest CV…"
        )
        while self.suggestion_row.count():
            item = self.suggestion_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text in DB_SUGGESTIONS if in_db else SUGGESTIONS:
            button = QPushButton(text)
            button.setObjectName("Suggest")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, t=text: self.send(t))
            self.suggestion_row.addWidget(button)
        self.suggestion_row.addStretch(1)

    def new_conversation(self) -> None:
        self._clear()
        if self.worker and self.worker.isRunning():
            self.worker.submit("reset", self.gen, self.scope)

    def focus_input(self) -> None:
        QTimer.singleShot(0, self.input.setFocus)

    def shutdown(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()

    def _clear(self) -> None:
        self.gen += 1  # răspunsurile conversației vechi sunt ignorate de acum
        self.answer = None
        while self.messages.count() > 1:
            item = self.messages.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.suggestions.show()
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.input.setEnabled(not busy)
        self.send_button.setEnabled(not busy)
        self.suggestions.setEnabled(not busy)
        if not busy and self.isVisible():
            self.input.setFocus()

    # -- mesaje --------------------------------------------------------------- #
    def send(self, text: str | None = None) -> None:
        question = (text if isinstance(text, str) else self.input.text()).strip()
        if not question or self.busy or (self.scope == "cv" and not self.path):
            return
        self.input.clear()
        self.suggestions.hide()
        self._add(Bubble("user", question))
        self.answer = Bubble("assistant")
        self._add(self.answer)
        self._set_busy(True)
        if not (self.worker and self.worker.isRunning()):
            # Pornit abia la prima întrebare; dacă a căzut (Ollama oprit), este repornit.
            self.worker = ChatWorker(self)
            self.worker.token.connect(self._on_token)
            self.worker.tool_used.connect(self._on_tool)
            self.worker.answered.connect(self._on_answered)
            self.worker.failed.connect(self._on_failed)
            if self.path:
                self.worker.submit("load", self.gen, self.path)
            self.worker.submit("ask", self.gen, question, self.scope)
            self.worker.start()
        else:
            self.worker.submit("ask", self.gen, question, self.scope)

    def _add(self, bubble: Bubble) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if bubble.role == "user":
            row.addStretch(1)
            if bubble.body.wordWrap():
                row.addWidget(bubble, 3)
            else:
                bubble.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
                row.addWidget(bubble)
        else:
            row.addWidget(bubble, 5)
            row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        self.messages.insertWidget(self.messages.count() - 1, holder)

    def _on_token(self, gen: int, text: str) -> None:
        if gen == self.gen and self.answer:
            self.answer.append(text)

    def _on_tool(self, gen: int, name: str) -> None:
        if gen == self.gen and self.answer:
            self.answer.add_tool(name)

    def _on_answered(self, gen: int) -> None:
        if gen != self.gen:
            return
        if self.answer and not self.answer.raw.strip():
            self.answer.set_text("Modelul nu a dat niciun răspuns. Încearcă să reformulezi întrebarea.")
        self._set_busy(False)

    def _on_failed(self, gen: int, message: str) -> None:
        if gen != self.gen:
            return
        if self.answer is None:
            self.answer = Bubble("assistant")
            self._add(self.answer)
        self.answer.setProperty("role", "error")
        self.answer.style().unpolish(self.answer)
        self.answer.style().polish(self.answer)
        self.answer.body.setTextFormat(Qt.TextFormat.PlainText)
        self.answer.set_text(message)
        self._set_busy(False)
