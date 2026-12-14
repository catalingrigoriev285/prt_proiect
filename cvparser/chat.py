"""Chat despre CV-ul deschis sau despre toate CV-urile salvate, cu un model local Ollama și uneltele serverului MCP.

``ChatSession`` este un client MCP: pornește ``cvparser.mcp_server`` ca subproces,
îi cere lista de unelte și o dă modelului. Când modelul cere o unealtă, apelul este
executat prin MCP, iar rezultatul se întoarce la model, până când acesta răspunde.

Conversația are un domeniu (``scope``): „cv” pentru CV-ul deschis sau „database” pentru baza de
date cu CV-urile salvate. Fiecare domeniu are instrucțiunile și uneltele lui, ca modelul mic să
aibă puține variante din care să aleagă. În domeniul „database” modelul caută mai întâi în baza
de date (căutare semantică, pgvector) și răspunde din ce a găsit.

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
SCOPES = ("cv", "database")
# Uneltele care citesc din baza de date; celelalte citesc din CV-ul deschis.
DB_TOOLS = {"search_saved_cvs", "list_saved_cvs", "get_saved_cv", "compare_saved_cvs"}
# Lista CV-urilor salvate ajunge la model în instrucțiuni. Ca unealtă îl încurcă: fiind fără argumente,
# modelul mic o alege în locul căutării și răspunde doar din nume și funcții.
HIDDEN_TOOLS |= {"list_saved_cvs"}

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

DB_SYSTEM = """You answer questions about a database of saved CVs (resumes) of several people.

You only have the complete list of people below. Get the content of their CVs with the tools:
- search_saved_cvs(query): semantic search over all saved CVs. Use it to find people by skills,
  technologies, job, experience or education: "who knows Python?" -> search_saved_cvs("Python").
- compare_saved_cvs(names, criteria): compares 2 to 6 people. names: their names separated by commas.
  criteria: the job or requirement to judge them for (may be empty). When the user names no people,
  leave names empty and set criteria: the best matching people are compared.
- get_saved_cv(name): everything extracted from one person's CV. Use it for a question about one named person.

Rules:
- Always call a tool before answering, except when the question is only who is saved or how many CVs
  there are: answer that from the list below. Never answer from memory and never invent people or facts.
- Use only what the tool results say. Name the people you talk about.
- search_saved_cvs returns only the people who match. If it says nobody clearly matches, say that.
- Numbers (years of experience, counts) come from the tool results: copy them, do not compute them.
- Answer briefly.
- Answer in the language of the question: a question in Romanian gets an answer in Romanian.

Saved CVs:
{summary}"""

DB_ROUTE_PROMPT = """Pick the tool needed to answer the user's last question about the database of saved CVs.
- search_saved_cvs: the question asks to find people by skills, technologies, job, experience or
  education ("who knows X?", "find a Y"). Set "query" to the topic, a short phrase.
- compare_saved_cvs: the question asks to compare people or to choose the best one. Set "names" to the
  people named in the question, separated by commas (empty when none are named). Set "criteria" to the
  job or requirement they are judged for (empty when there is none).
- get_saved_cv: the question is about one named person. Set "names" to that person's name.
- none: only for greetings, thanks, or when the question is only who is saved or how many CVs there are.
  Every other question about people needs a tool."""
DB_ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {
            "type": "string",
            "enum": ["search_saved_cvs", "compare_saved_cvs", "get_saved_cv", "none"],
        },
        "query": {"type": "string"},
        "names": {"type": "string"},
        "criteria": {"type": "string"},
    },
    "required": ["tool", "query", "names", "criteria"],
}

DB_SUGGESTIONS = (
    "Cine are experiență cu Python?",
    "Compară cei mai buni candidați pentru un post de analist de date.",
    "Câte CV-uri sunt salvate?",
)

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
        self.scope = "cv"
        self._all_tools: list[dict[str, Any]] = []
        self.tools: list[dict[str, Any]] = []  # uneltele domeniului curent
        self.messages: list[dict[str, Any]] = []
        self.summary = ""  # privirea de ansamblu a domeniului curent
        self._cv_summary = ""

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
                # Clientul MCP dă subprocesului doar câteva variabile de mediu; serverul are nevoie și de
                # cele ale aplicației (CVPARSER_DB_URL, CVPARSER_EMBED_MODEL, OLLAMA_HOST).
                StdioServerParameters(
                    command=sys.executable, args=["-m", "cvparser.mcp_server"], cwd=root, env=dict(os.environ)
                )
            )
        if self._owns_mcp:
            try:
                await self._mcp.__aenter__()
            except Exception as exc:
                raise ChatError(f"Serverul MCP nu a putut fi pornit: {exc}") from exc
        listed = await self._mcp.list_tools()
        self._all_tools = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema},
            }
            for t in listed.tools
            if t.name not in HIDDEN_TOOLS
        ]
        self._pick_tools()
        return self

    def _pick_tools(self) -> None:
        in_db = self.scope == "database"
        self.tools = [t for t in self._all_tools if (t["function"]["name"] in DB_TOOLS) == in_db]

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
        """Încarcă CV-ul în serverul MCP. În domeniul „cv” începe și o conversație nouă."""
        result = await self._mcp.call_tool("load_cv", {"path": str(path)})
        text = _tool_text(result)
        if result.is_error or text.startswith("Error"):
            raise ChatError(text.removeprefix("Error: "))
        overview = await self._mcp.call_tool("get_cv_overview", {})
        self._cv_summary = _tool_text(overview)
        if self.scope == "cv":
            self.summary = self._cv_summary
            self.reset()
        return text

    async def set_scope(self, scope: str) -> None:
        """Alege despre ce se discută: „cv” (CV-ul deschis) sau „database” (toate CV-urile salvate).

        Începe o conversație nouă. Pentru baza de date, lista CV-urilor este citită din nou.
        """
        if scope not in SCOPES:
            raise ValueError(scope)
        if scope == "database":
            listed = _tool_text(await self._mcp.call_tool("list_saved_cvs", {}))
            if listed.startswith("Error"):
                raise ChatError(listed.removeprefix("Error: "))
            summary = listed
        else:
            summary = self._cv_summary
        self.scope, self.summary = scope, summary
        self._pick_tools()
        self.reset()

    def reset(self) -> None:
        system = DB_SYSTEM if self.scope == "database" else SYSTEM
        self.messages = [{"role": "system", "content": system.format(summary=self.summary)}]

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
        if not self.tools:  # serverul nu are uneltele acestui domeniu
            raise ChatError("Serverul MCP nu oferă uneltele necesare.")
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
        in_db = self.scope == "database"
        history = [m for m in self.messages[1:] if m["role"] == "user" or (m["role"] == "assistant" and m["content"])]
        try:
            response = await self._llm.chat(
                model=self.model,
                messages=[{"role": "system", "content": DB_ROUTE_PROMPT if in_db else ROUTE_PROMPT}, *history[-5:]],
                format=DB_ROUTE_SCHEMA if in_db else ROUTE_SCHEMA,
                think=False,
                options={**OPTIONS, "temperature": 0},
            )
            choice = json.loads(response.message.content or "{}")
        except ValueError:
            return []
        except Exception as exc:
            raise _friendly(exc, self.model) from exc
        tool = choice.get("tool")

        def text(key: str) -> str:
            return str(choice.get(key) or "").strip()

        if in_db:
            if tool == "search_saved_cvs" and (text("query") or text("criteria")):
                arguments = {"query": text("query") or text("criteria")}
            elif tool == "compare_saved_cvs" and (text("names") or text("criteria") or text("query")):
                arguments = {"names": text("names"), "criteria": text("criteria") or text("query")}
            elif tool == "get_saved_cv" and text("names"):
                arguments = {"name": text("names")}
            else:
                return []
            return [{"function": {"name": tool, "arguments": arguments}}]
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
async def run_cli(path: str | None = None) -> int:
    """``main.py --cli FIȘIER --chat`` (un CV) sau ``main.py --chat`` (toate CV-urile salvate)."""
    try:
        async with ChatSession() as session:
            if path:
                await session.load_cv(path)
                about = Path(path).name
            else:
                await session.set_scope("database")
                about = "CV-urile salvate în baza de date"
            print(f"Chat despre {about} (model: {session.model}). Linie goală sau Ctrl+D pentru ieșire.\n")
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
