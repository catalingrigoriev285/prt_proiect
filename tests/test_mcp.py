"""Teste pentru serverul MCP și pentru bucla de chat (fără Ollama: modelul este înlocuit cu unul fals)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("mcp")

from mcp import Client  # noqa: E402

from cvparser import mcp_server as S  # noqa: E402
from cvparser import parse_file, store  # noqa: E402
from cvparser.chat import DB_TOOLS, ChatError, ChatSession  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
CV = str(SAMPLES / "cv_andrei_popescu.txt")
ELENA = str(SAMPLES / "cv_elena_rusu.pdf")
MARIA = str(SAMPLES / "cv_europass_maria_ionescu.docx")


@pytest.fixture(autouse=True)
def no_cv(monkeypatch):
    monkeypatch.setattr(S, "_current", None)


# --------------------------------------------------------------------------- #
# Uneltele, apelate ca funcții obișnuite
# --------------------------------------------------------------------------- #
def test_tools_need_a_loaded_cv():
    for call in (S.get_cv_overview, S.get_cv_text, lambda: S.get_cv_section("skills"), lambda: S.search_cv_text("x")):
        assert call() == S.NO_CV


def test_load_cv_returns_summary():
    out = S.load_cv(CV)
    assert out.startswith("CV loaded: cv_andrei_popescu.txt")
    assert "Andrei Popescu-Munteanu" in out


def test_load_cv_reports_missing_file():
    assert S.load_cv(str(SAMPLES / "nu_exista.pdf")).startswith("Error:")
    assert S.get_cv_overview() == S.NO_CV


def test_overview_counts_entries():
    S.load_cv(CV)
    overview = json.loads(S.get_cv_overview())
    assert overview["name"] == "Andrei Popescu-Munteanu"
    assert overview["experience_entries"] >= 2
    assert overview["education_entries"] == 3


@pytest.mark.parametrize("section", S.SECTIONS)
def test_every_section_is_returned(section):
    S.load_cv(CV)
    out = S.get_cv_section(section)
    assert not out.startswith("Error")
    json.loads(out)


def test_section_content():
    S.load_cv(CV)
    assert json.loads(S.get_cv_section("contact"))["emails"] == ["andrei.popescu+cv@example.com"]
    assert {"language": "Engleză", "level": "C1"} in json.loads(S.get_cv_section("languages"))
    assert "Soft Expert S.R.L." in S.get_cv_section("experience")


@pytest.mark.parametrize("alias, section", [("phones", "contact"), ("Work Experience", "experience"), ("STUDII", "education")])
def test_section_aliases(alias, section):
    S.load_cv(CV)
    assert S.get_cv_section(alias) == S.get_cv_section(section)


def test_unknown_section_lists_valid_ones():
    S.load_cv(CV)
    out = S.get_cv_section("hobbies")
    assert out.startswith("Error") and "experience" in out


def test_missing_section_is_not_an_error():
    S.load_cv(str(SAMPLES / "cv_elena_rusu.pdf"))
    assert S.get_cv_section("certifications").startswith(("The CV has no", "["))


def test_search_ignores_case_and_diacritics():
    S.load_cv(CV)
    assert "Docker" in S.search_cv_text("docker")
    assert "Universității" in S.search_cv_text("UNIVERSITATII")
    assert S.search_cv_text("kubernetes").startswith("No line")
    assert S.search_cv_text("   ").startswith("Error")


def test_timeline_tool():
    assert S.get_cv_timeline() == S.NO_CV
    S.load_cv(CV)
    out = json.loads(S.get_cv_timeline())
    assert out["total_work_experience_months"] > 0
    assert {"type": "job", "title": "Stagiar"}.items() <= next(e for e in out["entries"] if e["title"] == "Stagiar").items()
    assert next(e for e in out["entries"] if e["title"] == "Stagiar")["duration"] == "4 luni"


def test_router_can_pick_the_timeline():
    llm = FakeLLM("Nu știu.", '{"tool": "get_cv_timeline", "section": "experience", "query": ""}', "Peste 6 ani.")
    _, answer, _, tools = chat(llm, "Câți ani de experiență are?")
    assert tools == ["get_cv_timeline()"] and answer == "Peste 6 ani."


def test_full_text_is_truncated(monkeypatch):
    S.load_cv(CV)
    assert "Andrei" in S.get_cv_text()
    monkeypatch.setattr(S, "MAX_TEXT", 50)
    assert "truncated" in S.get_cv_text()


# --------------------------------------------------------------------------- #
# Protocolul MCP și bucla de chat
# --------------------------------------------------------------------------- #
class FakeLLM:
    """Ține locul clientului Ollama: întoarce pe rând răspunsurile pregătite și reține cererile."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[dict] = []

    async def chat(self, **request):
        self.requests.append({**request, "messages": [dict(m) for m in request["messages"]]})
        reply = self.replies.pop(0)
        if not request.get("stream"):  # pasul de alegere a uneltei
            return SimpleNamespace(message=SimpleNamespace(content=reply))

        async def stream():
            if isinstance(reply, tuple):  # (unealtă, argumente)
                call = SimpleNamespace(function=SimpleNamespace(name=reply[0], arguments=reply[1]))
                yield SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[call]))
            else:
                for word in reply.split(" "):
                    yield SimpleNamespace(message=SimpleNamespace(content=word + " ", tool_calls=None))

        return stream()


def chat(llm: FakeLLM, question: str, path: str = CV):
    """Rulează o întrebare printr-un client MCP legat direct de server (fără subproces)."""

    async def run():
        tokens, tools = [], []
        async with Client(S.mcp) as client:
            async with ChatSession(llm=llm, mcp_client=client) as session:
                await session.load_cv(path)
                answer = await session.ask(question, on_token=tokens.append, on_tool=tools.append)
                return session, answer, tokens, tools

    return asyncio.run(run())


def test_server_lists_tools_over_mcp():
    async def run():
        async with Client(S.mcp) as client:
            return [t.name for t in (await client.list_tools()).tools]

    assert asyncio.run(run()) == [
        "load_cv", "get_cv_overview", "get_cv_section", "search_cv_text", "get_cv_timeline", "get_cv_text",
        "search_saved_cvs", "list_saved_cvs", "get_saved_cv", "compare_saved_cvs",
    ]


def test_model_tool_call_goes_through_mcp():
    llm = FakeLLM(("get_cv_section", {"section": "languages"}), "Engleză C1.")
    session, answer, tokens, tools = chat(llm, "Ce limbi vorbește?")
    assert answer == "Engleză C1."
    assert "".join(tokens).strip() == answer
    assert tools == ["get_cv_section(languages)"]
    # modelul primește uneltele serverului, fără load_cv, iar rezultatul uneltei ajunge înapoi la el
    assert [t["function"]["name"] for t in llm.requests[0]["tools"]] == [
        "get_cv_overview", "get_cv_section", "search_cv_text", "get_cv_timeline", "get_cv_text",
    ]
    tool_message = llm.requests[1]["messages"][-1]
    assert tool_message["role"] == "tool" and '"Engleză"' in tool_message["content"]
    assert [m["role"] for m in session.messages] == ["system", "user", "assistant", "tool", "assistant"]


def test_router_picks_a_tool_when_the_model_does_not():
    llm = FakeLLM("Nu știu.", '{"tool": "search_cv_text", "section": "skills", "query": "Docker"}', "Da, Docker.")
    _, answer, tokens, tools = chat(llm, "Are experiență cu Docker?")
    assert tools == ["search_cv_text(Docker)"]
    assert answer == "Da, Docker."
    assert "Nu știu" not in "".join(tokens)  # răspunsul dat fără unealtă nu este afișat
    assert "format" in llm.requests[1]


def test_router_none_keeps_the_direct_answer():
    llm = FakeLLM("Salut!", '{"tool": "none", "section": "contact", "query": ""}')
    _, answer, tokens, tools = chat(llm, "Salut")
    assert (answer, tools, "".join(tokens).strip()) == ("Salut!", [], "Salut!")


def test_unknown_tool_is_reported_to_the_model():
    llm = FakeLLM(("delete_cv", {}), ("load_cv", {"path": "/etc/passwd"}), "Gata.")
    session, answer, _, _ = chat(llm, "Șterge CV-ul")
    assert answer == "Gata."
    errors = [m["content"] for m in session.messages if m["role"] == "tool"]
    assert len(errors) == 2 and all(e.startswith("Error: there is no tool") for e in errors)
    assert Path(S._current.source).name == "cv_andrei_popescu.txt"  # modelul nu poate încărca alt fișier


def test_rounds_are_limited():
    llm = FakeLLM(*[("get_cv_overview", {})] * 4, "Răspuns final.")
    _, answer, _, tools = chat(llm, "?")
    assert answer == "Răspuns final." and len(tools) == 4
    assert llm.requests[-1]["tools"] is None  # ultima rundă este fără unelte


def test_failed_question_leaves_no_trace():
    class Down(FakeLLM):
        async def chat(self, **request):
            raise ConnectionError("refused")

    async def run():
        async with Client(S.mcp) as client:
            async with ChatSession(llm=Down(), mcp_client=client) as session:
                await session.load_cv(CV)
                with pytest.raises(ChatError, match="Ollama"):
                    await session.ask("Ce studii are?")
                return session.messages

    assert [m["role"] for m in asyncio.run(run())] == ["system"]


def test_load_cv_error_is_raised():
    async def run():
        async with Client(S.mcp) as client:
            async with ChatSession(llm=FakeLLM(), mcp_client=client) as session:
                with pytest.raises(ChatError, match="nu există"):
                    await session.load_cv(str(SAMPLES / "nu_exista.pdf"))
                with pytest.raises(ChatError, match="Niciun CV"):
                    await session.ask("Ce studii are?")

    asyncio.run(run())


# --------------------------------------------------------------------------- #
# Uneltele bazei de date (fără Docker: funcțiile din store sunt înlocuite)
# --------------------------------------------------------------------------- #
class Closable:
    def close(self):
        pass


@pytest.fixture
def saved(monkeypatch):
    """O bază de date falsă cu trei CV-uri de exemplu. Întoarce lista căutărilor făcute."""
    results = {path: parse_file(path) for path in (CV, ELENA, MARIA)}
    rows = [
        store.StoredCV(path, r.data.name, "", len(r.data.experience), len(r.data.skills), 1, None,
                       r.data.experience[0].title)
        for path, r in results.items()
    ]
    searches: list[tuple[str, int]] = []

    def search(query, limit=5, conn=None, per_cv=1, **_kwargs):
        searches.append((query, limit))
        hits = [
            store.Hit(ELENA, "Elena Rusu", "competențe", "Python, Pandas, SQL", 0.62, [("rezumat", "Analist de date")]),
            store.Hit(MARIA, "Ionescu Maria-Alexandra", "competențe", "Python, Java, SQL", 0.53),
            store.Hit(CV, "Andrei Popescu-Munteanu", "experiență", "Programator Backend", 0.48),
        ]
        return hits[:limit]

    monkeypatch.setattr(store, "connect", Closable)
    monkeypatch.setattr(store, "list_cvs", lambda conn=None: rows)
    monkeypatch.setattr(store, "search", search)
    monkeypatch.setattr(store, "load_result", lambda source, conn=None: results.get(source))
    return searches


def test_search_saved_cvs(saved):
    out = S.search_saved_cvs("Python SQL", 2)
    assert saved == [("Python SQL", 2)]
    lines = out.split("\n")
    assert lines[1] == "1. Elena Rusu (cv_elena_rusu.pdf), relevance 0.62"
    assert lines[2].strip() == "query words written in this CV: python, sql"
    assert [l.strip() for l in lines[3:5]] == ["- competențe: Python, Pandas, SQL", "- rezumat: Analist de date"]
    assert "Andrei" not in out
    assert S.search_saved_cvs("  ") == "Error: empty query."


def test_search_saved_cvs_drops_what_does_not_match(saved, monkeypatch):
    # „analist” apare doar în CV-ul Elenei; celelalte două sunt sub prag și nu conțin cuvântul
    out = S.search_saved_cvs("analist")
    assert out.startswith("1 saved CVs match 'analist'") and "1. Elena Rusu" in out
    assert "Maria" not in out and out.endswith("The other 2 CVs checked do not match and are not shown.")
    # fără cuvântul în CV, dar aproape ca sens de primul rezultat: rămâne (întrebare în altă limbă decât CV-ul)
    assert "Maria" not in S.search_saved_cvs("vânzător")
    monkeypatch.setattr(S, "SCORE_MARGIN", 0.10)
    assert "2. Ionescu Maria-Alexandra" in S.search_saved_cvs("vânzător")
    assert "none (similar in meaning only)" in S.search_saved_cvs("vânzător")
    # doar o parte din cuvinte („python”, nu și „kafka”): rămâne cine este aproape de primul rezultat
    assert S.search_saved_cvs("Python Kafka").startswith("3 saved CVs match")
    monkeypatch.setattr(S, "SCORE_MARGIN", 0.05)
    assert S.search_saved_cvs("Python Kafka").startswith("2 saved CVs match")
    # nimic peste prag și niciun cuvânt găsit: unealta spune că nu se potrivește nimeni
    monkeypatch.setattr(S, "MIN_SCORE", 0.70)
    out = S.search_saved_cvs("vânzător")
    assert out.startswith("No saved CV clearly matches 'vânzător'. The closest one is Elena Rusu")


def test_search_saved_cvs_empty_database(saved, monkeypatch):
    monkeypatch.setattr(store, "search", lambda *args, **kwargs: [])
    assert S.search_saved_cvs("Python") == S.NO_SAVED


def test_list_saved_cvs(saved):
    out = S.list_saved_cvs().split("\n")
    assert out[0] == "3 saved CVs:"
    assert "- Elena Rusu (cv_elena_rusu.pdf): Analist de date" in out


def test_get_saved_cv(saved):
    out = S.get_saved_cv("maria ionescu")
    assert out.startswith("File: cv_europass_maria_ionescu.docx\nContact: maria.ionescu@example.com")
    assert "Candidate: Ionescu Maria-Alexandra" in out and "Total work experience:" in out
    assert "Selenium" in out
    missing = S.get_saved_cv("Vasile")
    assert missing.startswith("Error: No saved CV is named 'Vasile'.") and "list_saved_cvs" in missing


@pytest.mark.parametrize("names", ["Andrei Popescu, Elena Rusu", "Andrei Popescu și Elena Rusu", "andrei popescu vs elena rusu"])
def test_compare_saved_cvs(saved, names):
    out = S.compare_saved_cvs(names, "analist de date SQL")
    assert saved == []  # numele au fost recunoscute: nu este nevoie de căutare
    andrei, elena = out.split("\n\n")
    assert andrei.startswith("Candidate: Andrei Popescu-Munteanu") and elena.startswith("Candidate: Elena Rusu")
    assert "Requirement keywords found in the CV (3 of 3): analist, date, sql" in elena
    assert "Better than the other candidates at:" in andrei and "Weaker than the other candidates at:" in andrei
    assert len(out) <= S.COMPARE_BUDGET + 2


def test_compare_without_names_uses_the_search(saved):
    out = S.compare_saved_cvs("", "programator Python")
    assert saved == [("programator Python", 3)]
    assert out.startswith("Compared the saved CVs that best match 'programator Python'.")
    assert out.count("Candidate: ") == 3


def test_compare_needs_two_people(saved):
    out = S.compare_saved_cvs("Elena Rusu, Vasile")
    assert out.startswith("Error: No saved CV is named 'Vasile'. A comparison needs at least 2 people.")
    # un singur nume recunoscut, dar cu cerință: ceilalți vin din căutare, iar numele necunoscut este semnalat
    out = S.compare_saved_cvs("Elena Rusu, Vasile", "Python")
    assert "No saved CV is named 'Vasile'." in out and out.count("Candidate: ") == 3


def test_database_errors_reach_the_model_as_text(monkeypatch):
    def stopped(*_args, **_kwargs):
        raise store.StoreError("Nu mă pot conecta la baza de date.")

    monkeypatch.setattr(store, "connect", stopped)
    monkeypatch.setattr(store, "list_cvs", stopped)
    for call in (S.list_saved_cvs, lambda: S.search_saved_cvs("x"), lambda: S.get_saved_cv("x"),
                 lambda: S.compare_saved_cvs("a, b")):
        assert call() == "Error: Nu mă pot conecta la baza de date."


# --------------------------------------------------------------------------- #
# Chatul despre baza de date
# --------------------------------------------------------------------------- #
def db_chat(llm: FakeLLM, question: str):
    async def run():
        tools = []
        async with Client(S.mcp) as client:
            async with ChatSession(llm=llm, mcp_client=client) as session:
                await session.set_scope("database")
                answer = await session.ask(question, on_tool=tools.append)
                return session, answer, tools

    return asyncio.run(run())


def test_database_scope_has_its_own_tools_and_prompt(saved):
    llm = FakeLLM(("search_saved_cvs", {"query": "Python"}), "Elena Rusu.")
    session, answer, tools = db_chat(llm, "Cine știe Python?")
    assert answer == "Elena Rusu." and tools == ["search_saved_cvs(Python)"]
    # lista CV-urilor este în instrucțiuni, nu printre unelte
    assert {t["function"]["name"] for t in llm.requests[0]["tools"]} == DB_TOOLS - {"list_saved_cvs"}
    system = session.messages[0]["content"]
    assert system.startswith("You answer questions about a database") and "Elena Rusu (cv_elena_rusu.pdf)" in system
    found = llm.requests[1]["messages"][-1]
    assert found["role"] == "tool" and "1. Elena Rusu" in found["content"]
    assert 'question "Cine știe Python?"' in found["content"]


@pytest.mark.parametrize("choice, call", [
    ({"tool": "search_saved_cvs", "query": "Python", "names": "", "criteria": ""}, "search_saved_cvs(Python)"),
    ({"tool": "compare_saved_cvs", "query": "", "names": "Elena Rusu, Andrei Popescu", "criteria": "analist"},
     "compare_saved_cvs(Elena Rusu, Andrei Popescu, analist)"),
    ({"tool": "get_saved_cv", "query": "", "names": "Elena Rusu", "criteria": ""}, "get_saved_cv(Elena Rusu)"),
])
def test_database_router(saved, choice, call):
    llm = FakeLLM("Nu știu.", json.dumps(choice), "Răspuns.")
    _, answer, tools = db_chat(llm, "?")
    assert (answer, tools) == ("Răspuns.", [call])
    assert llm.requests[1]["format"]["properties"]["tool"]["enum"][0] == "search_saved_cvs"


def test_database_router_none_answers_from_the_list(saved):
    llm = FakeLLM("Sunt 3 CV-uri.", '{"tool": "none", "query": "", "names": "", "criteria": ""}')
    _, answer, tools = db_chat(llm, "Câte CV-uri sunt salvate?")
    assert (answer, tools) == ("Sunt 3 CV-uri.", [])


def test_database_tools_are_hidden_in_cv_scope(saved):
    llm = FakeLLM(("search_saved_cvs", {"query": "Python"}), "Gata.")
    session, _, _, _ = chat(llm, "Cine știe Python?")
    errors = [m["content"] for m in session.messages if m["role"] == "tool"]
    assert len(errors) == 1 and errors[0].startswith("Error: there is no tool")
    assert saved == []


def test_scope_switch_starts_a_new_conversation(saved):
    async def run():
        async with Client(S.mcp) as client:
            async with ChatSession(llm=FakeLLM(("get_cv_overview", {}), "Andrei."), mcp_client=client) as session:
                await session.load_cv(CV)
                await session.ask("Cine este?")
                await session.set_scope("database")
                in_db = [m["role"] for m in session.messages], session.messages[0]["content"]
                await session.load_cv(ELENA)  # un CV deschis între timp nu întrerupe conversația despre baza de date
                kept = session.messages[0]["content"] == in_db[1]
                await session.set_scope("cv")
                return in_db, kept, session.messages[0]["content"], [t["function"]["name"] for t in session.tools]

    (roles, db_system), kept, cv_system, tools = asyncio.run(run())
    assert roles == ["system"] and "Saved CVs:" in db_system and kept
    assert cv_system.startswith("You answer questions about one person's CV") and "Elena Rusu" in cv_system
    assert not DB_TOOLS & set(tools)


def test_stopped_database_is_reported_when_choosing_the_scope(monkeypatch):
    def stopped(*_args, **_kwargs):
        raise store.StoreError("Nu mă pot conecta la baza de date. Porniți-o cu: docker compose up -d")

    monkeypatch.setattr(store, "list_cvs", stopped)

    async def run():
        async with Client(S.mcp) as client:
            async with ChatSession(llm=FakeLLM(), mcp_client=client) as session:
                with pytest.raises(ChatError, match="docker compose up -d"):
                    await session.set_scope("database")
                return session.scope

    assert asyncio.run(run()) == "cv"
