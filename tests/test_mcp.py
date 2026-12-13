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
from cvparser.chat import ChatError, ChatSession  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
CV = str(SAMPLES / "cv_andrei_popescu.txt")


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
