"""Server MCP (Model Context Protocol) pentru CV Parser.

Expune parserul ca unelte pe care le poate apela un model de limbaj. Serverul
ține în memorie un singur CV, cel încărcat cu ``load_cv``; celelalte unelte
citesc din el.

    python -m cvparser.mcp_server      # pornește serverul pe stdin/stdout
    python main.py --mcp               # la fel

Funcțiile de mai jos sunt funcții Python obișnuite, deci pot fi testate și
fără protocolul MCP. Descrierile uneltelor sunt în engleză, fiindcă le citește
modelul, iar modelele mici le urmează mai bine așa.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from mcp.server.mcpserver import MCPServer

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


def main() -> None:
    mcp.run()  # transport stdio


if __name__ == "__main__":
    main()
