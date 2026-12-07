# `haparchida-vectorpdf-json`

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24952017.svg)](https://doi.org/10.5281/zenodo.24952017)

An **Apache-2.0**, local-first Python converter that transforms **architectural vector drawing PDFs** into **AI-readable JSON, English Markdown briefings, and cumulative chronological revision history**.

> **Status: version 0.1.0 (early release).** Developed with AI assistance (human-directed architecture, domain rules, and multi-backend verification on real architectural vector PDFs). It passes 17 automated tests on synthetic drawing PDFs with Python 3.13 on macOS. Windows and Linux have not been tested yet. Licensed under **Apache-2.0** (see [LICENSE](./LICENSE) and [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)).  
> Default output language is **English**, with bilingual EN/DE keyword recognition for `Plankopf` (title block), `Legende` (symbol key), and `Änderungsindex` (revision history).

---

## Overview

A one-page picture of how it works ([SVG](docs/overview.svg), [PNG](docs/overview.png)) and flowcharts of the steps are in [docs/how-it-works.md](docs/how-it-works.md).

Architectural and engineering drawings exported from CAD/BIM authoring tools (Archicad, Revit, AutoCAD, Allplan) contain tens of thousands of raw vector strokes that overwhelm LLM context windows when dumped verbatim, while full-sheet image rasterization causes Vision-Language Models (VLMs) to hallucinate dimensions.

`haparchida-vectorpdf-json` bridges this gap as the dedicated vector-drawing companion to `haparchida-pdf-markdown`:
1. **Summarize & Analyze for AI:** Emits an executive **AI Quick-Read Markdown Briefing** (`<slug>.md`) alongside a validated **Canonical JSON** record (`vectorpdf.drawing/1`), **RAG chunks** (`<slug>.chunks.jsonl`), and optional high-DPI zone crops (`assets/`).
2. **Dual-Backend Adapter (Apache-2.0 Core):** Combines a zero-copyleft `pypdf` core backend (`/OCProperties` CAD layers, `/ToUnicode` CMap decoding, co-linear glyph merging, vector primitive summaries) with an optional user-installed `pymupdf` plugin (C-speed geometry, `get_texttrace()` outlined-text auditing, and PNG zone crops).
3. **Epistemic Discipline (Never Blindly Trust Labels):** Records raw filenames, PDF `/Info`, and on-sheet `Plankopf` values as-is with source provenance, flags human naming/revision discrepancies without silently overwriting them, and quarantines switched-off (`/OFF`) OCG layers.
4. **Zero-Infrastructure Chronological History & openCDE:** Accumulates an append-only `_history/revisions.jsonl` ledger + local SQLite index (`_history/drawing_history.db`) across drawing versions, computes deterministic `Rev N-1 → Rev N` entity diffs (including room area deltas and Plankopf-vs-reality consistency checks), and supports **buildingSMART openCDE Documents API** metadata.

### Scope & Explicit Non-Goals
- **`.dwg` to JSON conversion is excluded** — `.dwg` is an authoring format, not a standardized version-controlled archival drawing document.
- **Proprietary vendor CDE APIs** outside the **buildingSMART openCDE Documents API** standard are out of scope.
- **Prose, specification, and report PDFs** are handled by `haparchida-pdf-markdown`.

---

## Package Structure

```text
haparchida-vectorpdf-json/
├── README.md                     # Documentation, schema summary & quickstart
├── LICENSE                       # Apache License, Version 2.0
├── THIRD_PARTY_NOTICES.md        # SPDX dependency & benchmark attributions
├── CITATION.cff                  # CFF 1.2.0 citation metadata
├── SECURITY.md                   # Hidden-layer quarantine & credential safety policy
├── CHANGELOG.md                  # Release history
├── .env.example                  # Empty placeholders (openCDE token & optional LLM key)
├── pyproject.toml                # Package metadata (Apache-2.0, core dep: pypdf)
├── benchmarks/
│   └── BENCHMARKS.md             # Open-access/public-domain benchmark catalog & measured log
├── docs/
│   ├── how-it-works.md           # Flowcharts: steps in order, revision history, backends
│   ├── overview.svg              # One-page overview picture (vector)
│   └── overview.png              # The same overview as a raster image
├── vectorpdf_json/
│   ├── cli.py                    # CLI (`convert`, `history`, `diff`, `library`, `mcp`)
│   ├── converter.py              # End-to-end conversion & direct PDF diff orchestrator
│   ├── models.py                 # Dataclasses for `vectorpdf.drawing/1`
│   ├── analyzer.py               # Filename, `/Info` and sheet metadata observer
│   ├── ocg.py                    # 3-level CAD OCG layer classifier
│   ├── zoning.py                 # Functional sheet zoning (Plankopf, Legende, Revisions, Body)
│   ├── plankopf.py               # DIN EN ISO 7200 / ISO 19650 title-block parser
│   ├── legende.py                # DIN 1356 legend & symbol dictionary extractor
│   ├── revisions.py              # Änderungsindex & revision cloud detector
│   ├── entities.py               # Rooms, metric/imperial dimensions, elevations, grids, xrefs
│   ├── audit.py                  # Deterministic readability confidence & status auditor
│   ├── diff_engine.py            # Entity-level Rev N-1 -> Rev N diff & undocumented-change check
│   ├── history.py                # Append-only JSONL + SQLite chronological history store
│   ├── library.py                # Cross-sheet `_library/` catalog, nodes.csv & edges.csv
│   ├── render.py                 # Canonical JSON, Markdown briefing and RAG chunk writers
│   ├── assets.py                 # Optional high-DPI zone PNG cropper
│   ├── llm_assist.py             # Opt-in OpenAI-compatible LLM review + numeric hallucination guard
│   ├── mcp_server.py             # Read-only MCP server & pure-Python tool handlers
│   ├── schema_check.py           # Zero-dependency `vectorpdf.drawing/1` validator
│   ├── cde_adapters/
│   │   └── opencde.py            # openCDE JSON sidecar loader & read-only Documents API client
│   ├── schemas/
│   │   └── drawing_v1.schema.json
│   └── backends/
│       ├── pypdf_backend.py      # Default Apache-2.0 compatible core backend
│       ├── pymupdf_optional.py   # Optional user-installed PyMuPDF plugin
│       └── dual.py               # Dual-backend fusion & cross-check adapter
└── tests/                        # Synthetic drawing fixtures (fixtures/make_synthetic_plans.py), unit & regression tests
```

---

## Data Schema & Output Format

Converting `<drawing>.pdf` writes three primary files (plus optional `assets/*.png` crops and `_library/` graph):

| Output | Format / Schema | Description |
| :--- | :--- | :--- |
| `<slug>.json` | `vectorpdf.drawing/1` (`schemas/drawing_v1.schema.json`) | Full typed record: `observed_metadata` (raw filename, `/Info`, sheet candidates, `discrepancies`), `quality_audit` (`audit_status`, `confidence_scores`, `llm_assistance_hints`), `chronological_comparison` (`room_changes`, `dimension_changes`, `undocumented_changes`), `open_cde`, and per-page `geometry`, `ocg_layers`, `zones`, `plankopf`, `legende`, `revision_history`, `revision_clouds`, `entities`, and quarantined `hidden_content`. |
| `<slug>.md` | GitHub-Flavored Markdown + YAML frontmatter | Token-efficient English **AI Quick-Read Summary** with anchored tables (`#p1-meta`, `#p1-history`, `#p1-pk`, `#p1-leg`, `#p1-rev`, `#p1-entities`). |
| `<slug>.chunks.jsonl` | UTF-8 JSON Lines | Section-scoped chunks (`observed_metadata`, `chronological_comparison`, `plankopf`, `legende`, `entities`, `visible_text`) for RAG and agentic search. |
| `_library/` | `catalog.jsonl`, `nodes.csv`, `edges.csv` | Deterministic cross-sheet graph (`version_of`, `references_plan`, `shared_standard`, `same_opencde_container`). |
| `_history/` | `revisions.jsonl` + `drawing_history.db` | Cumulative append-only revision ledger and SQLite timeline index. |

---

## Quickstart & Usage

```bash
# Install core package (Apache-2.0 compatible, requires Python >= 3.10 and pypdf)
pip install -e .
# Optional extras: .[pymupdf] (AGPL-3.0, see License & Attribution), .[crops], .[mcp], .[dev]

# Convert a single vector PDF or directory of PDFs (uses dual backend if pymupdf is installed, else pypdf)
python3 -m vectorpdf_json convert path/to/drawings/ --out _output --history-dir _history --build-library

# Force pure Apache-2.0 pypdf core backend
python3 -m vectorpdf_json convert drawing.pdf --out _output --backend pypdf

# Attach openCDE metadata from a local JSON sidecar
python3 -m vectorpdf_json convert drawing.pdf --out _output --opencde-meta path/to/opencde_meta.json

# Opt-in LLM review (default server: local LM Studio at http://127.0.0.1:1234/v1)
python3 -m vectorpdf_json convert drawing.pdf --out _output --llm-assist --llm-model <model-id>

# Compare two drawing revisions directly
python3 -m vectorpdf_json diff Plan_RevB.pdf Plan_RevC.pdf

# Query accumulated chronological revision history
python3 -m vectorpdf_json history --history-dir _history

# Run read-only stdio MCP server over converted drawings & history (needs .[mcp])
python3 -m vectorpdf_json mcp --out _output --history-dir _history

# Run full offline unit & regression test suite
python3 -m unittest discover -s tests -v
```

The installed command `vectorpdf-json` is the same as `python3 -m vectorpdf_json`; `vectorpdf-json convert --help` lists all options.

---

## Methodology, Provenance & Privacy

- **Deterministic Vector & OCG First:** Grounded in AEC vector-drawing research (Carrara et al., 2027, see [`CITATION.cff`](./CITATION.cff)), geometric primitives, PDF `/OCProperties` CAD layers, and `/ToUnicode` text coordinates are extracted deterministically before any optional LLM/VLM step.
- **Provenance:** filename, PDF `/Info` and on-sheet title-block values are kept side by side as observed; disagreements are listed in `discrepancies` and never overwritten.
- **Coordinate Normalization & Quarantine:** Page `/Rotate` (`0°/90°/180°/270°`) transforms are normalized into upright top-left `[0..1]` coordinates across both backends. Switched-off OCG layers (`/OFF`), off-sheet annotations, and micro-fonts (`< 1.5 pt`) are quarantined into `hidden_content`.
- **Network use:** conversion, history, diff and library building make no network calls. Two features are opt-in:
  - `--llm-assist` sends a review packet of the first page (filename, title block, legend, revision table, entities, discrepancies and revision changes) to the OpenAI-compatible server given by `--llm-url`. The default is local LM Studio; if you point it to a remote server, that drawing data leaves your computer. Numbers in the answer that do not appear on the sheet are flagged.
  - The read-only openCDE Documents API client (`cde_adapters/opencde.py`, for library use) sends `GET` requests only. `--opencde-meta` reads a local JSON file.
- **Credentials:** `OPENCDE_ACCESS_TOKEN` and `VECTORPDF_LLM_API_KEY` are read only from environment variables (see [`.env.example`](./.env.example)) and are never written to outputs.
- **Sanitization:** No external PDFs, personal paths, or credentials are stored in this repository. Tests use synthetic drawings generated by `tests/fixtures/make_synthetic_plans.py`. Title blocks of real drawings can contain names of people and companies; check the outputs before you share them.

---

## License & Attribution

Licensed under the **[Apache License, Version 2.0](LICENSE)** (`SPDX-License-Identifier: Apache-2.0`).

The core runtime dependency is `pypdf` (`BSD-3-Clause`). PyMuPDF (`AGPL-3.0-or-later`) is an optional backend that is not bundled; you install it yourself (`.[pymupdf]`) and are responsible for complying with its licence. The licences of all dependencies and of the benchmark sources evaluated locally are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). See [CHANGELOG.md](CHANGELOG.md) for the version history.

---

## Citation, Security & Contributing

- **Citation:** use GitHub's **Cite this repository** button (based on [`CITATION.cff`](CITATION.cff)). Archived on Zenodo: DOI [10.5281/zenodo.24952017](https://doi.org/10.5281/zenodo.24952017) (all versions; it resolves to the latest).
- **Security & privacy reporting:** see [`SECURITY.md`](SECURITY.md).
- **Issues & contributions:** bug reports and pull requests are welcome through GitHub Issues. Please never attach confidential construction drawings; reproduce the problem with a synthetic drawing (see `tests/fixtures/make_synthetic_plans.py`) or a public one. Run `python3 -m unittest discover -s tests` before opening a pull request.
