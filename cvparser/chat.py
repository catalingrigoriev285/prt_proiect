"""Chat despre CV-ul deschis, cu un model local Ollama care folosește uneltele serverului MCP.

``ChatSession`` este un client MCP: pornește ``cvparser.mcp_server`` ca subproces,
îi cere lista de unelte și o dă modelului. Când modelul cere o unealtă, apelul este
executat prin MCP, iar rezultatul se întoarce la model, până când acesta răspunde.

Modulul nu depinde de Qt; este folosit de interfața grafică și de ``main.py --chat``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

MODEL = os.environ.get("CVPARSER_OLLAMA_MODEL", "qwen3:1.7b")
MAX_ROUNDS = 5  # câte runde de apeluri de unelte are voie modelul pentru o întrebare
OPTIONS = {"temperature": 0.2, "num_ctx": 8192}
HIDDEN_TOOLS = {"load_cv"}  # CV-ul este încărcat de aplicație, nu de model

# Instrucțiunile sunt în engleză: modelele mici le urmează mai bine așa.
SYSTEM = """You answer questions about one person's CV (resume).

You only have the overview below. Get the actual CV content with the tools:
- get_cv_section(section): section is one of contact, summary, experience (jobs, employers),
  education, languages (spoken languages only), skills (programming languages, technologies),
  certifications.
- search_cv_text(query): finds one specific word anywhere in the CV (a technology, a company, a city).
  Use it for questions like "does he know X?" or "has he worked with X?": search_cv_text("X").
- get_cv_timeline(): total years of work experience, how long each job lasted, career gaps,
  overlapping jobs. Use it for "how many years of experience?" or "how long did he work at X?".
- get_cv_text(): the full CV text.

Rules:
- Always call a tool before answering. Never answer from memory and never invent facts.
- Use only what the tool results say. If they do not contain the answer, say the CV does not mention it.
- Answer briefly.
- Answer in the language of the question: a question in Romanian gets an answer in Romanian.

Overview:
{summary}"""

REMINDER = '\n\n(Now answer the question "{question}" in the language it is written in, using only the data above.)'

# Dacă modelul nu cere singur o unealtă, alege una dintr-o listă fixă (răspuns JSON impus de schemă).
ROUTE_PROMPT = """Pick the tool needed to answer the user's last question about the CV.
- get_cv_section: the question is about contact data (name, e-mail, phone, address), the summary,
  work experience (jobs, employers), education, spoken languages, skills (programming languages,
  technologies) or certifications. Set "section".
- search_cv_text: the question asks whether one specific thing is mentioned (a technology, a company,
  a licence). Set "query" to that single word, in the language of the CV.
- get_cv_timeline: the question is about durations: total years of experience, how long a job
  lasted, gaps in the career, overlapping jobs.
- get_cv_text: the question needs the whole CV.
- none: only for greetings or thanks. Every question about the person needs a tool."""
ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "enum": ["get_cv_section", "search_cv_text", "get_cv_timeline", "get_cv_text", "none"]},
        "section": {
            "type": "string",
            "enum": ["contact", "summary", "experience", "education", "languages", "skills", "certifications"],
        },
        "query": {"type": "string"},
    },
    "required": ["tool", "section", "query"],
}

SUGGESTIONS = (
    "Ce experiență profesională are?",
    "Ce studii are?",
    "Ce limbi străine vorbește?",
    "Ce competențe tehnice are?",
)


class ChatError(Exception):
    """Eroare cu un mesaj pe care utilizatorul îl poate citi."""


def tool_label(name: str, arguments: dict[str, Any]) -> str:
    """Apelul de unealtă scris pe scurt, pentru afișare: ``get_cv_section(experience)``."""
    return f"{name}({', '.join(str(v) for v in arguments.values())})"


def _tool_text(result: Any) -> str:
    parts = [getattr(block, "text", "") for block in result.content]
    return "\n".join(p for p in parts if p) or "(fără rezultat)"


class ChatSession:
    """O conversație despre un CV. Se folosește cu ``async with``, în aceeași sarcină asyncio."""

    def __init__(self, model: str = MODEL, llm: Any = None, mcp_client: Any = None):
        self.model = model
        self._llm = llm  # clientul Ollama; în teste este înlocuit cu unul fals
        self._mcp = mcp_client  # clientul MCP; în teste poate fi legat direct de server
        self._owns_mcp = mcp_client is None
        self.tools: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []
        self.summary = ""

    # -- pornire / oprire ----------------------------------------------------- #
    async def __aenter__(self) -> "ChatSession":
        try:
            from mcp import Client, StdioServerParameters

            if self._llm is None:
                import ollama

                self._llm = ollama.AsyncClient()
        except ImportError as exc:
            raise ChatError(
                f"Lipsește biblioteca „{exc.name}”. Rulați: pip install -r requirements.txt"
            ) from exc
        if self._mcp is None:
            root = str(Path(__file__).resolve().parent.parent)
            self._mcp = Client(
                StdioServerParameters(command=sys.executable, args=["-m", "cvparser.mcp_server"], cwd=root)
            )
        if self._owns_mcp:
            try:
                await self._mcp.__aenter__()
            except Exception as exc:
                raise ChatError(f"Serverul MCP nu a putut fi pornit: {exc}") from exc
        listed = await self._mcp.list_tools()
        self.tools = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema},
            }
            for t in listed.tools
            if t.name not in HIDDEN_TOOLS
        ]
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._owns_mcp and self._mcp is not None:
            try:
                await self._mcp.__aexit__(*exc_info)
            except BaseExceptionGroup as group:
                # Clientul MCP împachetează într-un grup eroarea care a trecut prin el; se ridică eroarea inițială.
                if exc_info[1] is not None and group.subgroup(lambda e: e is exc_info[1]):
                    raise exc_info[1] from None
                raise

    # -- CV-ul curent --------------------------------------------------------- #
    async def load_cv(self, path: str) -> str:
        """Încarcă CV-ul în serverul MCP și începe o conversație nouă."""
        result = await self._mcp.call_tool("load_cv", {"path": str(path)})
        text = _tool_text(result)
        if result.is_error or text.startswith("Error"):
            raise ChatError(text.removeprefix("Error: "))
        overview = await self._mcp.call_tool("get_cv_overview", {})
        self.summary = _tool_text(overview)
        self.reset()
        return text

    def reset(self) -> None:
        self.messages = [{"role": "system", "content": SYSTEM.format(summary=self.summary)}]

    # -- întrebare -> răspuns -------------------------------------------------- #
    async def ask(
        self,
        question: str,
        on_token: Callable[[str], None] | None = None,
        on_tool: Callable[[str], None] | None = None,
    ) -> str:
        """Trimite întrebarea modelului și întoarce răspunsul. ``on_token`` primește textul pe măsură ce sosește."""
        if not self.summary:
            raise ChatError("Niciun CV încărcat.")
        mark = len(self.messages)
        self.messages.append({"role": "user", "content": question})
        try:
            for round_no in range(MAX_ROUNDS):
                first, last = round_no == 0, round_no == MAX_ROUNDS - 1
                # Prima rundă nu este afișată pe loc: dacă modelul nu cere nicio unealtă, textul ei este înlocuit.
                # În ultima rundă modelul nu mai primește unelte, deci trebuie să răspundă.
                content, calls = await self._complete(None if last else self.tools, None if first else on_token)
                if first and not calls:
                    calls = await self._route()
                    if calls:
                        content = ""
                    elif on_token and content:
                        on_token(content)
                if not calls:
                    self.messages.append({"role": "assistant", "content": content})
                    return content
                self.messages.append({"role": "assistant", "content": content, "tool_calls": calls})
                for call in calls:
                    name, arguments = call["function"]["name"], call["function"]["arguments"]
                    if on_tool:
                        on_tool(tool_label(name, arguments))
                    self.messages.append({"role": "tool", "tool_name": name, "content": await self._call(name, arguments)})
                # Întrebarea este repetată lângă rezultate; altfel modelul mic răspunde uneori în engleză.
                self.messages[-1]["content"] += REMINDER.format(question=question)
        except BaseException:
            del self.messages[mark:]  # o întrebare eșuată nu rămâne în istoric
            raise
        return ""

    async def _complete(self, tools, on_token) -> tuple[str, list[dict[str, Any]]]:
        content, calls = "", []
        try:
            stream = await self._llm.chat(
                model=self.model, messages=self.messages, tools=tools, stream=True, think=False, options=OPTIONS
            )
            async for chunk in stream:
                message = chunk.message
                if message.content:
                    content += message.content
                    if on_token:
                        on_token(message.content)
                for call in message.tool_calls or ():
                    calls.append(
                        {"function": {"name": call.function.name, "arguments": dict(call.function.arguments or {})}}
                    )
        except Exception as exc:
            raise _friendly(exc, self.model) from exc
        return content.strip(), calls

    async def _route(self) -> list[dict[str, Any]]:
        """Alege unealta pentru ultima întrebare atunci când modelul nu a cerut niciuna."""
        history = [m for m in self.messages[1:] if m["role"] == "user" or (m["role"] == "assistant" and m["content"])]
        try:
            response = await self._llm.chat(
                model=self.model,
                messages=[{"role": "system", "content": ROUTE_PROMPT}, *history[-5:]],
                format=ROUTE_SCHEMA,
                think=False,
                options={**OPTIONS, "temperature": 0},
            )
            choice = json.loads(response.message.content or "{}")
        except ValueError:
            return []
        except Exception as exc:
            raise _friendly(exc, self.model) from exc
        tool = choice.get("tool")
        if tool == "get_cv_section" and choice.get("section"):
            arguments = {"section": choice["section"]}
        elif tool == "search_cv_text" and str(choice.get("query", "")).strip():
            arguments = {"query": str(choice["query"]).strip()}
        elif tool in ("get_cv_text", "get_cv_timeline"):
            arguments = {}
        else:
            return []
        return [{"function": {"name": tool, "arguments": arguments}}]

    async def _call(self, name: str, arguments: dict[str, Any]) -> str:
        if name in HIDDEN_TOOLS or name not in {t["function"]["name"] for t in self.tools}:
            return f"Error: there is no tool named '{name}'."
        try:
            return _tool_text(await self._mcp.call_tool(name, arguments))
        except Exception as exc:  # argumente greșite etc.: modelul vede eroarea și poate încerca din nou
            return f"Error calling {name}: {exc}"


def _friendly(exc: Exception, model: str) -> Exception:
    """Transformă erorile Ollama în mesaje pe care utilizatorul le poate rezolva."""
    if isinstance(exc, ChatError):
        return exc
    status = getattr(exc, "status_code", None)
    if status == 404:
        return ChatError(f"Modelul „{model}” nu este instalat în Ollama. Rulați: ollama pull {model}")
    if isinstance(exc, (ConnectionError, OSError)) or "connect" in type(exc).__name__.lower():
        return ChatError("Nu mă pot conecta la Ollama. Porniți aplicația Ollama (sau rulați: ollama serve).")
    if status is not None:
        return ChatError(f"Ollama a răspuns cu o eroare: {getattr(exc, 'error', exc)}")
    return ChatError(f"Eroare la generarea răspunsului: {exc}")


# --------------------------------------------------------------------------- #
# Chat în terminal
# --------------------------------------------------------------------------- #
async def run_cli(path: str) -> int:
    try:
        async with ChatSession() as session:
            await session.load_cv(path)
            print(f"Chat despre {Path(path).name} (model: {session.model}). Linie goală sau Ctrl+D pentru ieșire.\n")
            while True:
                try:
                    question = input("Tu: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                if not question:
                    break
                print("CV: ", end="", flush=True)
                try:
                    await session.ask(
                        question,
                        on_token=lambda t: print(t, end="", flush=True),
                        on_tool=lambda t: print(f"[{t}] ", end="", flush=True),
                    )
                except ChatError as exc:
                    print(f"\nEroare: {exc}")
                print("\n")
    except ChatError as exc:
        print(f"Eroare: {exc}", file=sys.stderr)
        return 1
    return 0
