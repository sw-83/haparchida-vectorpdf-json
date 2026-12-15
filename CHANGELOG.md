# Changelog

All notable changes to `haparchida-vectorpdf-json` are documented in this file.

## Unreleased

## 0.2.0 (2026-12-15)

### Changes that can affect you
- `--llm-url` accepts only addresses on your own computer (`127.0.0.1`, `::1`, `localhost`). A remote server is refused before anything is sent.
- The extra `mcp` is limited to `mcp>=1.20.0,<2`.
- IDs of legend and revision entries now carry the page number, so they differ from the IDs written by 0.1.0.

### Added
- `<slug>.card.json` (`haparchida.card/1`) for `haparchida-aec-orchestrator`: title block, container ID, elevations and rooms with their evidence. Local paths are removed. The card format is defined by a pinned, byte-identical copy of the contract kit from `haparchida-aec-orchestrator`.
- `--context <registry.json>`: reads the orchestrator's registry and adds `context_fills` and `cross_checks`; observed values are never changed.
- `--generated-at` and `SOURCE_DATE_EPOCH` for repeatable output, `producer` and `source` records, and the English keys `title_block` and `legend` next to `plankopf` and `legende`.
- French, Dutch, Italian and Spanish keywords for title blocks, legends, revision tables and plan types; European area standards (for example `GIA`, `BVO`, `SDP`) and vertical datums (for example `NAP`, `NGF`, `ODN`).
- `docs/test-results.md` (a recorded run on plan sheets drawn from the open Duplex Apartment model), `docs/standards-and-testing.md` (what is and is not tested) and `docs/reference.md`.

### Changed
- The schema `$id` points to the real file on GitHub.
- The README has the same shape as in the other `haparchida-*` repositories.

### Fixed
- Title block: the latest date and highest revision are chosen when several are listed; standard numbers such as `DIN-EN-ISO-19650` are no longer read as a plan ID; text inside the drawing can no longer pull the title-block area across the sheet; each field has a `confidence`. When the title block and its revision table share one layer, revision rows are no longer read as rooms.
- Rooms, dimensions and levels: a room stamp on a rotated sheet is no longer lost when the legend and title-block headings start at the same height; room stamps on several lines are joined; years, standard numbers and steel grades are no longer read as dimensions or sheet references; `ü. NHN` elevations are read and tolerances are ignored.
- Revision tables in columns are read row by row, and layer names are matched as whole words.
- Drawings with several pages no longer get the same ID for different legend or revision entries.
- `LICENSE` is the exact official Apache 2.0 text.

## 0.1.0 (2026-12-07)

First public release. It passes 17 automated tests on synthetic drawing PDFs with Python 3.13 on macOS, and was evaluated locally on the external open-access PDFs listed in `benchmarks/BENCHMARKS.md` (not included in this repository). It has not been tested on Windows or Linux yet.

### Added
- Command-line interface `vectorpdf-json` (also `python -m vectorpdf_json`) with the subcommands `convert`, `history`, `diff`, `library` and `mcp`.
- Extraction backends:
  - a `pypdf` core backend (`/OCProperties` CAD layer catalog, `/OFF` hidden-layer quarantine, DIN/Arch sheet format detection, rotation normalization, vector primitive summaries);
  - an optional user-installed PyMuPDF backend and a `dual` adapter that combines both (fast geometry, `get_texttrace()` outlined-text auditing, PNG crops).
- Metadata observer that records the raw filename, PDF `/Info` and on-sheet values as found, with explicit discrepancy flags and `llm_assistance_hints`. `.dwg` files are rejected (out of scope).
- Sheet analysis: functional zoning, DIN EN ISO 7200 / ISO 19650 title-block (`Plankopf`) parser, DIN 1356 legend (`Legende`) dictionary, revision index (`Änderungsindex`) and revision clouds, and drawing-body entities (rooms, metric and imperial dimensions, elevations, grid axes, notes, cross-references).
- Outputs: canonical JSON (`vectorpdf.drawing/1`) with its JSON Schema and a dependency-free validator, an English Markdown briefing, RAG chunks (`<slug>.chunks.jsonl`), optional high-DPI zone crops, and a deterministic quality and confidence audit.
- Chronological history: an append-only revision ledger (`_history/revisions.jsonl`) with a SQLite index, and an entity-level diff between revisions (room areas, legend, dimensions, layers, title block vs. drawing content), also as `vectorpdf-json diff <pdf_a> <pdf_b>`.
- buildingSMART openCDE: a sidecar loader (`--opencde-meta`) and a read-only Documents API client.
- Cross-sheet graph (`_library/catalog.jsonl`, `nodes.csv`, `edges.csv`), in the same layout as `haparchida-pdf-markdown`.
- Opt-in LLM review (`--llm-assist`) through any OpenAI-compatible server, local by default, with a check that flags numbers not found on the sheet.
- Read-only MCP server (`mcp`, extra `.[mcp]`) with the tools `list_plans`, `get_plan_summary`, `query_legend`, `query_rooms`, `get_revision_timeline` and `diff_revisions`.
- Documentation: `docs/how-it-works.md` with flowcharts and a one-page overview picture (`docs/overview.svg`, `docs/overview.png`).
