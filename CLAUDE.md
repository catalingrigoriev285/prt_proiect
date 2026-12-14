# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

A university project ("Programarea translatoarelor", theme 5; brief in `specs/Proiect_PrT.md`) that parses CVs (PDF, DOCX, HTML, TXT/MD) and extracts author info **using regular expressions from the stdlib `re` module**. This constraint is the point of the assignment: extraction and HTML cleanup must stay regex-based. Do not add an HTML parser (BeautifulSoup, lxml) or NLP library. Edge-case handling in the regexes earns bonus points.

The code comments, docstrings, UI strings, CLI help and README are in **Romanian**. Keep new ones in Romanian. The one exception is the MCP tool descriptions and messages in `cvparser/mcp_server.py` and the prompts in `cvparser/chat.py`: those are in English because the LLM reads them.

## Commands

A `.venv` already exists (Python 3.10+ required; `pytest` is installed there but is not in `requirements.txt`).

```bash
source .venv/bin/activate
pip install -r requirements.txt

python -m pytest tests                                  # all tests (fast, <1s)
python -m pytest tests/test_patterns.py -k phone        # one group
python -m pytest "tests/test_patterns.py::test_email"   # one test

python main.py [file]                         # PySide6 GUI
python main.py --cli samples/resume_01.pdf    # text summary; add --json / --markdown / --patterns / -o FILE
python main.py --cli FILE --chat              # terminal chat (needs Ollama + `ollama pull qwen3:1.7b`)
python main.py --chat                         # terminal chat over all CVs saved in the database (needs the DB too)
python main.py --compare A.pdf B.docx [--criteria "Python developer"]   # compare CVs (needs Ollama for the verdict)
python main.py --mcp                          # MCP server on stdio

docker compose up -d                          # Postgres + pgvector on 127.0.0.1:5433, database `ai` (needs .env, see .env.example)
python main.py --index samples/*              # store CVs with embeddings (needs the DB + `ollama pull bge-m3`)
python main.py --search "Programator Python" [--limit 3]   # semantic search over stored CVs
```

There is no linter or build step configured. `tests/test_mcp.py` replaces Ollama with a fake model, so the suite does not need Ollama running. `tests/test_store.py` likewise uses a fake connection and a fake embedder, so it needs neither Docker nor Ollama.

## Architecture

Pipeline: `readers.read_file` → `extractor.normalize` → `Extractor.run` → `Result`. The public entry points are `parse_file` and `parse_text` (re-exported from `cvparser/__init__.py`).

- **`patterns.py`**: every regex in the project. Each one is built from small commented fragments (`UP`/`LOW` letter classes with Romanian diacritics, `SEP`, `DATE`, `MONTH`…), and vocabulary lists are joined with `any_of()`. At the bottom, `PATTERNS` (a list of `PatternInfo`: key, title, description, regex, color `field`) is the registry the GUI's regex page and `--patterns` iterate over; `PATTERN_BY_KEY` looks them up by key.
- **`readers.py`**: converts a file to plain text. DOCX tables are read in document order with cells joined by tabs, which is what makes Europass `label<TAB>value` rows work. HTML is stripped with the `HTML_*` regexes. It raises `ReaderError`.
- **`extractor.py`**: the `CVData` dataclasses and the `Extractor`. `SECTION`/`SECTION_SPACED` split the text into `Section`s (the text before the first heading is the header). Contacts are searched in the whole text and the name in the header; the other fields are searched inside their own sections. Every regex hit is recorded with `_mark(key, start, end)` as a `Span`. The GUI uses these spans for highlighting and for per-pattern counts, so a new match must be marked or it will not appear in the UI. `fold()` strips diacritics and case for comparisons.
- **`images.py`**: an optional photo heuristic (≥100 px, almost square, ≥2000 colors). It degrades gracefully when Pillow is missing.
- **`export.py`**: `to_text` / `to_json` / `to_markdown` from `CVData`.
- **`gui.py` + `theme.py`**: PySide6. Parsing runs in `ParseWorker(QThread)`. The highlight colors come from `theme.FIELDS`, keyed by `PatternInfo.field`, so a new pattern needs a field that exists there. Qt positions are UTF-16 units while `Span` offsets are Python character offsets; convert them with `utf16_map`.
- **Interface size (`settings_page.py`, `theme.py`)**: the Settings page picks a scale from `theme.SCALES`, saved with `QSettings`. `theme.stylesheet()` multiplies every `px` value by the scale and converts `pt` to px at 96 dpi (on macOS Qt counts 72 dpi per point, so pt text came out a quarter smaller). Fixed sizes in Python code must go through `T.px()` / `T.icon_size()` and be (re)applied in an `apply_theme` method, which runs again on every scale change; otherwise they do not grow.
- **Chat (`chat.py`, `chat_page.py`, `mcp_server.py`)**: `ChatSession` starts `python -m cvparser.mcp_server` as a stdio subprocess (an MCP client) and talks to Ollama (`CVPARSER_OLLAMA_MODEL`, default `qwen3:1.7b`). The server keeps one CV in module-global `_current`, which tests reset through monkeypatch. The model gets only the overview up front and must call tools to read data, with at most 5 rounds. If it answers without calling a tool, a second call with a JSON-schema-constrained output forces a tool choice. `load_cv` is hidden from the model. In the GUI, `ChatWorker(QThread)` runs its own asyncio loop. A session has a `scope`: `"cv"` (the open CV) or `"database"` (all saved CVs, RAG over pgvector). Each scope has its own system prompt, router prompt/schema and tool subset (`DB_TOOLS` in `chat.py` vs. the rest), so the small model never chooses among all nine tools; a new tool must be added to the right set and to that scope's prompts. The database tools (`search_saved_cvs`, `list_saved_cvs`, `get_saved_cv`, `compare_saved_cvs`) read through `store.py` and rebuild a `Result` from the stored JSON (`store.load_result`), without re-reading files; `compare_saved_cvs` reuses `make_candidates`/`standing`/`facts` from `compare.py`. `names` is a comma-separated string, not a list, because small models fill strings more reliably. `list_saved_cvs` is hidden from the model (its output is the database overview in the system prompt): as a no-argument tool the small model picked it instead of searching. `search_saved_cvs` filters hits in Python (query words literally present, or score ≥ `MIN_SCORE` and within `SCORE_MARGIN` of the best), because cosine scores from bge-m3 sit in a narrow band and the model otherwise reports every ranked CV as a match. Tests replace the `store` functions with fakes.
- **Comparison (`compare.py`, `compare_page.py`)**: compares 2 to 6 CVs. All numbers (`build_stats`, `leaders`, `standing`, the requirement-keyword match in `keyword_hits`) are computed in Python from `CVData` and the timeline; the model never computes or compares numbers. `compare()` calls Ollama directly (no MCP, because the server holds a single CV): one schema-constrained call per CV (strengths, weaknesses, a 1 to 10 score), then `rank()` orders the candidates by score with computed tie-breakers, then one call explains the winner. Each CV gets its own call because the small model mixes candidates up when it sees them together. The JSON keys are Romanian (`puncte_forte`, `nota`, `motivare`) on purpose: that keeps the model answering in Romanian. `tests/test_compare.py` uses a fake model. `compare_page.py` imports `round_photo` from `gui.py` inside a method, because `gui.py` imports the page.

- **Database (`store.py`, `library_page.py`, `docker-compose.yml`, `db/init/01_schema.sql`)**: semantic search over stored CVs. `chunks()` turns `CVData` into fragments, `embed()` gets one 1024-dimension vector per fragment from Ollama (`CVPARSER_EMBED_MODEL`, default `bge-m3`; the size is fixed by the `vector(1024)` column), and vectors are sent as text and cast with `::vector`, so there is no `pgvector` Python package. A CV is keyed by its resolved file path and skipped when the hash of its text and model name is unchanged. The SQL statements are module constants because the fake connection in the tests dispatches on them. The init script runs only on an empty volume: after changing the schema, recreate it with `docker compose down -v`. The connection URL comes from `CVPARSER_DB_URL` or the `POSTGRES_*` values in `.env`. The port is 5433 because a native Postgres may own 5432. In the GUI, `MainWindow._loaded` hands every opened CV to `LibraryPage.save`, which runs `LibraryWorker(QThread)` jobs one at a time; a stopped database only produces a status-bar note and a message on the page.

- **Vector map (`vector_map.py`, `map_page.py`)**: the "Harta vectorilor" page. `vector_map.py` (no Qt, needs `numpy`, imported lazily) reads every chunk vector, projects them with PCA (`project`), places a query on the same plane (`place`) and finds its neighbours in the full 1024-dimension space (`nearest`), so the arrows show what pgvector would return, not what looks closest on the map. `MapView` paints with QPainter: the density background is a `QImage` built from the `density` grid, hover picks the nearest point within a few pixels, double-click opens that CV. `MapWorker(QThread)` does the database read and the Ollama embedding. `MainWindow._saved` calls `mark_stale()` so the map is recomputed after a CV is saved. The two colours in `COLORS` have fixed roles (fragments, query).

## Conventions when changing regexes

- Add a parametrized case to `tests/test_patterns.py` for each edge case: both what must match and what must not (for example, year ranges are not phone numbers, "German" does not match inside "Germany", "Java" does not match inside "JavaScript").
- Run the whole suite after changing a regex: `tests/test_patterns.py` also checks the expected fields extracted from the samples in `samples/`, and at least one test loops over every sample file. The README's table of samples lists the layout quirk each file exercises.
- The README's regex table (`## Expresiile regulate`) documents each pattern and the edge cases it handles. Update it when you change a pattern's behaviour.
