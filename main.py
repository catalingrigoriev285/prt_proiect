"""CV Parser - punctul de intrare.

Fără argumente pornește interfața grafică. Cu ``--cli`` afișează rezultatul
în terminal:

    python main.py                              # interfață grafică
    python main.py samples/cv_andrei_popescu.txt   # interfață grafică, cu fișierul deschis
    python main.py --cli CV.pdf                 # rezumat în terminal
    python main.py --cli CV.pdf --json          # JSON
    python main.py --cli CV.pdf --markdown -o rezultat.md
    python main.py --cli CV.pdf --timeline      # cronologia: experiență totală, pauze, suprapuneri
    python main.py --cli CV.pdf --chat          # întrebări despre CV, cu modelul local Ollama
    python main.py --chat                       # întrebări despre toate CV-urile din baza de date
    python main.py --compare CV1.pdf CV2.docx   # compară mai multe CV-uri, cu verdictul modelului local
    python main.py --compare CV1.pdf CV2.docx --criteria "Programator Python"
    python main.py --index CV1.pdf CV2.docx     # salvează CV-urile în baza de date (Postgres + pgvector)
    python main.py --search "Programator Python"   # caută CV-urile după sens
    python main.py --mcp                        # server MCP pe stdin/stdout
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cv-parser",
        description="Extrage informații dintr-un CV (pdf, docx, html, txt) cu expresii regulate.",
    )
    parser.add_argument("file", nargs="?", help="fișierul CV")
    parser.add_argument("--cli", action="store_true", help="rulează în terminal, fără interfață grafică")
    parser.add_argument("--json", action="store_true", help="(cu --cli) afișează rezultatul ca JSON")
    parser.add_argument("--markdown", action="store_true", help="(cu --cli) afișează rezultatul ca Markdown")
    parser.add_argument("--patterns", action="store_true", help="(cu --cli) afișează numărul de potriviri pe expresie")
    parser.add_argument("--timeline", action="store_true", help="(cu --cli) adaugă cronologia: experiență totală, pauze, suprapuneri")
    parser.add_argument("-o", "--output", help="(cu --cli) scrie rezultatul în fișier")
    parser.add_argument("--chat", action="store_true", help="chat cu modelul local Ollama: cu --cli despre un CV, fără --cli despre CV-urile din baza de date")
    parser.add_argument("--compare", nargs="+", metavar="FIȘIER",
                        help="compară mai multe CV-uri: statistici și verdictul modelului local Ollama")
    parser.add_argument("--criteria", default="", metavar="TEXT",
                        help="(cu --compare) postul sau cerința după care sunt judecate CV-urile")
    parser.add_argument("--index", nargs="+", metavar="FIȘIER",
                        help="salvează CV-urile în baza de date, cu vectori pentru căutarea semantică")
    parser.add_argument("--search", metavar="TEXT", help="caută după sens în CV-urile din baza de date")
    parser.add_argument("--limit", type=int, default=None, metavar="N",
                        help="(cu --search) câte CV-uri să afișeze (implicit 5)")
    parser.add_argument("--mcp", action="store_true", help="pornește serverul MCP (stdin/stdout)")
    args = parser.parse_args(argv)

    if args.mcp:
        from cvparser.mcp_server import main as serve

        serve()
        return 0

    if args.compare:
        import asyncio

        from cvparser.compare import run_cli as compare_cli

        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        return asyncio.run(compare_cli(args.compare, args.criteria))
    if args.criteria:
        parser.error("--criteria se folosește împreună cu --compare")

    if args.limit is not None and not args.search:
        parser.error("--limit se folosește împreună cu --search")
    if args.index or args.search:
        from cvparser.store import run_index_cli, run_search_cli

        if args.index and args.search:
            parser.error("--index și --search nu se folosesc împreună")
        if args.limit is not None and args.limit < 1:
            parser.error("--limit trebuie să fie cel puțin 1")
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if args.index:
            return run_index_cli(args.index)
        return run_search_cli(args.search, args.limit or 5)

    if not args.cli:
        if args.json or args.markdown or args.patterns or args.timeline or args.output:
            parser.error("--json, --markdown, --patterns, --timeline și -o se folosesc împreună cu --cli")
        if args.chat:  # fără un CV anume: chat despre toate CV-urile salvate în baza de date
            import asyncio

            from cvparser.chat import run_cli

            if args.file:
                parser.error("pentru chat despre un singur CV folosiți --cli FIȘIER --chat")
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
            return asyncio.run(run_cli())
        from cvparser.gui import run

        return run(args.file)

    if not args.file:
        parser.error("--cli are nevoie de un fișier")

    if args.chat:
        import asyncio

        from cvparser.chat import run_cli

        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        return asyncio.run(run_cli(args.file))

    from cvparser import parse_file
    from cvparser.export import to_json, to_markdown, to_text, to_timeline_text
    from cvparser.patterns import PATTERNS
    from cvparser.readers import ReaderError

    try:
        result = parse_file(args.file)
    except ReaderError as exc:
        print(f"Eroare: {exc}", file=sys.stderr)
        return 1

    if args.json:
        output = to_json(result.data)
    elif args.markdown:
        output = to_markdown(result.data)
    else:
        output = to_text(result.data)
    if args.patterns:
        rows = [f"  {p.title:<24}{result.count(p.key):>4}" for p in PATTERNS]
        output += "\n\nPOTRIVIRI PE EXPRESIE\n" + "\n".join(rows)
    if args.timeline:
        from cvparser.timeline import build_timeline

        output += "\n\n" + to_timeline_text(build_timeline(result.data))

    if args.output:
        Path(args.output).write_text(output + "\n", encoding="utf-8")
        print(f"Rezultat scris în {args.output}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")  # diacritice în consola Windows
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
