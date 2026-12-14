"""Server MCP (Model Context Protocol) pentru CV Parser.

Expune parserul ca unelte pe care le poate apela un model de limbaj. Serverul
ține în memorie un singur CV, cel încărcat cu ``load_cv``; uneltele ``get_cv_*`` și
``search_cv_text`` citesc din el. Uneltele ``*_saved_cv*`` citesc din baza de date cu
toate CV-urile salvate (Postgres + pgvector, vezi ``store.py``).

    python -m cvparser.mcp_server      # pornește serverul pe stdin/stdout
    python main.py --mcp               # la fel

Funcțiile de mai jos sunt funcții Python obișnuite, deci pot fi testate și
fără protocolul MCP. Descrierile uneltelor sunt în engleză, fiindcă le citește
modelul, iar modelele mici le urmează mai bine așa.
"""

from __future__ import annotations

import functools
import json
import re
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import store
from .chat import ChatError
from .export import to_text
from .extractor import Result, fold, parse_file
from .readers import ReaderError
from .timeline import build_timeline, to_dict as timeline_dict

SECTIONS = ("contact", "summary", "experience", "education", "languages", "skills", "certifications")
MAX_TEXT = 6000  # caractere din textul brut trimise modelului
MAX_HITS = 10  # rânduri întoarse de căutare
# Mesajele de mai jos sunt citite de model, de aceea sunt în engleză.
NO_CV = "Error: no CV loaded. Call load_cv with the file path first."
# Modelele mici cer uneori un câmp („phones”) sau un sinonim („jobs”) în locul secțiunii.
ALIASES = {
    "name": "contact", "email": "contact", "emails": "contact", "phone": "contact", "phones": "contact",
    "address": "contact", "birth_date": "contact", "links": "contact", "personal": "contact",
    "profile": "summary", "about": "summary",
    "work": "experience", "jobs": "experience", "job": "experience", "employment": "experience",
    "work_experience": "experience", "experienta": "experience",
    "studies": "education", "study": "education", "studii": "education", "educatie": "education",
    "language": "languages", "limbi": "languages",
    "skill": "skills", "technologies": "skills", "competente": "skills", "programming_languages": "skills",
    "certification": "certifications", "certificates": "certifications", "certificari": "certifications",
}

mcp = MCPServer(
    "cvparser",
    instructions=(
        "Tools for reading a CV / resume (pdf, docx, html, txt). Load the file with load_cv, "
        "then answer with get_cv_overview, get_cv_section, get_cv_timeline and search_cv_text."
    ),
)

_current: Result | None = None


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


@mcp.tool()
def load_cv(path: str) -> str:
    """Load and parse a CV / resume file (pdf, docx, html, txt). Returns a summary of the extracted data.

    Args:
        path: path of the CV file.
    """
    global _current
    try:
        _current = parse_file(Path(path).expanduser())
    except ReaderError as exc:
        return f"Error: {exc}"
    return f"CV loaded: {Path(path).name}\n\n{to_text(_current.data)}"


@mcp.tool()
def get_cv_overview() -> str:
    """Return an overview of the loaded CV: name, contact and how many entries each section has."""
    if _current is None:
        return NO_CV
    d = _current.data
    return _json(
        {
            "file": Path(_current.source).name,
            "name": d.name,
            "emails": d.emails,
            "phones": d.phones,
            "has_summary": bool(d.summary),
            "experience_entries": len(d.experience),
            "education_entries": len(d.education),
            "languages": len(d.languages),
            "skills": len(d.skills),
            "certifications": len(d.certifications),
        }
    )


@mcp.tool()
def get_cv_section(section: str) -> str:
    """Return one section of the loaded CV as JSON.

    Args:
        section: one of: contact (name, e-mail, phone, address, birth date, links),
            summary (profile text), experience (jobs, employers, periods), education (studies, degrees),
            languages (spoken foreign languages only, with levels),
            skills (programming languages, technologies, tools), certifications.
    """
    if _current is None:
        return NO_CV
    key = fold(section).strip().replace(" ", "_")
    key = ALIASES.get(key, key)
    if key not in SECTIONS:
        return f"Error: unknown section '{section}'. Valid sections: {', '.join(SECTIONS)}."
    data = asdict(_current.data)
    if key == "contact":
        value = {k: data[k] for k in ("name", "birth_date", "address", "emails", "phones", "links")}
    else:
        value = data[key]
    if not value:
        return f"The CV has no '{key}' section (or it could not be extracted). Try search_cv_text."
    return _json(value)


@mcp.tool()
def search_cv_text(query: str) -> str:
    """Search the full text of the loaded CV for a word and return the lines that contain it.

    Use it to check whether something specific is mentioned (a technology, a company, a city).
    Case and diacritics are ignored.

    Args:
        query: one word or a short phrase, exactly as it would be written in the CV.
    """
    if _current is None:
        return NO_CV
    needle = fold(query).strip()
    if not needle:
        return "Error: empty query."
    lines = [line.strip() for line in _current.text.split("\n")]
    hits = [i for i, line in enumerate(lines) if needle in fold(line)]
    if not hits:
        # Niciun rând nu conține toată expresia: se caută rândurile care conțin toate cuvintele.
        words = needle.split()
        hits = [i for i, line in enumerate(lines) if all(w in fold(line) for w in words)] if len(words) > 1 else []
    if not hits:
        return (
            f"No line of the CV contains '{query}'. If you searched for a general word, "
            f"call get_cv_section instead ({', '.join(SECTIONS)})."
        )
    out = []
    for i in hits[:MAX_HITS]:
        following = lines[i + 1] if i + 1 < len(lines) and i + 1 not in hits else ""
        out.append(f"- {lines[i]}" + (f"\n  {following}" if following else ""))
    more = f"\n({len(hits) - MAX_HITS} more)" if len(hits) > MAX_HITS else ""
    return f"{len(hits)} lines contain '{query}':\n" + "\n".join(out) + more


@mcp.tool()
def get_cv_timeline() -> str:
    """Return the career timeline of the loaded CV: total work experience (computed from the job periods,
    overlapping months counted once), each job and study with its duration, gaps longer than 6 months
    and overlapping jobs.

    Use it for questions like "how many years of experience?", "how long did they work at X?",
    "are there gaps in the career?".
    """
    if _current is None:
        return NO_CV
    return _json(timeline_dict(build_timeline(_current.data)))


@mcp.tool()
def get_cv_text() -> str:
    """Return the full text of the loaded CV as read from the file (truncated when very long)."""
    if _current is None:
        return NO_CV
    text = _current.text
    if len(text) > MAX_TEXT:
        return text[:MAX_TEXT] + f"\n… (truncated, {len(text)} characters in total)"
    return text


# --------------------------------------------------------------------------- #
# Baza de date cu CV-urile salvate
# --------------------------------------------------------------------------- #
MAX_FRAGMENT = 300  # caractere dintr-un fragment găsit de căutarea semantică
FRAGMENTS_PER_CV = 3
# Asemănarea cosinus dată de bge-m3 este înghesuită: și un CV fără legătură cu întrebarea are 0,40-0,48.
# Un CV este păstrat dacă are toate cuvintele întrebării; dacă are doar o parte, trebuie să fie la cel
# mult două margini de primul rezultat; găsit doar după sens, trebuie să treacă de prag și să fie la o margine.
# Valorile sunt alese pe CV-urile de exemplu; alt model de vectori cere alte valori.
MIN_SCORE = 0.50
SCORE_MARGIN = 0.08
MAX_LISTED = 60  # CV-uri din listă trimise modelului
COMPARE_BUDGET = 5400  # caractere de fapte pentru toți candidații unei comparații (încap în num_ctx)
NO_SAVED = "The database has no saved CVs yet."
# Numele dintr-o comparație, despărțite prin virgulă, „și”, „and”, „vs” sau „cu”.
NAME_SPLIT = re.compile(r"\s*(?:[,;&]|\b(?:and|și|si|vs\.?|versus|cu|with)\b)\s*", re.IGNORECASE)


def _db_tool(func):
    """Baza de date oprită sau modelul de vectori lipsă ajung la model ca text, nu ca excepție."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (store.StoreError, ChatError) as exc:
            return f"Error: {exc}"

    return wrapper


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _person(cv) -> str:
    return f"{cv.name or '(no name)'} ({Path(cv.source).name})"


@mcp.tool()
@_db_tool
def search_saved_cvs(query: str, limit: int = 5) -> str:
    """Semantic search over all saved CVs in the database: finds the people whose CV best matches a topic.

    Use it to find people by skills, technologies, job, experience or education, for example
    "who knows Python and SQL?" -> query "Python SQL", "find a data analyst" -> query "data analyst".
    Returns only the CVs that match, best first, each with the fragments that matched.

    Args:
        query: what to look for, as a short phrase (skills, a job title, a field).
        limit: how many CVs to return (default 5).
    """
    from .compare import keyword_hits, keywords

    if not query.strip():
        return "Error: empty query."
    limit = max(1, min(int(limit), 10))
    with closing(store.connect()) as conn:
        hits = store.search(query, limit, conn=conn, per_cv=FRAGMENTS_PER_CV)
        if not hits:
            return NO_SAVED
        # Căutarea după sens dă doar o ordine. Rămân CV-urile în care apar cuvintele întrebării
        # și cele destul de apropiate ca sens (de exemplu întrebare în română, CV în engleză).
        wanted = keywords(query)
        kept: list[tuple[store.Hit, list[str]]] = []
        for hit in hits:
            saved = store.load_result(hit.source, conn) if wanted else None
            found = keyword_hits(saved.text, wanted) if saved else []
            gap = hits[0].score - hit.score
            if (
                (found and len(found) == len(wanted))
                or (found and gap <= 2 * SCORE_MARGIN)
                or (hit.score >= MIN_SCORE and gap <= SCORE_MARGIN)
            ):
                kept.append((hit, found))
    if not kept:
        return (
            f"No saved CV clearly matches '{query}'. The closest one is {_person(hits[0])} "
            f"(relevance {hits[0].score:.2f}), which is probably not a match."
        )
    out = [f"{len(kept)} saved CVs match '{query}', best first:"]
    for i, (hit, found) in enumerate(kept, 1):
        out.append(f"{i}. {_person(hit)}, relevance {hit.score:.2f}")
        if wanted:
            out.append(f"   query words written in this CV: {', '.join(found) or 'none (similar in meaning only)'}")
        for kind, content in [(hit.kind, hit.content), *hit.more]:
            out.append(f"   - {kind}: {_clip(content, MAX_FRAGMENT)}")
    if len(kept) < len(hits):
        out.append(f"The other {len(hits) - len(kept)} CVs checked do not match and are not shown.")
    return "\n".join(out)


@mcp.tool()
@_db_tool
def list_saved_cvs() -> str:
    """List every CV saved in the database: the person's name, the file and their most recent job title."""
    rows = store.list_cvs()
    if not rows:
        return NO_SAVED
    lines = [f"- {_person(cv)}" + (f": {cv.role}" if cv.role else "") for cv in rows[:MAX_LISTED]]
    more = f"\n({len(rows) - MAX_LISTED} more)" if len(rows) > MAX_LISTED else ""
    return f"{len(rows)} saved CVs:\n" + "\n".join(lines) + more


@mcp.tool()
@_db_tool
def get_saved_cv(name: str) -> str:
    """Return everything extracted from the CV of one person saved in the database: total work experience,
    jobs, education, spoken languages, skills, certifications.

    Use it for a question about one named person, for example "what did Maria Ionescu study?".

    Args:
        name: the person's name (or the CV file name), as shown by list_saved_cvs.
    """
    from .compare import facts, make_candidates

    with closing(store.connect()) as conn:
        found, problems = store.find_cvs([name], store.list_cvs(conn))
        if not found:
            return "Error: " + (" ".join(problems) or "empty name.") + " Call list_saved_cvs to see the names."
        saved = store.load_result(found[0].source, conn)
    (candidate,) = make_candidates([saved])
    contact = ", ".join([*saved.data.emails, *saved.data.phones]) or "none listed"
    return f"File: {Path(saved.source).name}\nContact: {contact}\n{facts(candidate, MAX_TEXT)}"


@mcp.tool()
@_db_tool
def compare_saved_cvs(names: str = "", criteria: str = "") -> str:
    """Compare 2 to 6 people whose CVs are saved in the database. Returns, for each person, the facts
    already computed (total work experience, highest degree, counts) and where they are better or weaker
    than the others. Do not recompute the numbers: copy them.

    Args:
        names: the people to compare, separated by commas, for example "Elena Rusu, Andrei Popescu".
            Leave it empty to compare the people who best match the criteria.
        criteria: the job or requirement to judge them for, for example "Python developer". May be empty.
    """
    from .compare import MAX_CVS, MIN_CVS, facts, make_candidates, standing

    wanted = [n for n in NAME_SPLIT.split(names) if n.strip()]
    notes: list[str] = []
    with closing(store.connect()) as conn:
        found, problems = store.find_cvs(wanted, store.list_cvs(conn))
        sources = [cv.source for cv in found]
        if len(sources) < MIN_CVS and criteria.strip():
            # Prea puține nume recunoscute: se compară cele mai potrivite CV-uri pentru cerință.
            for hit in store.search(criteria, 3, conn=conn):
                if hit.source not in sources:
                    sources.append(hit.source)
            notes.append(f"Compared the saved CVs that best match '{criteria}'.")
        if len(sources) < MIN_CVS:
            return (
                "Error: " + " ".join(problems + [f"A comparison needs at least {MIN_CVS} people."])
                + " Give their names separated by commas, or set criteria. Call list_saved_cvs to see the names."
            )
        results = [r for r in (store.load_result(s, conn) for s in sources[:MAX_CVS]) if r is not None]
    candidates = make_candidates(results, criteria)
    compared = standing(candidates)
    budget = COMPARE_BUDGET // len(candidates)
    blocks = [facts(c, budget, compared[c.id]) for c in candidates]
    return "\n\n".join([*notes, *problems, *blocks])


def main() -> None:
    mcp.run()  # transport stdio


if __name__ == "__main__":
    main()
