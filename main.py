"""CV Parser - punctul de intrare.

Fără argumente pornește interfața grafică. Cu ``--cli`` afișează rezultatul
în terminal:

    python main.py                              # interfață grafică
    python main.py samples/cv_andrei_popescu.txt   # interfață grafică, cu fișierul deschis
    python main.py --cli CV.pdf                 # rezumat în terminal
    python main.py --cli CV.pdf --json          # JSON
    python main.py --cli CV.pdf --markdown -o rezultat.md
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
    parser.add_argument("-o", "--output", help="(cu --cli) scrie rezultatul în fișier")
    args = parser.parse_args(argv)

    if not args.cli:
        if args.json or args.markdown or args.patterns or args.output:
            parser.error("--json, --markdown, --patterns și -o se folosesc împreună cu --cli")
        from cvparser.gui import run

        return run(args.file)

    if not args.file:
        parser.error("--cli are nevoie de un fișier")

    from cvparser import parse_file
    from cvparser.export import to_json, to_markdown, to_text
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
