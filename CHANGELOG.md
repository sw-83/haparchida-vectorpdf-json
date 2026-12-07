# Changelog

All notable changes to `haparchida-vectorpdf-json` are documented in this file.

## Unreleased

### Added
- Zenodo DOI `10.5281/zenodo.24952017` (all versions) in `CITATION.cff` and as a badge in the README. Version 0.1.0 has the DOI `10.5281/zenodo.24952018`.

### Fixed
- Replaced `LICENSE` with the verbatim official Apache License 2.0 text so GitHub detects `Apache-2.0` cleanly.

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
