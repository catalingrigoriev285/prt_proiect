"""Compararea mai multor CV-uri: statistici calculate din datele extrase și un verdict dat de modelul local.

Cifrele (ani de experiență, nivelul studiilor, numărul de limbi, competențe, pauze, cuvintele din cerință
găsite în CV) sunt calculate aici, din ``CVData`` și din cronologie, fără model. Un model mic greșește
adunări și comparații, de aceea le primește gata făcute.

Modelul Ollama analizează fiecare CV separat (puncte forte, puncte slabe, o notă de la 1 la 10), cu
răspunsul impus de o schemă JSON. Clasamentul urmează notele, iar la note egale decid cifrele. La sfârșit
modelul motivează alegerea primului candidat. Cheile JSON sunt în română, ceea ce îl face să și scrie
în română.

Modulul nu depinde de Qt; este folosit de pagina „Comparare” și de ``main.py --compare``.
"""

from __future__ import annotations

import json
import re
import string
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import patterns as P
from .chat import MODEL, OPTIONS, ChatError, _friendly
from .extractor import Result, fold, parse_file
from .readers import ReaderError
from .timeline import Timeline, build_timeline, format_months, parse_period

MIN_CVS = 2
MAX_CVS = 6
FACTS_BUDGET = 6000  # caractere de fapte trimise modelului pentru un CV (încap în num_ctx cu tot cu răspuns)
MAX_POINTS = 3  # puncte forte / slabe pentru un candidat

# Nivelurile de studii, de la cel mai înalt la cel mai jos, așa cum le numește extractorul.
_LEVELS = list(P.DEGREE_LEVELS.values())  # Doctorat, Master, Licență, Liceu
DEGREE_RANK = {name: len(_LEVELS) - i for i, name in enumerate(_LEVELS)}
_DEGREE_EN = {"Doctorat": "PhD", "Master": "Master's degree", "Licență": "Bachelor's degree", "Liceu": "High school"}

# Indicatorii din tabel: (cheie, etichetă, sens). Sens: 1 = mai mare e mai bine, -1 = mai mic e mai bine,
# 0 = doar informativ (nu se evidențiază nimeni).
METRICS = (
    ("match", "Cuvinte din cerință găsite în CV", 1),
    ("experience_months", "Experiență totală", 1),
    ("jobs", "Locuri de muncă", 0),
    ("degree", "Cel mai înalt nivel de studii", 1),
    ("languages", "Limbi străine", 1),
    ("skills", "Competențe", 1),
    ("certifications", "Certificări", 1),
    ("gaps", "Pauze în carieră (peste 6 luni)", -1),
    ("fields", "Valori extrase din CV", 0),
)


# --------------------------------------------------------------------------- #
# Candidați și statistici
# --------------------------------------------------------------------------- #
@dataclass
class Candidate:
    id: str  # „A”, „B”…
    result: Result
    timeline: Timeline
    stats: dict[str, int | None]
    label: str = ""  # numele sub care îl vede modelul; diferit pentru fiecare candidat
    wanted: list[str] = field(default_factory=list)  # cuvintele din cerință
    hits: list[str] = field(default_factory=list)  # cele găsite în textul CV-ului
    score: int | None = None  # nota dată de model (1-10), după analiza CV-ului

    @property
    def file(self) -> str:
        return Path(self.result.source).name

    @property
    def name(self) -> str:
        return self.result.data.name or Path(self.result.source).stem

    @property
    def role(self) -> str:
        """Primul post din CV (de obicei cel curent)."""
        jobs = self.result.data.experience
        return " · ".join(v for v in (jobs[0].title, jobs[0].organisation) if v) if jobs else ""


@dataclass
class Verdict:
    winner: str  # id-ul candidatului
    ranking: list[str]  # id-urile, de la cel mai bun
    summary: str
    strengths: dict[str, list[str]] = field(default_factory=dict)
    weaknesses: dict[str, list[str]] = field(default_factory=dict)


# Cuvinte din cerință care nu spun nimic despre candidat.
_STOP = set(
    "a an and as at for in of on or the to with who we need needs looking job role position experience years year "
    "un o si sau de la cu in pe din pentru care ce este are avem cautam post postul rol experienta ani an".split()
)
_WORD = re.compile(r"[^\s,;:/()\[\]\"'„”!?]+")


def keywords(criteria: str) -> list[str]:
    """Cuvintele căutate în CV-uri: cerința fără cuvinte de legătură, fără diacritice și majuscule."""
    out: list[str] = []
    for word in _WORD.findall(fold(criteria)):
        word = word.rstrip(".")  # „.NET” își păstrează punctul de la început
        if len(word) >= 2 and word not in _STOP and not word.isdigit() and word not in out:
            out.append(word)
    return out


def keyword_hits(text: str, words: list[str]) -> list[str]:
    """Cuvintele din cerință care apar în CV ca atare: „Java” nu se potrivește în „JavaScript”, nici „C” în „C++”."""
    folded = fold(text)
    return [w for w in words if re.search(r"(?<![\w+#.])" + re.escape(w) + r"(?![\w+#])", folded)]


def build_stats(result: Result, timeline: Timeline, wanted: list[str] | None = None) -> dict[str, int | None]:
    """Cifrele unui CV. ``None`` înseamnă „nu se poate afla din CV”, nu zero."""
    data = result.data
    return {
        "match": len(keyword_hits(result.text, wanted)) if wanted else None,
        # fără nicio perioadă de lucru completă, durata este necunoscută, nu zero
        "experience_months": timeline.total_experience if timeline.jobs else None,
        "jobs": len(data.experience),
        "degree": max((DEGREE_RANK.get(e.level, 0) for e in data.education), default=0) or None,
        "languages": len(data.languages),
        "skills": len(data.skills),
        "certifications": len(data.certifications),
        "gaps": len(timeline.gaps) if timeline.bars else None,
        "fields": result.field_count,
    }


def make_candidates(results: list[Result], criteria: str = "") -> list[Candidate]:
    """``criteria`` (opțional) este postul sau cerința: cuvintele ei sunt căutate în fiecare CV."""
    wanted = keywords(criteria)
    out = []
    for letter, result in zip(string.ascii_uppercase, results):
        timeline = build_timeline(result.data)
        candidate = Candidate(letter, result, timeline, build_stats(result, timeline, wanted))
        candidate.wanted, candidate.hits = wanted, keyword_hits(result.text, wanted)
        out.append(candidate)
    # Două CV-uri cu același nume primesc și numele fișierului (și litera, dacă nici acesta nu le deosebește).
    for c in out:
        c.label = c.name
        if sum(o.name == c.name for o in out) > 1:
            same_file = sum(o.name == c.name and o.file == c.file for o in out) > 1
            c.label = f"{c.name} ({c.file}, {c.id})" if same_file else f"{c.name} ({c.file})"
    return out


def load(paths: list[str], criteria: str = "") -> tuple[list[Candidate], list[str]]:
    """Analizează fișierele. Întoarce candidații și mesajele pentru fișierele care nu au putut fi citite."""
    results, errors = [], []
    for path in paths[:MAX_CVS]:
        try:
            results.append(parse_file(path))
        except ReaderError as exc:
            errors.append(f"{Path(path).name}: {exc}")
    return make_candidates(results, criteria), errors


def stat_text(key: str, value: int | None) -> str:
    """Valoarea unui indicator, așa cum apare în tabel."""
    if value is None:
        return "necunoscută" if key == "experience_months" else "—"
    if key == "experience_months":
        return format_months(value)
    if key == "degree":
        return next(name for name, rank in DEGREE_RANK.items() if rank == value)
    return str(value)


def cell(c: Candidate, key: str) -> str:
    """Celula din tabel a unui candidat; la potrivirea cu cerința apar și cuvintele găsite."""
    if key == "match" and c.wanted:
        return f"{len(c.hits)} din {len(c.wanted)}" + (f" ({', '.join(c.hits)})" if c.hits else "")
    return stat_text(key, c.stats[key])


def shown_metrics(candidates: list[Candidate]) -> list[tuple[str, str, int]]:
    """Indicatorii care au o valoare la cel puțin un candidat (potrivirea apare doar când există o cerință)."""
    return [m for m in METRICS if any(c.stats[m[0]] is not None for c in candidates)]


def leaders(candidates: list[Candidate], worst: bool = False) -> dict[str, set[str]]:
    """Pentru fiecare indicator, id-urile candidaților cu cea mai bună valoare (sau cea mai slabă, cu ``worst``).

    Nimeni nu este evidențiat când indicatorul e doar informativ, când valorile cunoscute sunt egale
    sau când un singur candidat are o valoare cunoscută (nu există cu cine să fie comparat).
    """
    out: dict[str, set[str]] = {}
    for key, _label, direction in METRICS:
        known = {c.id: c.stats[key] for c in candidates if c.stats[key] is not None}
        if not direction or len(set(known.values())) < 2:
            out[key] = set()
            continue
        pick = max if (direction > 0) != worst else min
        value = pick(known.values())
        out[key] = {cid for cid, v in known.items() if v == value}
    return out


# --------------------------------------------------------------------------- #
# Faptele trimise modelului (în engleză: modelele mici le urmează mai bine așa)
# --------------------------------------------------------------------------- #
def _stat_en(key: str, value: int | None) -> str:
    if value is None:
        return "unknown"
    if key == "experience_months":
        return format_months(value)  # în română, ca modelul să o copieze, nu să o traducă
    if key == "degree":
        return _DEGREE_EN[stat_text(key, value)]
    return str(value)


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + "…"


_STAT_EN = {
    "match": "requirement keywords found in the CV",
    "experience_months": "total work experience",
    "degree": "level of education",
    "languages": "number of spoken languages",
    "skills": "number of listed skills",
    "certifications": "number of certifications",
    "gaps": "career gaps longer than 6 months",
}


def standing(candidates: list[Candidate]) -> dict[str, tuple[list[str], list[str]]]:
    """Cum stă fiecare candidat față de ceilalți: (indicatorii la care e primul, cei la care e ultimul).

    Comparația este făcută aici, din cifre; modelul o primește gata făcută, cu valorile alăturate.
    """
    best, worst = leaders(candidates), leaders(candidates, worst=True)
    out = {}
    for c in candidates:
        top, bottom = [], []
        for key, name in _STAT_EN.items():
            own = _stat_en(key, c.stats[key])
            if c.id in best[key] and key != "gaps":
                top.append(f"{name} ({own})")
            if c.id in worst[key]:
                leader = next(o for o in candidates if o.id in best[key])
                bottom.append(f"{name} ({own}; {leader.label} has {_stat_en(key, leader.stats[key])})")
        out[c.id] = (top, bottom)
    return out


def _compared(c: Candidate, compared: tuple[list[str], list[str]] | None) -> list[str]:
    if compared is None:
        return []
    top, bottom = compared
    return [
        "Better than the other candidates at: " + ("; ".join(top) or "nothing"),
        "Weaker than the other candidates at: " + ("; ".join(bottom) or "nothing"),
    ]


def _match_lines(c: Candidate, prefix: str = "") -> list[str]:
    if not c.wanted:
        return []
    missing = [w for w in c.wanted if w not in c.hits]
    return [
        f"{prefix}Requirement keywords found in the CV ({len(c.hits)} of {len(c.wanted)}): {', '.join(c.hits) or 'none'}",
        f"{prefix}Requirement keywords NOT in the CV: {', '.join(missing) or 'none'}",
    ]


def _facts(c: Candidate, detail: int, compared=None) -> str:
    data, stats = c.result.data, c.stats
    lines = [
        f"Candidate: {c.label}",
        "Total work experience: " + _stat_en("experience_months", stats["experience_months"]),
        "Highest degree: " + _stat_en("degree", stats["degree"]),
        *_match_lines(c),
        *_compared(c, compared),
    ]
    if stats["gaps"]:
        lines.append(f"Career gaps longer than 6 months: {stats['gaps']}")
    if data.summary and detail:
        lines.append("Profile: " + _clip(data.summary, detail))
    lines.append(f"Jobs ({len(data.experience)}):" if data.experience else "Jobs: none listed")
    for job in data.experience:
        interval = parse_period(job.period)
        length = f", {format_months(interval.months)}" if interval and not interval.point else ""
        head = " at ".join(v for v in (job.title, job.organisation) if v) or "(untitled)"
        lines.append(f"- {head} ({job.period or 'no dates'}{length})")
        if job.details and detail:
            lines.append("  " + _clip(job.details, detail))
    lines.append(f"Education ({len(data.education)}):" if data.education else "Education: none listed")
    for study in data.education:
        head = " at ".join(v for v in (study.title, study.institution) if v) or "(untitled)"
        lines.append(f"- {head}" + (f" ({study.period})" if study.period else ""))
    languages = ", ".join(f"{l.language} ({l.level})" if l.level else l.language for l in data.languages)
    lines.append(f"Spoken languages ({len(data.languages)}): {languages or 'none listed'}")
    lines.append(f"Skills ({len(data.skills)}): {', '.join(data.skills[:30]) or 'none listed'}")
    certifications = "; ".join(_clip(x, 80) for x in data.certifications[:8])
    lines.append(f"Certifications ({len(data.certifications)}): {certifications or 'none listed'}")
    return "\n".join(lines)


def facts(c: Candidate, budget: int = FACTS_BUDGET, compared=None) -> str:
    """Faptele unui candidat, în cel mult ``budget`` caractere: întâi se scurtează descrierile posturilor."""
    for detail in (400, 200, 90, 0):
        text = _facts(c, detail, compared)
        if len(text) <= budget:
            return text
    return text[: budget - 1].rstrip() + "…"


def brief(c: Candidate, compared=None) -> str:
    """Un candidat pe câteva rânduri, pentru pasul în care modelul motivează alegerea."""
    data, stats = c.result.data, c.stats
    languages = ", ".join(f"{l.language} ({l.level})" if l.level else l.language for l in data.languages)
    lines = [
        f"Candidate: {c.label}",
        f"- Most recent job: {_clip(c.role, 100) or 'unknown'}",
        f"- Total work experience: {_stat_en('experience_months', stats['experience_months'])}",
        f"- Highest degree: {_stat_en('degree', stats['degree'])}",
        f"- Spoken languages ({stats['languages']}): {languages or 'none listed'}",
        f"- Skills ({stats['skills']}): {', '.join(data.skills[:15]) or 'none listed'}",
        f"- Certifications: {stats['certifications']}",
        *_match_lines(c, "- "),
        *([f"- Recruiter's score for the goal: {c.score}/10"] if c.score is not None else []),
        *[f"- {line}" for line in _compared(c, compared)],
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Verdictul modelului
# --------------------------------------------------------------------------- #
# Întâi fiecare CV este analizat singur și primește o notă: modelul mic, dacă vede toate CV-urile deodată,
# atribuie unui candidat competențele altuia. Clasamentul rezultă din note (vezi ``rank``), iar la sfârșit
# modelul motivează alegerea primului candidat.
REVIEW_PROMPT = """You are an experienced recruiter reviewing one candidate's CV.

Goal: {goal}

The facts below were extracted from the CV. The numbers (years of experience, counts) are already
computed and are correct: use them as given.

Write up to {points} strengths ("puncte_forte") and up to {points} weaknesses ("puncte_slabe") of this
candidate for the goal.
- Each one is a single short sentence (at most 20 words) that cites a concrete fact from the CV:
  years of experience, a degree, a skill, a language, a certification, a job.
- Use only the facts below. Never invent a fact and never mention a skill that is not listed.
- A weakness must be something the facts show: an item from the "Weaker than the other candidates at"
  line, a section with "none listed", or a skill the goal needs that the CV does not list.
  If there is no real weakness, return an empty list.
- Every sentence must say something different.
- Write in Romanian.
- "nota" is your score for this candidate for the goal, from 1 (does not fit) to 10 (fits perfectly).
  When the goal is a job, a CV that lacks most of the requirement keywords scores low."""
WHY_PROMPT = """You are an experienced recruiter. You compared several candidates and chose {winner} as the best one.

Goal: {goal}

Write "motivare": 2 short sentences in Romanian that explain why {winner} is the recommended candidate.
- Start with the candidate's name.
- Name the facts that decided it, exactly as given below: the score, the requirement keywords found,
  experience, degree, skills, languages, certifications.
- Use only the facts below. Do not compare numbers yourself and never invent a fact."""
DEFAULT_GOAL = "find the strongest candidate overall (work experience, education, skills, languages)."
GOAL_WITH_CRITERIA = 'find the best candidate for this job or requirement: "{criteria}". Judge by how well the CV fits it.'
RETRY = "Your previous answer was not valid ({problem}). Answer again with valid JSON that follows the schema."
# Repetat după fapte: altfel modelul mic răspunde uneori în engleză, limba în care a primit faptele.
REMINDER = "\n\n(Answer in Romanian, with short sentences.)"

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "puncte_forte": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_POINTS},
        "puncte_slabe": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_POINTS},
        "nota": {"type": "integer", "minimum": 1, "maximum": 10},
    },
    "required": ["puncte_forte", "puncte_slabe", "nota"],
}


WHY_SCHEMA = {"type": "object", "properties": {"motivare": {"type": "string"}}, "required": ["motivare"]}


def goal_text(criteria: str = "") -> str:
    criteria = " ".join(criteria.split())
    return GOAL_WITH_CRITERIA.format(criteria=criteria.replace('"', "'")) if criteria else DEFAULT_GOAL


def review_messages(c: Candidate, compared, criteria: str = "") -> list[dict[str, str]]:
    return [
        {"role": "system", "content": REVIEW_PROMPT.format(goal=goal_text(criteria), points=MAX_POINTS)},
        {"role": "user", "content": facts(c, compared=compared) + REMINDER},
    ]


def why_messages(candidates: list[Candidate], ranking: list[str], criteria: str = "") -> list[dict[str, str]]:
    by_id = {c.id: c for c in candidates}
    winner = by_id[ranking[0]]
    others = [f"- {by_id[i].label}" + (f": score {by_id[i].score}/10" if by_id[i].score is not None else "")
              for i in ranking[1:]]
    content = brief(winner, standing(candidates)[winner.id]) + "\n\nThe other candidates, in order:\n" + "\n".join(others)
    return [
        {"role": "system", "content": WHY_PROMPT.format(winner=winner.label, goal=goal_text(criteria))},
        {"role": "user", "content": content + REMINDER},
    ]


def rank(candidates: list[Candidate]) -> list[str]:
    """Id-urile candidaților, de la cel mai bun.

    Ordinea este dată de nota modelului. La note egale (modelul mic dă des aceeași notă) decid cifrele:
    câte cuvinte din cerință apar în CV, apoi la câți indicatori este candidatul cel mai bun.
    """
    best = leaders(candidates)
    led = {c.id: sum(c.id in ids for key, ids in best.items() if key != "match") for c in candidates}
    order = sorted(candidates, key=lambda c: (-(c.score or 0), -len(c.hits), -led[c.id]))  # sortare stabilă
    return [c.id for c in order]


def _object(content: str) -> dict:
    reply = json.loads(content or "")
    if not isinstance(reply, dict):
        raise ValueError("the answer is not a JSON object")
    return reply


def _points(value: Any) -> list[str]:
    """Punctele unui candidat, fără repetări (modelul mic repetă uneori aceeași frază)."""
    out: list[str] = []
    for item in value if isinstance(value, list) else []:
        text = " ".join(str(item).split())
        if text and fold(text) not in {fold(o) for o in out}:
            out.append(text)
    return out[:MAX_POINTS]


def parse_review(content: str) -> tuple[list[str], list[str], int | None]:
    """Răspunsul primului pas -> (puncte forte, puncte slabe, nota). Ridică ``ValueError`` dacă nu este JSON."""
    reply = _object(content)
    score = reply.get("nota")
    score = min(max(score, 1), 10) if isinstance(score, int) and not isinstance(score, bool) else None
    return _points(reply.get("puncte_forte")), _points(reply.get("puncte_slabe")), score


def parse_why(content: str) -> str:
    text = " ".join(str(_object(content).get("motivare") or "").split())
    if not text:
        raise ValueError('"motivare" is empty')
    return text


async def _ask(llm: Any, model: str, messages: list[dict[str, str]], fmt: dict, parse):
    """Un apel cu răspuns JSON impus de schemă. Un răspuns nefolosibil este cerut încă o dată."""
    for attempt in range(2):
        try:
            response = await llm.chat(
                model=model,
                messages=messages,
                format=fmt,
                think=False,
                # a doua încercare nu este deterministă, altfel modelul ar repeta același răspuns
                options={**OPTIONS, "temperature": 0.4 if attempt else 0, "num_predict": 700},
            )
        except Exception as exc:
            raise _friendly(exc, model) from exc
        content = response.message.content or ""
        try:
            return parse(content)
        except ValueError as exc:
            messages = [*messages[:2], {"role": "assistant", "content": content},
                        {"role": "user", "content": RETRY.format(problem=exc)}]
    raise ChatError("Modelul nu a dat un răspuns valid. Încearcă din nou.")


async def compare(
    candidates: list[Candidate],
    criteria: str = "",
    llm: Any = None,
    model: str = MODEL,
    on_step: Callable[[str], None] | None = None,
) -> Verdict:
    """Cere modelului verdictul. ``criteria`` este opțional: postul sau cerința după care se judecă.

    ``on_step`` primește un text scurt înaintea fiecărui apel al modelului, pentru afișarea progresului.
    """
    if len(candidates) < MIN_CVS:
        raise ChatError(f"Pentru comparație este nevoie de cel puțin {MIN_CVS} CV-uri.")
    if llm is None:
        try:
            import ollama
        except ImportError as exc:
            raise ChatError(f"Lipsește biblioteca „{exc.name}”. Rulați: pip install -r requirements.txt") from exc
        llm = ollama.AsyncClient()
    step = on_step or (lambda _text: None)
    compared = standing(candidates)
    strengths, weaknesses = {}, {}
    for i, c in enumerate(candidates, 1):
        step(f"Modelul analizează CV-ul {i} din {len(candidates)}: {c.name}…")
        strengths[c.id], weaknesses[c.id], c.score = await _ask(
            llm, model, review_messages(c, compared[c.id], criteria), REVIEW_SCHEMA, parse_review
        )
    ranking = rank(candidates)
    step("Modelul motivează alegerea…")
    summary = await _ask(llm, model, why_messages(candidates, ranking, criteria), WHY_SCHEMA, parse_why)
    return Verdict(ranking[0], ranking, summary, strengths, weaknesses)


# --------------------------------------------------------------------------- #
# Text pentru linia de comandă
# --------------------------------------------------------------------------- #
def to_text(candidates: list[Candidate], verdict: Verdict | None = None) -> str:
    best = leaders(candidates)
    names = [f"{c.id}. {c.name}" for c in candidates]
    rows = [[label, *[cell(c, key) + (" *" if c.id in best[key] else "") for c in candidates]]
            for key, label, _direction in shown_metrics(candidates)]
    rows.insert(0, ["Fișier", *[c.file for c in candidates]])
    widths = [max(len(r[i]) for r in [["", *names], *rows]) + 2 for i in range(len(candidates) + 1)]
    lines = ["COMPARAȚIE", "  " + "".join(f"{cell:<{w}}" for cell, w in zip(["", *names], widths)).rstrip()]
    lines += ["  " + "".join(f"{cell:<{w}}" for cell, w in zip(row, widths)).rstrip() for row in rows]
    lines.append("  (* = cea mai bună valoare)")
    if verdict:
        by_id = {c.id: c for c in candidates}
        lines += ["", f"VERDICTUL MODELULUI ({MODEL})", f"  Recomandat: {by_id[verdict.winner].name}"]
        if verdict.summary:
            lines.append(f"  {verdict.summary}")
        lines += ["", "  Clasament:"]
        for place, cid in enumerate(verdict.ranking, 1):
            score = f", nota {by_id[cid].score}/10" if by_id[cid].score is not None else ""
            lines.append(f"  {place}. {by_id[cid].name} ({by_id[cid].file}{score})")
            lines += [f"       + {p}" for p in verdict.strengths.get(cid, [])]
            lines += [f"       - {p}" for p in verdict.weaknesses.get(cid, [])]
    return "\n".join(lines)


async def run_cli(paths: list[str], criteria: str = "") -> int:
    """``main.py --compare``: tabelul apare imediat, verdictul după ce răspunde modelul."""
    if len(paths) > MAX_CVS:
        print(f"Se compară cel mult {MAX_CVS} CV-uri; restul sunt ignorate.", file=sys.stderr)
    candidates, errors = load(paths, criteria)
    for message in errors:
        print(f"Eroare: {message}", file=sys.stderr)
    if len(candidates) < MIN_CVS:
        print(f"Eroare: pentru comparație este nevoie de cel puțin {MIN_CVS} CV-uri care pot fi citite.", file=sys.stderr)
        return 1
    print(to_text(candidates), flush=True)
    try:
        verdict = await compare(candidates, criteria, on_step=lambda text: print(text, file=sys.stderr, flush=True))
    except ChatError as exc:
        print(f"Eroare: {exc}", file=sys.stderr)
        return 1
    print("\n" + to_text(candidates, verdict).split("\n\n", 1)[1])
    return 0
