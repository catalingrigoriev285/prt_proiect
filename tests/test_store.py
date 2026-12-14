"""Teste pentru căutarea semantică (fără Docker și fără Ollama: baza de date și modelul sunt false)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import main as M
from cvparser import parse_file
from cvparser import store as S
from cvparser.chat import ChatError

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ANDREI = str(SAMPLES / "cv_andrei_popescu.txt")
JOHN = str(SAMPLES / "cv_john_smith.html")


class FakeLLM:
    """Ține locul clientului Ollama: dă fiecărui text un vector și reține ce i s-a cerut."""

    def __init__(self, size: int = S.DIMENSIONS):
        self.size = size
        self.inputs: list[list[str]] = []

    def embed(self, model, input):
        self.inputs.append(list(input))
        return SimpleNamespace(embeddings=[[float(len(text))] + [0.0] * (self.size - 1) for text in input])


class FakeDB:
    """Ține locul conexiunii psycopg: recunoaște interogările modulului și păstrează rândurile în memorie."""

    def __init__(self):
        self.cvs: dict[int, dict] = {}
        self.chunks: list[dict] = []
        self.nearest: list[tuple] = []  # ce întoarce interogarea NEAREST
        self.listed: list[tuple] = []  # ce întoarce interogarea LIST_CVS
        self.calls: list[tuple] = []
        self.commits = 0
        self._next = 1

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        rows: list[tuple] = []
        if sql == S.SELECT_CV:
            rows = [(i, cv["hash"]) for i, cv in self.cvs.items() if cv["source"] == params[0]]
        elif sql == S.DELETE_CV:
            del self.cvs[params[0]]
            self.chunks = [c for c in self.chunks if c["cv_id"] != params[0]]
        elif sql == S.INSERT_CV:
            self.cvs[self._next] = {"source": params[0], "name": params[1], "hash": params[2], "data": params[3]}
            rows = [(self._next,)]
            self._next += 1
        elif sql == S.INSERT_CHUNK:
            self.chunks.append({"cv_id": params[0], "kind": params[1], "content": params[2], "vector": params[3]})
        elif sql == S.LIST_CVS:
            rows = self.listed
        elif sql == S.NEAREST:
            rows = self.nearest[: params[2]]
        else:
            raise AssertionError(f"interogare neașteptată: {sql}")
        return SimpleNamespace(fetchone=lambda: rows[0] if rows else None, fetchall=lambda: rows)

    def commit(self):
        self.commits += 1


# --------------------------------------------------------------------------- #
# Fragmente și vectori
# --------------------------------------------------------------------------- #
def test_chunks_cover_the_extracted_data():
    result = parse_file(ANDREI)
    parts = S.chunks(result)
    kinds = [kind for kind, _text in parts]
    assert kinds.count("experiență") == len(result.data.experience) > 0
    assert kinds.count("educație") == len(result.data.education) > 0
    assert kinds.count("competențe") == 1
    assert all(text.strip() and len(text) <= S.CHUNK_LIMIT for _kind, text in parts)
    skills = dict(parts)["competențe"]
    assert all(skill in skills for skill in result.data.skills)


def test_chunks_fall_back_to_the_text():
    from cvparser import parse_text

    assert S.chunks(parse_text("un text oarecare, fără nimic de extras")) == [
        ("text", "un text oarecare, fără nimic de extras")
    ]
    assert S.chunks(parse_text("")) == []


def test_vector_literal():
    assert S.vector_literal([1, -0.5, 1e-7]) == "[1.0,-0.5,1e-07]"


def test_embed_rejects_wrong_size():
    with pytest.raises(ChatError, match="1024"):
        S.embed(["ceva"], FakeLLM(size=768))


def test_embed_reports_missing_model():
    class Missing:
        def embed(self, **_request):
            error = RuntimeError("not found")
            error.status_code = 404
            raise error

    with pytest.raises(ChatError, match="ollama pull bge-m3"):
        S.embed(["ceva"], Missing())


def test_embed_empty_does_not_call_the_model():
    assert S.embed([], llm=None) == []


# --------------------------------------------------------------------------- #
# Conexiunea
# --------------------------------------------------------------------------- #
def test_read_env(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comentariu\nPOSTGRES_USER=ana\nPOSTGRES_PASSWORD='p@ss=1'\n\nfără egal\n", encoding="utf-8")
    assert S.read_env(env) == {"POSTGRES_USER": "ana", "POSTGRES_PASSWORD": "p@ss=1"}
    assert S.read_env(tmp_path / "lipsă") == {}


def test_db_url():
    assert S.db_url({"POSTGRES_USER": "ana", "POSTGRES_PASSWORD": "p@ss/1", "POSTGRES_PORT": "5544"}) == (
        "postgresql://ana:p%40ss%2F1@127.0.0.1:5544/ai"
    )
    assert S.db_url({"CVPARSER_DB_URL": "postgresql://x/y", "POSTGRES_USER": "ana"}) == "postgresql://x/y"


# --------------------------------------------------------------------------- #
# Indexare
# --------------------------------------------------------------------------- #
def test_index_stores_cv_and_chunks():
    db, llm = FakeDB(), FakeLLM()
    report = S.index_files([ANDREI], db, llm)
    parts = S.chunks(parse_file(ANDREI))
    assert report == [(ANDREI, f"indexat, {len(parts)} fragmente")]
    (cv,) = db.cvs.values()
    assert cv["source"] == str(Path(ANDREI).resolve()) and cv["name"] == "Andrei Popescu-Munteanu"
    assert [(c["kind"], c["content"]) for c in db.chunks] == parts
    assert all(c["vector"].startswith("[") and c["vector"].count(",") == S.DIMENSIONS - 1 for c in db.chunks)
    assert db.commits == 1


def test_index_skips_unchanged_cv():
    db, llm = FakeDB(), FakeLLM()
    S.index_files([ANDREI], db, llm)
    assert S.index_files([ANDREI], db, llm) == [(ANDREI, "neschimbat")]
    assert len(llm.inputs) == 1 and len(db.cvs) == 1


def test_index_replaces_changed_cv():
    db, llm = FakeDB(), FakeLLM()
    S.index_files([ANDREI], db, llm)
    before = len(db.chunks)
    next(iter(db.cvs.values()))["hash"] = "alt text"
    S.index_files([ANDREI], db, llm)
    assert len(db.cvs) == 1 and len(db.chunks) == before
    assert len(llm.inputs) == 2


def test_index_again_when_the_model_changes():
    db, llm = FakeDB(), FakeLLM()
    S.index_files([ANDREI], db, llm)
    assert S.index_files([ANDREI], db, llm, model="alt-model")[0][1].startswith("indexat")


def test_index_keeps_old_data_when_the_model_fails():
    db = FakeDB()
    S.index_files([ANDREI], db, FakeLLM())
    next(iter(db.cvs.values()))["hash"] = "alt text"
    chunks = list(db.chunks)
    with pytest.raises(ChatError):
        S.index_files([ANDREI], db, FakeLLM(size=3))
    assert db.chunks == chunks


def test_index_reports_unreadable_file(tmp_path):
    db = FakeDB()
    missing = str(tmp_path / "lipsă.pdf")
    report = S.index_files([missing, JOHN], db, FakeLLM())
    assert report[0][1].startswith("eroare") and report[1][1].startswith("indexat")
    assert len(db.cvs) == 1


def test_save_result_uses_the_full_path():
    db = FakeDB()
    result = parse_file(ANDREI)
    result.source = str(SAMPLES / ".." / "samples" / "cv_andrei_popescu.txt")  # aceeași cale, scrisă altfel
    assert S.save_result(result, db, FakeLLM()) == len(S.chunks(result))
    assert S.save_result(result, db, FakeLLM()) is None
    assert [cv["source"] for cv in db.cvs.values()] == [str(Path(ANDREI).resolve())]


def test_list_cvs():
    from datetime import datetime, timezone

    at = datetime(2026, 12, 14, 10, 30, tzinfo=timezone.utc)
    db = FakeDB()
    db.listed = [
        ("/cv/ana.pdf", "Ana", "ana@example.com", 3, 12, 6, at, "Contabil"),
        ("/cv/x.txt", "", None, None, None, 1, at, None),
    ]
    assert S.list_cvs(db) == [
        S.StoredCV("/cv/ana.pdf", "Ana", "ana@example.com", 3, 12, 6, at, "Contabil"),
        S.StoredCV("/cv/x.txt", "", "", 0, 0, 1, at, ""),
    ]


# --------------------------------------------------------------------------- #
# Căutare
# --------------------------------------------------------------------------- #
def test_search_keeps_the_best_chunk_of_each_cv():
    db = FakeDB()
    db.nearest = [
        ("/a.pdf", "Ana", "experiență", "Programator Python", 0.10),
        ("/a.pdf", "Ana", "competențe", "Python, SQL", 0.20),
        ("/b.pdf", "Bogdan", "rezumat", "Contabil", 0.60),
    ]
    hits = S.search("python", conn=db, llm=FakeLLM())
    assert [(h.name, h.kind) for h in hits] == [("Ana", "experiență"), ("Bogdan", "rezumat")]
    assert hits[0].score == pytest.approx(0.90)
    sql, (vector, again, limit) = db.calls[-1]
    assert sql == S.NEAREST and vector == again and limit == 5 * S.OVERSAMPLE


def test_search_limit():
    db = FakeDB()
    db.nearest = [(f"/{i}.pdf", f"N{i}", "rezumat", "x", i / 10) for i in range(4)]
    assert [h.name for h in S.search("x", limit=2, conn=db, llm=FakeLLM())] == ["N0", "N1"]


def test_to_text():
    assert "Indexați" in S.to_text([])
    text = S.to_text([S.Hit("/cv/ana.pdf", "Ana", "rezumat", "linia unu\n  linia doi " + "x" * 300, 0.8123)])
    first, second = text.splitlines()
    assert first == "1. Ana  [0.81]  ana.pdf"
    assert second.startswith("   rezumat: linia unu linia doi x") and second.endswith("…")


def test_search_keeps_more_fragments_when_asked():
    db = FakeDB()
    db.nearest = [
        ("/a.pdf", "Ana", "experiență", "Programator Python", 0.10),
        ("/a.pdf", "Ana", "competențe", "Python, SQL", 0.20),
        ("/a.pdf", "Ana", "rezumat", "Programator", 0.30),
        ("/b.pdf", "Bogdan", "rezumat", "Contabil", 0.60),
    ]
    ana, bogdan = S.search("python", conn=db, llm=FakeLLM(), per_cv=2)
    assert (ana.kind, ana.more) == ("experiență", [("competențe", "Python, SQL")])
    assert bogdan.more == []


# --------------------------------------------------------------------------- #
# CV-urile salvate, după nume
# --------------------------------------------------------------------------- #
def stored(name: str, file: str) -> S.StoredCV:
    return S.StoredCV(f"/cv/{file}", name, "", 0, 0, 1, None)


PEOPLE = [
    stored("John A. Smith", "cv_john_smith.html"),
    stored("John W. Smith", "resume_02.pdf"),
    stored("Ionescu Maria-Alexandra", "cv_europass.docx"),
    stored("Ștefan Țurcanu", "stefan.pdf"),
    stored("Ana", "ana.pdf"),
    stored("Ana Maria Pop", "pop.pdf"),
]


@pytest.mark.parametrize("asked, file", [
    ("maria ionescu", "cv_europass.docx"),      # altă ordine, fără majuscule, nume parțial
    ("STEFAN TURCANU", "stefan.pdf"),           # fără diacritice
    ("John W. Smith", "resume_02.pdf"),
    ("resume_02.pdf", "resume_02.pdf"),         # numele fișierului
    ("Ana", "ana.pdf"),                         # numele exact are întâietate față de „Ana Maria Pop”
])
def test_find_cvs(asked, file):
    found, problems = S.find_cvs([asked], PEOPLE)
    assert [Path(cv.source).name for cv in found] == [file] and problems == []


def test_find_cvs_does_not_guess():
    found, problems = S.find_cvs(["John Smith", "Vasile", " ", "maria ionescu", "Ionescu"], PEOPLE)
    assert [cv.name for cv in found] == ["Ionescu Maria-Alexandra"]  # o singură dată, deși a fost cerut de două ori
    assert len(problems) == 2
    assert "several" in problems[0] and "John A. Smith (cv_john_smith.html)" in problems[0]
    assert problems[1] == "No saved CV is named 'Vasile'."


def test_load_result_rebuilds_the_data():
    import json

    result = parse_file(ANDREI)

    class DB:
        def execute(self, sql, params=()):
            assert sql == S.SELECT_DATA
            row = (json.loads(S.to_json(result.data)),) if params == ("/cv/andrei.txt",) else None
            return SimpleNamespace(fetchone=lambda: row)

    saved = S.load_result("/cv/andrei.txt", DB())
    assert saved.data == result.data and saved.source == "/cv/andrei.txt"
    # textul în care se caută cuvintele unei cerințe: valorile, fără numele câmpurilor din JSON
    assert "Laravel" in saved.text and "skills" not in saved.text and "organisation" not in saved.text
    assert S.load_result("/cv/altul.txt", DB()) is None


# --------------------------------------------------------------------------- #
# Linia de comandă
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("argv", [
    ["--limit", "3"],                           # fără --search
    ["--search", "python", "--limit", "0"],
    ["--index", ANDREI, "--search", "python"],
])
def test_cli_argument_errors(argv):
    with pytest.raises(SystemExit) as exit_info:
        M.main(argv)
    assert exit_info.value.code == 2


def test_cli_search(monkeypatch, capsys):
    monkeypatch.setattr(S, "search", lambda query, limit: [S.Hit("/cv/ana.pdf", "Ana", "rezumat", query, limit / 10)])
    assert M.main(["--search", "python", "--limit", "3"]) == 0
    assert capsys.readouterr().out == "1. Ana  [0.30]  ana.pdf\n   rezumat: python\n"


def test_cli_reports_stopped_database(monkeypatch, capsys):
    def stopped():
        raise S.StoreError("Nu mă pot conecta la baza de date. Porniți-o cu: docker compose up -d")

    monkeypatch.setattr(S, "connect", stopped)
    assert M.main(["--index", ANDREI]) == 1
    assert "docker compose up -d" in capsys.readouterr().err
