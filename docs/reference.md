# haparchida-vectorpdf-json: reference

Details that the [README](../README.md) leaves out. Flowcharts of the steps are in [how-it-works.md](how-it-works.md). A recorded test run on drawings derived from an open building model is in [test-results.md](test-results.md).

## Why vector first

An **Apache-2.0**, local-first Python converter that transforms **architectural vector drawing PDFs** into **AI-readable JSON, English Markdown briefings, and cumulative chronological revision history**.

Architectural and engineering drawings exported from CAD/BIM authoring tools (Archicad, Revit, AutoCAD, Allplan) contain tens of thousands of raw vector strokes that overwhelm LLM context windows when dumped verbatim, while full-sheet image rasterization causes Vision-Language Models (VLMs) to hallucinate dimensions.

`haparchida-vectorpdf-json` bridges this gap as the dedicated vector-drawing companion to `haparchida-pdf-markdown`:
1. **Summarize & Analyze for AI:** Emits an executive **AI Quick-Read Markdown Briefing** (`<slug>.md`) alongside a validated **Canonical JSON** record (`vectorpdf.drawing/1`), **RAG chunks** (`<slug>.chunks.jsonl`), and optional high-DPI zone crops (`assets/`).
2. **Dual-Backend Adapter (Apache-2.0 Core):** Combines a zero-copyleft `pypdf` core backend (`/OCProperties` CAD layers, `/ToUnicode` CMap decoding, co-linear glyph merging, vector primitive summaries) with an optional user-installed `pymupdf` plugin (C-speed geometry, `get_texttrace()` outlined-text auditing, and PNG zone crops).
3. **Epistemic Discipline & European Drawing Semantics (Never Blindly Trust Labels):** Records raw filenames, PDF `/Info`, and on-sheet title-block values as-is with source provenance and field-level `confidence` (`high` from the margin-constrained title block vs. `low` from `sheet_body_fallback`), selects the chronologically latest date and highest-ranked revision, skips standard codes (`DIN-EN-ISO-19650`), clusters stacked multi-line room stamps (including multi-building IDs like `BT1-01.04`), parses Y-aligned columnar CAD revision tables, recognizes EN/DE/FR/NL/IT/ES title blocks, European area standards (`DIN 277`, `ISO 9836`, `IPMS`, `RICS GIA/NIA/GEA`, `NEN 2580`, `SIA 416`, `FR SDP/SU`) and vertical datums (`NHN`, `NAP`, `NGF`, `ODN`, `m ü. M.`), filters years/ISO codes/steel grades (`S235`, `S355`) and tolerances from dimensions/xrefs, enforces token/prefix boundaries on OCG layer classification, and quarantines switched-off (`/OFF`) OCG layers.
4. **Zero-Infrastructure Chronological History & openCDE:** Accumulates an append-only `_history/revisions.jsonl` ledger + local SQLite index (`_history/drawing_history.db`) across drawing versions, computes deterministic `Rev N-1 → Rev N` entity diffs (including room area deltas and Plankopf-vs-reality consistency checks), and supports **buildingSMART openCDE Documents API** metadata.


## Scope and explicit non-goals

- **`.dwg` to JSON conversion is excluded** — `.dwg` is an authoring format, not a standardized version-controlled archival drawing document.
- **Proprietary vendor CDE APIs** outside the **buildingSMART openCDE Documents API** standard are out of scope.
- **Prose, specification, and report PDFs** are handled by `haparchida-pdf-markdown`.

## Output files and fields

Converting `<drawing>.pdf` writes four primary files (plus optional `assets/*.png` crops and `_library/` graph):

| Output | Format / Schema | Description |
| :--- | :--- | :--- |
| `<slug>.json` | `vectorpdf.drawing/1` (`schemas/drawing_v1.schema.json`) | Full typed record: `observed_metadata` (raw filename, `/Info`, sheet candidates, `discrepancies`), `quality_audit` (`audit_status`, `confidence_scores`, `llm_assistance_hints`), `chronological_comparison` (`room_changes`, `dimension_changes`, `undocumented_changes`), `open_cde`, and per-page `geometry`, `ocg_layers`, `zones`, `plankopf`, `legende`, `revision_history`, `revision_clouds`, `entities`, and quarantined `hidden_content`. |
| `<slug>.md` | GitHub-Flavored Markdown + YAML frontmatter | Token-efficient English **AI Quick-Read Summary** with anchored tables (`#p1-meta`, `#p1-history`, `#p1-pk`, `#p1-leg`, `#p1-rev`, `#p1-entities`). |
| `<slug>.chunks.jsonl` | UTF-8 JSON Lines | Section-scoped chunks (`observed_metadata`, `chronological_comparison`, `plankopf`, `legende`, `entities`, `visible_text`) for RAG and agentic search. |
| `<slug>.card.json` | `haparchida.card/1` | Card for `haparchida-aec-orchestrator`: title block, elevations and rooms with their evidence. Local paths are removed. |
| `_library/` | `catalog.jsonl`, `nodes.csv`, `edges.csv` | Deterministic cross-sheet graph (`version_of`, `references_plan`, `shared_standard`, `same_opencde_container`). |
| `_history/` | `revisions.jsonl` + `drawing_history.db` | Cumulative append-only revision ledger and SQLite timeline index. |

Options added in 0.2.0: `--context <registry.json>` adds `context_fills` and `cross_checks` from the registry of `haparchida-aec-orchestrator` (observed values are never changed); `--generated-at <time>`, or the environment variable `SOURCE_DATE_EPOCH`, fixes the timestamp. `--llm-url` accepts only addresses on your own computer.
