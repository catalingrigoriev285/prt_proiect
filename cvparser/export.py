"""Exportul datelor extrase: JSON, Markdown și text pentru terminal."""

from __future__ import annotations

import json
from dataclasses import asdict

from .extractor import CVData

LINK_LABELS = {"linkedin": "LinkedIn", "github": "GitHub", "gitlab": "GitLab", "social": "Social", "web": "Web"}


def to_json(data: CVData) -> str:
    return json.dumps(asdict(data), ensure_ascii=False, indent=2)


def to_markdown(data: CVData) -> str:
    out = [f"# {data.name or 'CV'}", ""]
    personal = [
        ("Data nașterii", data.birth_date),
        ("Adresă", data.address),
        ("E-mail", ", ".join(data.emails)),
        ("Telefon", ", ".join(data.phones)),
    ]
    personal += [(LINK_LABELS.get(link.kind, "Web"), link.url) for link in data.links]
    rows = [f"- **{label}:** {value}" for label, value in personal if value]
    if rows:
        out += ["## Date personale", "", *rows, ""]
    if data.summary:
        out += ["## Profil", "", data.summary, ""]
    if data.experience:
        out += ["## Experiență", ""]
        for e in data.experience:
            head = " — ".join(v for v in (e.title, e.organisation) if v) or "(fără titlu)"
            out.append(f"- **{head}** ({e.period})" if e.period else f"- **{head}**")
            out += [f"  - {line}" for line in e.details.split("\n") if line]
        out.append("")
    if data.education:
        out += ["## Educație", ""]
        for e in data.education:
            head = " — ".join(v for v in (e.title, e.institution) if v) or "(fără titlu)"
            level = f" [{e.level}]" if e.level else ""
            out.append(f"- **{head}**{level} ({e.period})" if e.period else f"- **{head}**{level}")
        out.append("")
    if data.languages:
        out += ["## Limbi străine", ""]
        out += [f"- {l.language}: {l.level}" if l.level else f"- {l.language}" for l in data.languages]
        out.append("")
    if data.skills:
        out += ["## Competențe", "", ", ".join(data.skills), ""]
    if data.certifications:
        out += ["## Certificări", "", *[f"- {c}" for c in data.certifications], ""]
    return "\n".join(out).rstrip() + "\n"


def to_text(data: CVData) -> str:
    """Rezumat simplu pentru linia de comandă."""
    lines = []

    def row(label: str, value: str) -> None:
        if value:
            lines.append(f"{label:<16}{value}")

    row("Nume", data.name)
    row("Data nașterii", data.birth_date)
    row("Adresă", data.address)
    row("E-mail", ", ".join(data.emails))
    row("Telefon", ", ".join(data.phones))
    for link in data.links:
        row(LINK_LABELS.get(link.kind, "Web"), link.url)
    if data.experience:
        lines += ["", "EXPERIENȚĂ"]
        for e in data.experience:
            lines.append(f"  {e.period:<30}{e.title}" + (f" @ {e.organisation}" if e.organisation else ""))
    if data.education:
        lines += ["", "EDUCAȚIE"]
        for e in data.education:
            level = f" [{e.level}]" if e.level else ""
            lines.append(f"  {e.period:<30}{e.title}{level}" + (f" @ {e.institution}" if e.institution else ""))
    if data.languages:
        lines += ["", "LIMBI STRĂINE"]
        lines.append("  " + ", ".join(f"{l.language} ({l.level})" if l.level else l.language for l in data.languages))
    if data.skills:
        lines += ["", "COMPETENȚE", "  " + ", ".join(data.skills)]
    if data.certifications:
        lines += ["", "CERTIFICĂRI", *[f"  {c}" for c in data.certifications]]
    return "\n".join(lines)
