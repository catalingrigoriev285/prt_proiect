"""Teste pentru compararea CV-urilor (fără Ollama: modelul este înlocuit cu unul fals)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cvparser import compare as C
from cvparser.chat import ChatError

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ANDREI = str(SAMPLES / "cv_andrei_popescu.txt")
ELENA = str(SAMPLES / "cv_elena_rusu.pdf")
JOHN = str(SAMPLES / "cv_john_smith.html")


class FakeLLM:
    """Ține locul clientului Ollama: întoarce pe rând răspunsurile pregătite și reține cererile."""

    def __init__(self, *replies):
        self.replies = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) for r in replies]
        self.requests: list[dict] = []

    async def chat(self, **request):
        self.requests.append(request)
        return SimpleNamespace(message=SimpleNamespace(content=self.replies.pop(0)))


def review(score: int, strengths=("Are experiență.",), weaknesses=()) -> dict:
    return {"puncte_forte": list(strengths), "puncte_slabe": list(weaknesses), "nota": score}


WHY = {"motivare": "Este cel mai potrivit."}


def run(candidates, llm, criteria="", **kwargs):
    return asyncio.run(C.compare(candidates, criteria, llm=llm, **kwargs))


# --------------------------------------------------------------------------- #
# Statistici
# --------------------------------------------------------------------------- #
def test_stats_come_from_the_extracted_data():
    (andrei, elena, john), errors = C.load([ANDREI, ELENA, JOHN])
    assert errors == []
    assert [c.id for c in (andrei, elena, john)] == ["A", "B", "C"]
    assert andrei.name == "Andrei Popescu-Munteanu" and andrei.file == "cv_andrei_popescu.txt"
    assert andrei.stats["degree"] == C.DEGREE_RANK["Master"]
    assert (andrei.stats["languages"], andrei.stats["skills"], andrei.stats["certifications"]) == (4, 16, 2)
    assert john.stats["experience_months"] > andrei.stats["experience_months"] > elena.stats["experience_months"]
    assert andrei.stats["match"] is None  # fără cerință nu există potrivire
    assert C.stat_text("degree", andrei.stats["degree"]) == "Master"
    assert "ani" in C.stat_text("experience_months", andrei.stats["experience_months"])


def test_unknown_values_are_not_zero():
    # resume_04 are perioade necompletate („20XX”): durata experienței nu se poate calcula
    (c, _other), _ = C.load([str(SAMPLES / "resume_04.pdf"), ANDREI])
    assert c.stats["experience_months"] is None
    assert C.stat_text("experience_months", None) == "necunoscută"
    assert C.stat_text("degree", None) == "—"


def test_unreadable_file_is_reported_and_the_rest_continue():
    candidates, errors = C.load([ANDREI, str(SAMPLES / "nu_exista.pdf"), ELENA])
    assert [c.id for c in candidates] == ["A", "B"]
    assert len(errors) == 1 and errors[0].startswith("nu_exista.pdf")


def test_same_name_gets_a_distinct_label():
    candidates, _ = C.load([JOHN, JOHN, ANDREI])
    labels = [c.label for c in candidates]
    assert len(set(labels)) == 3 and labels[2] == "Andrei Popescu-Munteanu"
    assert all("cv_john_smith.html" in label for label in labels[:2])


def test_leaders_mark_the_best_value_and_skip_ties():
    candidates, _ = C.load([ANDREI, ELENA, JOHN])
    best = C.leaders(candidates)
    assert best["experience_months"] == {"C"}
    assert best["skills"] == {"A"} and best["certifications"] == {"A"}
    assert best["degree"] == set()  # toți au master
    assert best["jobs"] == set() and best["fields"] == set()  # indicatori doar informativi
    worst = C.leaders(candidates, worst=True)
    assert worst["experience_months"] == {"B"}
    assert worst["certifications"] == {"B", "C"}


# --------------------------------------------------------------------------- #
# Cuvintele din cerință
# --------------------------------------------------------------------------- #
def test_keywords_drop_filler_words_and_duplicates():
    assert C.keywords("Analist de date cu Python și SQL, Python") == ["analist", "date", "python", "sql"]
    assert C.keywords("We need a C++ / C# developer for .NET.") == ["c++", "c#", "developer", ".net"]
    assert C.keywords("") == []


@pytest.mark.parametrize(
    "text, word, found",
    [
        ("Limbaje: Java, Go", "java", True),
        ("Limbaje: JavaScript", "java", False),  # „Java” nu se potrivește în „JavaScript”
        ("Limbaje: C++, C#", "c", False),  # nici „C” în „C++” sau „C#”
        ("Limbaje: C, Python", "c", True),
        ("Limbaje: C++", "c++", True),
        ("ASP.NET și .NET Core", ".net", True),
        ("Django, Flask", "go", False),  # „go” din „Django”
        ("Experiență cu Kubernetes.", "kubernetes", True),
        ("Programator în Știința Datelor", "stiinta", True),  # fără diacritice și majuscule
    ],
)
def test_keyword_hits(text, word, found):
    assert (C.keyword_hits(text, [word]) == [word]) is found


def test_match_is_counted_per_cv():
    andrei, elena, john = C.load([ANDREI, ELENA, JOHN], "Analist de date cu Python și SQL")[0]
    assert elena.hits == ["analist", "date", "python", "sql"]
    assert elena.stats["match"] == 4 > andrei.stats["match"]
    assert C.cell(elena, "match") == "4 din 4 (analist, date, python, sql)"
    assert C.leaders([andrei, elena, john])["match"] == {"B"}
    assert C.shown_metrics([andrei, elena])[0][0] == "match"
    assert "match" not in [m[0] for m in C.shown_metrics(C.load([ANDREI, ELENA])[0])]


# --------------------------------------------------------------------------- #
# Ce primește modelul
# --------------------------------------------------------------------------- #
def test_facts_hold_the_computed_numbers_and_the_comparison():
    candidates, _ = C.load([ANDREI, ELENA, JOHN], "Go Kubernetes")
    elena = candidates[1]
    text = C.facts(elena, compared=C.standing(candidates)[elena.id])
    assert "Total work experience: 6 ani" in text
    assert "Highest degree: Master's degree" in text
    assert "Requirement keywords found in the CV (0 of 2): none" in text
    assert "Requirement keywords NOT in the CV: go, kubernetes" in text
    weaker = next(line for line in text.split("\n") if line.startswith("Weaker than"))
    assert "total work experience" in weaker and "John A. Smith has 12 ani" in weaker
    assert "Andrei" not in text.replace(weaker, "")  # în rest, doar datele acestui candidat


def test_facts_fit_the_budget():
    (c, _other), _ = C.load([ANDREI, ELENA])
    full = C.facts(c)
    assert "Optimizarea interogărilor MySQL" in full
    short = C.facts(c, budget=900)
    assert len(short) <= 900 and "Skills (16)" in short  # întâi dispar descrierile posturilor
    assert len(C.facts(c, budget=200)) <= 200


def test_each_cv_is_reviewed_alone_with_a_schema():
    candidates, _ = C.load([ANDREI, ELENA])
    llm = FakeLLM(review(7), review(6), WHY)
    run(candidates, llm, "Python")
    assert len(llm.requests) == 3
    first, second, why = llm.requests
    assert first["format"] == C.REVIEW_SCHEMA and first["think"] is False
    assert "Elena Rusu" not in first["messages"][1]["content"].split("Weaker than")[0]
    assert "Candidate: Elena Rusu" in second["messages"][1]["content"]
    assert '"Python"' in first["messages"][0]["content"]  # cerința ajunge în instrucțiuni
    assert why["format"] == C.WHY_SCHEMA and "Andrei Popescu-Munteanu" in why["messages"][0]["content"]


# --------------------------------------------------------------------------- #
# Verdictul
# --------------------------------------------------------------------------- #
def test_ranking_follows_the_model_scores():
    candidates, _ = C.load([ANDREI, ELENA, JOHN])
    steps = []
    llm = FakeLLM(review(5, weaknesses=["Mai puțină experiență."]), review(6), review(9), WHY)
    verdict = run(candidates, llm, on_step=steps.append)
    assert (verdict.winner, verdict.ranking) == ("C", ["C", "B", "A"])
    assert verdict.summary == "Este cel mai potrivit."
    assert verdict.strengths["A"] == ["Are experiență."] and verdict.weaknesses["A"] == ["Mai puțină experiență."]
    assert [c.score for c in candidates] == [5, 6, 9]
    assert len(steps) == 4 and "1 din 3" in steps[0] and "motivează" in steps[-1]


def test_equal_scores_are_settled_by_the_numbers():
    # aceeași notă pentru toți: decide potrivirea cu cerința, apoi indicatorii la care candidatul conduce
    candidates, _ = C.load([ANDREI, ELENA, JOHN], "Analist de date cu Python și SQL")
    assert run(candidates, FakeLLM(review(7), review(7), review(7), WHY), "Analist de date").ranking[0] == "B"
    candidates, _ = C.load([ELENA, JOHN, ANDREI])
    assert run(candidates, FakeLLM(review(7), review(7), review(7), WHY)).ranking == ["C", "B", "A"]


def test_repeated_and_extra_points_are_dropped():
    reply = {"puncte_forte": ["Știe  Python.", "știe python.", "", "B", "C", "D"], "puncte_slabe": "nimic", "nota": 42}
    assert C.parse_review(json.dumps(reply)) == (["Știe Python.", "B", "C"], [], 10)
    assert C.parse_review('{"puncte_forte": [], "puncte_slabe": []}')[2] is None


def test_invalid_answer_is_asked_again():
    candidates, _ = C.load([ANDREI, ELENA])
    llm = FakeLLM("nu este JSON", review(8), review(6), {"motivare": " "}, WHY)
    verdict = run(candidates, llm)
    assert verdict.winner == "A" and verdict.summary == "Este cel mai potrivit."
    retry = llm.requests[1]
    assert retry["messages"][-1]["role"] == "user" and "not valid" in retry["messages"][-1]["content"]
    assert retry["options"]["temperature"] > llm.requests[0]["options"]["temperature"] == 0


def test_two_invalid_answers_raise():
    candidates, _ = C.load([ANDREI, ELENA])
    with pytest.raises(ChatError, match="răspuns valid"):
        run(candidates, FakeLLM("{", "[]"))


def test_one_cv_is_not_a_comparison():
    candidates, _ = C.load([ANDREI])
    with pytest.raises(ChatError, match="cel puțin 2"):
        run(candidates, FakeLLM())


def test_ollama_down_gives_a_readable_error():
    class Down:
        async def chat(self, **request):
            raise ConnectionError("refused")

    candidates, _ = C.load([ANDREI, ELENA])
    with pytest.raises(ChatError, match="Ollama"):
        run(candidates, Down())


def test_text_output_has_the_table_and_the_verdict():
    candidates, _ = C.load([ANDREI, ELENA, JOHN])
    table = C.to_text(candidates)
    assert "A. Andrei Popescu-Munteanu" in table and "cv_elena_rusu.pdf" in table
    row = next(line for line in table.split("\n") if "Certificări" in line)
    assert row.split() == ["Certificări", "2", "*", "0", "0"]
    assert "VERDICT" not in table
    verdict = run(candidates, FakeLLM(review(5), review(6, weaknesses=["Fără certificări."]), review(9), WHY))
    text = C.to_text(candidates, verdict)
    assert "Recomandat: John A. Smith" in text
    assert "1. John A. Smith (cv_john_smith.html, nota 9/10)" in text and "- Fără certificări." in text


def test_unknown_values_do_not_create_a_leader():
    # resume_04 nu are perioade complete: pauzele lui sunt necunoscute, iar ceilalți doi sunt la egalitate (0)
    candidates, _ = C.load([ANDREI, ELENA, str(SAMPLES / "resume_04.pdf")])
    assert [c.stats["gaps"] for c in candidates] == [0, 0, None]
    assert C.leaders(candidates)["gaps"] == set()
    assert C.leaders(candidates)["experience_months"] == {"A"}
    # o singură valoare cunoscută nu are cu ce să fie comparată
    assert C.leaders(candidates[1:])["experience_months"] == set()
