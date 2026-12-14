"""Căutare semantică în CV-uri: Postgres cu pgvector și embeddings de la un model local Ollama.

``index_files`` analizează CV-urile cu expresiile regulate obișnuite (``parse_file``), împarte
datele extrase în fragmente (rezumat, fiecare loc de muncă, fiecare studiu, competențe…), cere
modelului un vector pentru fiecare fragment și le salvează în baza de date. ``search`` transformă
întrebarea în vector și cere bazei de date fragmentele cele mai apropiate (distanța cosinus).

Baza de date pornește cu ``docker compose up -d`` (vezi ``docker-compose.yml`` și ``db/init``).
Modulul nu schimbă extragerea: salvează doar ce a găsit deja ``Extractor``.
"""

from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .chat import ChatError, _friendly
from .export import to_json
from .extractor import CVData, Education, Experience, Language, Link, Result, fold, parse_file
from .readers import ReaderError

ROOT = Path(__file__).resolve().parent.parent
EMBED_MODEL = os.environ.get("CVPARSER_EMBED_MODEL", "bge-m3")
DIMENSIONS = 1024  # dimensiunea coloanei vector(1024) din db/init/01_schema.sql
CHUNK_LIMIT = 4000  # caractere; un fragment mai lung este tăiat înainte de a fi trimis modelului
OVERSAMPLE = 10  # câte fragmente se cer pentru fiecare CV dorit, fiindcă un CV are mai multe fragmente

SELECT_CV = "SELECT id, text_hash FROM cvs WHERE source = %s"
DELETE_CV = "DELETE FROM cvs WHERE id = %s"
INSERT_CV = "INSERT INTO cvs (source, name, text_hash, data) VALUES (%s, %s, %s, %s::jsonb) RETURNING id"
INSERT_CHUNK = "INSERT INTO cv_chunks (cv_id, kind, content, embedding) VALUES (%s, %s, %s, %s::vector)"
# ORDER BY ... <=> ... LIMIT este forma pe care o poate servi indexul HNSW.
NEAREST = """
SELECT c.source, c.name, k.kind, k.content, k.embedding <=> %s::vector AS distance
FROM cv_chunks k JOIN cvs c ON c.id = k.cv_id
ORDER BY k.embedding <=> %s::vector
LIMIT %s
"""
# Numerele vin din JSON-ul salvat, deci din ce au extras expresiile regulate.
LIST_CVS = """
SELECT c.source, c.name, c.data->'emails'->>0,
       jsonb_array_length(c.data->'experience'), jsonb_array_length(c.data->'skills'),
       (SELECT count(*) FROM cv_chunks k WHERE k.cv_id = c.id), c.indexed_at,
       c.data->'experience'->0->>'title'
FROM cvs c
ORDER BY c.indexed_at DESC, c.id DESC
"""
SELECT_DATA = "SELECT data FROM cvs WHERE source = %s"


class StoreError(Exception):
    """Eroare cu un mesaj care poate fi arătat utilizatorului (baza de date oprită etc.)."""


@dataclass
class Hit:
    source: str
    name: str
    kind: str
    content: str
    score: float  # asemănarea cosinus: 1 = același sens, 0 = fără legătură
    more: list[tuple[str, str]] = field(default_factory=list)  # următoarele fragmente potrivite: (fel, text)


@dataclass
class StoredCV:
    """Un CV din baza de date, așa cum apare în lista din interfață."""

    source: str
    name: str
    email: str
    jobs: int
    skills: int
    chunks: int
    indexed_at: Any  # datetime cu fus orar
    role: str = ""  # funcția din primul loc de muncă (de obicei cel curent)


# --------------------------------------------------------------------------- #
# Conexiunea
# --------------------------------------------------------------------------- #
def read_env(path: Path | None = None) -> dict[str, str]:
    """Citește perechile ``CHEIE=valoare`` din ``.env`` (același fișier pe care îl folosește Docker)."""
    path = path or ROOT / ".env"
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def db_url(env: dict[str, str] | None = None) -> str:
    """Adresa bazei de date: ``CVPARSER_DB_URL`` sau cea construită din valorile ``POSTGRES_*``."""
    from urllib.parse import quote

    env = {**read_env(), **os.environ} if env is None else env
    if env.get("CVPARSER_DB_URL"):
        return env["CVPARSER_DB_URL"]
    user = quote(env.get("POSTGRES_USER", "cvparser"), safe="")
    password = quote(env.get("POSTGRES_PASSWORD", ""), safe="")
    port = env.get("POSTGRES_PORT", "5433")
    return f"postgresql://{user}:{password}@127.0.0.1:{port}/ai"


def connect() -> Any:
    try:
        import psycopg
    except ImportError as exc:
        raise StoreError(f"Lipsește biblioteca „{exc.name}”. Rulați: pip install -r requirements.txt") from exc
    try:
        return psycopg.connect(db_url(), connect_timeout=5)
    except psycopg.OperationalError as exc:
        raise StoreError(
            "Nu mă pot conecta la baza de date. Porniți-o cu: docker compose up -d\n"
            f"  ({str(exc).strip().splitlines()[0]})"
        ) from exc


# --------------------------------------------------------------------------- #
# Fragmente și vectori
# --------------------------------------------------------------------------- #
def _join(*parts: str) -> str:
    return "\n".join(p.strip() for p in parts if p and p.strip())


def chunks(result: Result) -> list[tuple[str, str]]:
    """Împarte datele extrase în fragmente ``(fel, text)``; fiecare primește vectorul lui."""
    data = result.data
    out: list[tuple[str, str]] = []
    if data.summary:
        out.append(("rezumat", data.summary))
    for job in data.experience:
        head = " - ".join(p for p in (job.title, job.organisation, job.period) if p)
        out.append(("experiență", _join(head, job.details)))
    for study in data.education:
        head = " - ".join(p for p in (study.title, study.institution, study.period) if p)
        out.append(("educație", _join(head, study.level, study.details)))
    if data.skills:
        out.append(("competențe", ", ".join(data.skills)))
    if data.languages:
        out.append(("limbi", ", ".join(f"{l.language} ({l.level})" if l.level else l.language for l in data.languages)))
    if data.certifications:
        out.append(("certificări", "\n".join(data.certifications)))
    out = [(kind, text[:CHUNK_LIMIT]) for kind, text in out if text.strip()]
    if not out and result.text.strip():  # nicio secțiune recunoscută: măcar începutul textului
        out.append(("text", result.text.strip()[:CHUNK_LIMIT]))
    return out


def embed(texts: list[str], llm: Any = None, model: str = EMBED_MODEL) -> list[list[float]]:
    """Cere modelului câte un vector pentru fiecare text."""
    if not texts:
        return []
    if llm is None:
        try:
            import ollama
        except ImportError as exc:
            raise ChatError(f"Lipsește biblioteca „{exc.name}”. Rulați: pip install -r requirements.txt") from exc
        llm = ollama.Client()
    try:
        vectors = [list(v) for v in llm.embed(model=model, input=texts).embeddings]
    except Exception as exc:
        raise _friendly(exc, model) from exc
    for vector in vectors:
        if len(vector) != DIMENSIONS:
            raise ChatError(
                f"Modelul „{model}” dă vectori de {len(vector)} numere, iar baza de date așteaptă {DIMENSIONS}. "
                "Folosiți bge-m3 sau schimbați dimensiunea în db/init/01_schema.sql."
            )
    return vectors


def vector_literal(vector: list[float]) -> str:
    """Scrie vectorul ca text ``[0.1,0.2,…]``, forma pe care o citește tipul ``vector`` din pgvector."""
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


def text_hash(text: str, model: str = EMBED_MODEL) -> str:
    """Amprenta textului și a modelului: dacă se schimbă oricare, CV-ul este indexat din nou."""
    return hashlib.sha256(f"{model}\n{text}".encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Indexare și căutare
# --------------------------------------------------------------------------- #
def index_result(
    result: Result, conn: Any, llm: Any = None, model: str = EMBED_MODEL, source: str | None = None
) -> int | None:
    """Salvează un CV analizat. Întoarce numărul de fragmente sau ``None`` dacă era deja la zi.

    CV-ul este recunoscut după ``source`` (implicit calea completă a fișierului).
    """
    source = source or str(Path(result.source).resolve())
    digest = text_hash(result.text, model)
    row = conn.execute(SELECT_CV, (source,)).fetchone()
    if row and row[1] == digest:
        return None
    parts = chunks(result)
    vectors = embed([text for _kind, text in parts], llm, model)  # înainte de a șterge ceva
    if row:
        conn.execute(DELETE_CV, (row[0],))  # fragmentele vechi dispar prin ON DELETE CASCADE
    cv_id = conn.execute(INSERT_CV, (source, result.data.name, digest, to_json(result.data))).fetchone()[0]
    for (kind, text), vector in zip(parts, vectors):
        conn.execute(INSERT_CHUNK, (cv_id, kind, text, vector_literal(vector)))
    conn.commit()
    return len(parts)


def index_files(paths: list[str], conn: Any = None, llm: Any = None, model: str = EMBED_MODEL) -> list[tuple[str, str]]:
    """Analizează și salvează fișierele. Întoarce perechi ``(fișier, ce s-a întâmplat)``."""
    own = conn is None
    conn = connect() if own else conn
    report: list[tuple[str, str]] = []
    try:
        for path in paths:
            try:
                result = parse_file(path)
            except ReaderError as exc:
                report.append((path, f"eroare: {exc}"))
                continue
            count = index_result(result, conn, llm, model)
            report.append((path, "neschimbat" if count is None else f"indexat, {count} fragmente"))
    finally:
        if own:
            conn.close()
    return report


def save_result(result: Result, conn: Any = None, llm: Any = None, model: str = EMBED_MODEL) -> int | None:
    """Salvează un CV deja analizat (interfața grafică îl are în memorie). Întoarce ca ``index_result``."""
    own = conn is None
    conn = connect() if own else conn
    try:
        return index_result(result, conn, llm, model)
    finally:
        if own:
            conn.close()


def list_cvs(conn: Any = None) -> list[StoredCV]:
    """Toate CV-urile din baza de date, cele mai noi primele."""
    own = conn is None
    conn = connect() if own else conn
    try:
        rows = conn.execute(LIST_CVS).fetchall()
    finally:
        if own:
            conn.close()
    return [StoredCV(source, name, email or "", jobs or 0, skills or 0, chunks, at, role or "")
            for source, name, email, jobs, skills, chunks, at, role in rows]


def find_cvs(names: list[str], rows: list[StoredCV]) -> tuple[list[StoredCV], list[str]]:
    """Caută în ``rows`` CV-urile numite. Întoarce CV-urile găsite și numele nerezolvate.

    Un nume se potrivește dacă toate cuvintele lui apar în numele din CV sau în numele fișierului,
    fără a ține cont de majuscule, diacritice și ordine („maria ionescu” găsește „Ionescu Maria-Alexandra”).
    Un nume care se potrivește cu mai multe CV-uri nu este ghicit: apare la nerezolvate, cu variantele.
    Mesajele sunt în engleză, fiindcă le citește modelul.
    """
    found: list[StoredCV] = []
    problems: list[str] = []
    for name in names:
        words = fold(name).replace(",", " ").split()
        if not words:
            continue
        matches = [cv for cv in rows if all(w in fold(f"{cv.name} {Path(cv.source).name}") for w in words)]
        exact = [cv for cv in matches if fold(cv.name) == fold(name).strip()]
        matches = exact or matches
        if len(matches) == 1:
            if matches[0] not in found:
                found.append(matches[0])
        elif matches:
            options = ", ".join(f"{cv.name} ({Path(cv.source).name})" for cv in matches)
            problems.append(f"'{name}' matches several saved CVs: {options}. Use the full name or the file name.")
        else:
            problems.append(f"No saved CV is named '{name}'.")
    return found, problems


def data_from_dict(data: dict) -> CVData:
    """Reface ``CVData`` din JSON-ul salvat în coloana ``data``."""
    data = dict(data)
    nested = {"links": Link, "education": Education, "experience": Experience, "languages": Language}
    for key, cls in nested.items():
        data[key] = [cls(**item) for item in data.get(key, [])]
    return CVData(**data)


def _values(value: Any) -> list[str]:
    """Toate textele dintr-o structură JSON, fără numele câmpurilor."""
    if isinstance(value, dict):
        return [text for item in value.values() for text in _values(item)]
    if isinstance(value, list):
        return [text for item in value for text in _values(item)]
    return [value] if isinstance(value, str) and value else []


def load_result(source: str, conn: Any = None) -> Result | None:
    """CV-ul salvat, ca ``Result``, fără a mai citi fișierul.

    Textul este format din valorile extrase, câte una pe rând. Numele câmpurilor („skills”, „title”)
    lipsesc, ca să nu fie găsite drept cuvinte ale CV-ului.
    """
    own = conn is None
    conn = connect() if own else conn
    try:
        row = conn.execute(SELECT_DATA, (source,)).fetchone()
    finally:
        if own:
            conn.close()
    if row is None:
        return None
    data = data_from_dict(row[0])
    return Result(source=source, text="\n".join(_values(row[0])), data=data, spans=[], sections=[])


def search(
    query: str, limit: int = 5, conn: Any = None, llm: Any = None, model: str = EMBED_MODEL, per_cv: int = 1
) -> list[Hit]:
    """Cele mai potrivite CV-uri pentru ``query``, fiecare cu fragmentul lui cel mai apropiat.

    Cu ``per_cv`` mai mare de 1, următoarele fragmente potrivite ale aceluiași CV ajung în ``Hit.more``.
    """
    vector = vector_literal(embed([query], llm, model)[0])
    own = conn is None
    conn = connect() if own else conn
    try:
        rows = conn.execute(NEAREST, (vector, vector, limit * OVERSAMPLE)).fetchall()
    finally:
        if own:
            conn.close()
    hits: dict[str, Hit] = {}
    for source, name, kind, content, distance in rows:  # deja ordonate după distanță
        if source not in hits:
            hits[source] = Hit(source, name, kind, content, 1.0 - float(distance))
        elif len(hits[source].more) < per_cv - 1:
            hits[source].more.append((kind, content))
    return list(hits.values())[:limit]


# --------------------------------------------------------------------------- #
# Linia de comandă
# --------------------------------------------------------------------------- #
def to_text(hits: list[Hit]) -> str:
    if not hits:
        return "Niciun CV în baza de date. Indexați mai întâi: python main.py --index FIȘIER…"
    lines: list[str] = []
    for i, hit in enumerate(hits, 1):
        excerpt = " ".join(hit.content.split())
        if len(excerpt) > 160:
            excerpt = excerpt[:159].rstrip() + "…"
        lines += [
            f"{i}. {hit.name or '(fără nume)'}  [{hit.score:.2f}]  {Path(hit.source).name}",
            f"   {hit.kind}: {excerpt}",
        ]
    return "\n".join(lines)


def run_index_cli(paths: list[str]) -> int:
    """``main.py --index``."""
    try:
        report = index_files(paths)
    except (StoreError, ChatError) as exc:
        print(f"Eroare: {exc}", file=sys.stderr)
        return 1
    for path, status in report:
        print(f"{Path(path).name}: {status}")
    return 1 if all(status.startswith("eroare") for _path, status in report) else 0


def run_search_cli(query: str, limit: int = 5) -> int:
    """``main.py --search``."""
    try:
        hits = search(query, limit)
    except (StoreError, ChatError) as exc:
        print(f"Eroare: {exc}", file=sys.stderr)
        return 1
    print(to_text(hits))
    return 0
