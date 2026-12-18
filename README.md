# haparchida-vectorpdf-json

Turns architectural vector drawing PDFs (plans, sections, details) into AI-readable JSON and short English Markdown briefings, reading the title block, legend, rooms and revisions from the vectors and text instead of from an image, and keeps a history of every revision.

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24952017.svg)](https://doi.org/10.5281/zenodo.24952017)

> **Status: version 0.3.0 (early release).** Developed with AI assistance (human-directed architecture, domain rules, and multi-backend verification on real architectural vector PDFs). It has 85 automated tests on synthetic drawing PDFs (including European multilingual title blocks, stacked room stamps, columnar revision tables and OCG boundary checks) with Python 3.13 on macOS. Windows and Linux have not been tested yet. Licensed under **Apache-2.0** (see [LICENSE](./LICENSE) and [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)).    
> Default output language is **English**, with multilingual European keyword recognition (EN/DE/FR/NL/IT/ES) for title blocks (`Plankopf`/`Cartouche`/`Stempel`), legends (`Legende`/`Légende`/`Renvooi`), revision tables (`Änderungsindex`), area standards (`DIN 277`, `ISO 9836`, `IPMS`, `RICS`, `NEN 2580`, `SIA 416`, `FR SDP/SU`) and vertical datums (`NHN`, `NAP`, `NGF`, `ODN`, `m ü. M.`).

---

## Overview

### What it does

- **Reads the drawing, not a picture of it:** CAD layers, text with its position, dimensions, grids and room stamps come straight from the PDF's vectors, so numbers are not guessed.
- **Reads the sheet parts:** margin-constrained title block (`Plankopf`/`Cartouche`/`Stempel`, picking the latest revision and date with field-level `confidence`), legend (`Legende`/`Légende`/`Renvooi`), single-line and columnar revision tables (`Änderungsindex`), stacked multi-line room stamps and revision clouds across EN/DE/FR/NL/IT/ES drawings.
- **Never trusts a label blindly:** the file name, the PDF properties and the title block are kept side by side; when they disagree (for example revision C in the file name, B on the sheet), the drawing is flagged and nothing is overwritten.
- **Keeps a revision history** across conversions and compares revisions: rooms added or removed, area changes, and changes that the revision table does not mention.
- **Builds a cross-sheet catalog** of all drawings and their references, and serves everything to AI assistants through an optional read-only MCP server.
- **Hides what is switched off:** content on hidden CAD layers or outside the sheet is kept apart, never mixed into the answer.

### When to use it

| You have or want | Use |
|---|---|
| Vector PDFs exported from Archicad, Revit, AutoCAD or Allplan | `vectorpdf-json convert …` |
| To see what changed between two revisions of a plan | `vectorpdf-json diff …`, or `history` for the whole timeline |
| A catalog of all sheets of a project with their references | `vectorpdf-json library …` or `convert --build-library` |
| To check title blocks against the CDE register and rooms against the IFC model | `sync` in `haparchida-aec-orchestrator` |
| Reports, specifications or standards as PDF | `haparchida-pdf-markdown` (it sends vector-drawing pages here) |
| Scanned drawings or `.dwg` files | not this tool: it reads vectors, which scans do not have; `.dwg` is out of scope |

### Commands, MCP tools and skills

<!-- usage-table:start -->
| To do this | Command | MCP tool | Agent kit |
|---|---|---|---|
| Convert vector PDF drawings (one file or a folder) | `vectorpdf-json convert <pdf-or-folder> --out <dir>` | `list_plans`<br>`get_plan_summary` | `vectorpdf-drawing-conversion` (skill)<br>`vectorpdf-drawing-specialist` (agent) |
| Use only the Apache-2.0 PDF backend | `vectorpdf-json convert <pdf> --out <dir> --backend pypdf` | — | `vectorpdf-drawing-conversion` (skill) |
| Read rooms, areas and the legend of a sheet | — | `query_rooms`<br>`query_legend` | `vectorpdf-drawing-specialist` (agent) |
| Follow a plan through its revisions | `vectorpdf-json history --plan <plan-id>` | `get_revision_timeline` | `vectorpdf-drawing-specialist` (agent) |
| Compare two revisions of a drawing | `vectorpdf-json diff <old.pdf> <new.pdf>` | `diff_revisions` | `vectorpdf-drawing-specialist` (agent) |
| Build a cross-sheet catalog of all drawings | `vectorpdf-json library <dir>`<br>`vectorpdf-json convert <folder> --out <dir> --build-library` | — | `vectorpdf-drawing-conversion` (skill) |
| Add CDE metadata from a JSON sidecar | `vectorpdf-json convert <pdf> --out <dir> --opencde-meta <file>` | — | `vectorpdf-drawing-conversion` (skill) |
| Let a local AI review the extraction (opt-in) | `vectorpdf-json convert <pdf> --out <dir> --llm-assist --llm-url <url>` | — | `vectorpdf-drawing-conversion` (skill) |
| Ask an assistant about converted drawings | `vectorpdf-json mcp --out <dir>` | `list_plans` | `vectorpdf-drawing-specialist` (agent) |
| Feed back the reconciled registry non-destructively (`--context`) or fix timestamps | `vectorpdf-json convert <pdf> --out <dir> --context <registry> --generated-at <iso8601>` | — | `vectorpdf-drawing-conversion` (skill) |
| Check title blocks against the CDE register and the model | `haparchida-aec-orchestrator sync <project>` | `get_entity` (hub)<br>`get_claims` (hub) | `orchestrator-reconcile` (skill) |

Rows that name `haparchida-aec-orchestrator`, a tool marked "(hub)" or the agent kit use the orchestrator, [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator). The agent kit (skills, agents, workflows) lives there and works with any AI assistant.
<!-- usage-table:end -->

Why vector first, the scope and the full list of output fields: [docs/reference.md](docs/reference.md). A one-page picture ([SVG](docs/overview.svg), [PNG](docs/overview.png)) and flowcharts of the steps are in [docs/how-it-works.md](docs/how-it-works.md). Supported standards, and what was tested: [docs/standards-and-testing.md](docs/standards-and-testing.md).

### The haparchida series

<!-- series-map:start -->
`haparchida-vectorpdf-json` is part of the six-repository `haparchida` AEC series (with `haparchida-dms_ecm-json` noted as an optional future external repository). They share no code: each one reads its own inputs and writes plain files (including `haparchida.card/1` cards) that the others can read. Solid lines are implemented; dashed lines mark optional future external extensions.

```mermaid
flowchart LR
    PDFMD["haparchida-pdf-markdown<br/>reports and standards"]
    VPDF["haparchida-vectorpdf-json<br/>vector drawings"]
    IFC["haparchida-ifc-json<br/>IFC models"]
    OUTLOOK["haparchida-outlook-markdown<br/>e-mails (Outlook macro)"]
    CDE["haparchida-cde-json<br/>CDE registers"]
    DMS["haparchida-dms_ecm-json<br/>optional future external repo"]
    CARDS["native cards<br/>haparchida.card/1"]
    ADAPTER["hub adapters<br/>PDF / mail / IDS / SHACL"]
    HUB["haparchida-aec-orchestrator<br/>registry, export, bench, local AI"]
    CTX("--context feedback<br/>cde, ifc, vectorpdf")
    PDFMD -- "vector-drawing pages" --> VPDF
    CDE & IFC & VPDF --> CARDS
    PDFMD & OUTLOOK --> ADAPTER
    CARDS --> HUB
    ADAPTER --> HUB
    DMS -.-> HUB
    HUB --> CTX
    classDef me fill:#dbe4ff,stroke:#3b5bdb,stroke-width:3px
    classDef dev fill:#f8f9fa,stroke:#868e96,stroke-dasharray:5 5
    classDef step fill:#ffffff,stroke:#adb5bd
    class DMS dev
    class CARDS,ADAPTER,CTX step
    class VPDF me
```

How `haparchida-vectorpdf-json` relates to the others:

| With | What flows | State |
|---|---|---|
| [`haparchida-cde-json`](https://github.com/sw-83/haparchida-cde-json) | cde-json's `--link-workspace` links each drawing JSON to its container (by SHA-256, plan ID or file name) and compares the title-block status with the matching register revision | experimental (superseded by hub sync) |
| [`haparchida-pdf-markdown`](https://github.com/sw-83/haparchida-pdf-markdown) | pdf-markdown marks `vector-drawing` pages (`inspect`) and leaves them to vectorpdf-json; both write `_library/catalog.jsonl`, `nodes.csv` and `edges.csv`, with the same `edges.csv` columns | today |
| [`haparchida-ifc-json`](https://github.com/sw-83/haparchida-ifc-json) | model storeys, elevations and rooms against drawing levels and room stamps, compared in the orchestrator's `sync` | implemented |
| [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator) | vectorpdf-json writes its own `haparchida.card/1` file card (title block, rooms, elevations, area basis) and reads `_orchestrator/registry.json` back with `--context` | implemented |
<!-- series-map:end -->

#### Series Architecture & 6-Repository Static Analysis Snapshot

[![haparchida AEC Series — Architecture and 6-Repository Static Analysis Snapshot](https://raw.githubusercontent.com/sw-83/haparchida-aec-orchestrator/main/docs_repository_visualisation/series_analysis_snapshot.png)](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/docs_repository_visualisation)

| Scope | Direct links |
|---|---|
| **All 6 repositories** | [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator) · [`haparchida-cde-json`](https://github.com/sw-83/haparchida-cde-json) · [`haparchida-ifc-json`](https://github.com/sw-83/haparchida-ifc-json) · [`haparchida-vectorpdf-json`](https://github.com/sw-83/haparchida-vectorpdf-json) · [`haparchida-pdf-markdown`](https://github.com/sw-83/haparchida-pdf-markdown) · [`haparchida-outlook-markdown`](https://github.com/sw-83/haparchida-outlook-markdown) |
| **Hub main folders** | [`aec_orchestrator/contract/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/contract) · [`aec_orchestrator/sync/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/sync) · [`aec_orchestrator/adapters/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/adapters) · [`aec_orchestrator/agent_kit/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/agent_kit) · [`docs/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/docs) · [`docs_repository_visualisation/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/docs_repository_visualisation) |

For the full interactive offline page (2D Dependency Star Map, 3D Data-Flow Layers L0–L6, and filterable repository diagnosis), download [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator) and open `docs_repository_visualisation/index.html` in a browser.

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
│   ├── standards-and-testing.md  # Supported standards, tested and not tested
│   ├── test-results.md           # A recorded test run on plan sheets from an open model
│   ├── reference.md              # Details: design, scope, full output fields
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
│   ├── card_writer.py            # `haparchida.card/1` card for the orchestrator
│   ├── context.py                # Reads the orchestrator's registry (`--context`)
│   ├── contract/                 # Pinned copy of the card contract kit (do not edit)
│   ├── contract_pin.py           # Expected hash of that copy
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

Converting `<drawing>.pdf` writes:

| Output | Content |
| :--- | :--- |
| `<slug>.json` | the full record, schema `vectorpdf.drawing/1` ([`drawing_v1.schema.json`](vectorpdf_json/schemas/drawing_v1.schema.json)): observed metadata and discrepancies, quality audit, revision comparison, openCDE metadata, and per page the layers, zones, title block, legend, revisions, entities and hidden content |
| `<slug>.md` | an English Markdown briefing with YAML front matter and anchored tables |
| `<slug>.chunks.jsonl` | section-scoped chunks for RAG and search |
| `<slug>.card.json` | card for `haparchida-aec-orchestrator`, schema `haparchida.card/1`: title block, elevations and rooms with their evidence; local paths are removed |
| `_library/` | the cross-sheet graph: `catalog.jsonl`, `nodes.csv`, `edges.csv` |
| `_history/` | the revision ledger `revisions.jsonl` and its SQLite index |
| `assets/*.png` | optional zone crops (`--crops`) |

Every field is described in [docs/reference.md](docs/reference.md#output-files-and-fields).

---

## Quickstart & Usage

**Install** (Python 3.10+, core dependency `pypdf`; optional extras `.[pymupdf]` (AGPL-3.0, see [License & Attribution](#license--attribution)), `.[crops]`, `.[mcp]`, `.[dev]`):

```bash
pip install -e .
```

**Convert** one drawing or a folder (`python3 -m vectorpdf_json` works the same as `vectorpdf-json`):

```bash
vectorpdf-json convert path/to/drawings/ --out _output --history-dir _history --build-library
vectorpdf-json convert drawing.pdf --out _output --backend pypdf                          # only the Apache-2.0 backend
vectorpdf-json convert drawing.pdf --out _output --opencde-meta path/to/opencde_meta.json # CDE metadata from a sidecar
vectorpdf-json convert drawing.pdf --out _output --llm-assist --llm-model <model-id>      # opt-in review by a model on this computer
vectorpdf-json convert drawing.pdf --out _output --context path/to/project/_orchestrator/registry.json   # add what other sources know
```

`--generated-at <time>` or the environment variable `SOURCE_DATE_EPOCH` fixes the timestamp, so two runs on the same drawing give the same output.

**Compare revisions and read the history:**

```bash
vectorpdf-json diff Plan_RevB.pdf Plan_RevC.pdf
vectorpdf-json history --history-dir _history
```

**Serve the drawings to an AI assistant** (needs `.[mcp]`), and run the tests:

```bash
vectorpdf-json mcp --out _output --history-dir _history
python3 -m unittest discover -s tests -v
```

`vectorpdf-json convert --help` lists all options.

---

## Methodology, Provenance & Privacy

- **Deterministic Vector & OCG First:** Grounded in AEC vector-drawing research (Carrara et al., 2027, see [`CITATION.cff`](./CITATION.cff)), geometric primitives, PDF `/OCProperties` CAD layers, and `/ToUnicode` text coordinates are extracted deterministically before any optional LLM/VLM step.
- **Provenance:** filename, PDF `/Info` and on-sheet title-block values are kept side by side as observed; disagreements are listed in `discrepancies` and never overwritten.
- **Coordinate Normalization & Quarantine:** Page `/Rotate` (`0°/90°/180°/270°`) transforms are normalized into upright top-left `[0..1]` coordinates across both backends. Switched-off OCG layers (`/OFF`), off-sheet annotations, and micro-fonts (`< 1.5 pt`) are quarantined into `hidden_content`.
- **Network use:** conversion, history, diff and library building make no network calls. Two features are opt-in:
  - `--llm-assist` sends a review packet of the first page (filename, title block, legend, revision table, entities, discrepancies and revision changes) to an OpenAI-compatible server on your own computer, given by `--llm-url` (default: LM Studio). Only loopback addresses are accepted; any other address is refused before anything is sent. Numbers in the answer that do not appear on the sheet are flagged.
  - The read-only openCDE Documents API client (`cde_adapters/opencde.py`, for library use) sends `GET` requests only. `--opencde-meta` reads a local JSON file.
- **Credentials:** `OPENCDE_ACCESS_TOKEN` and `VECTORPDF_LLM_API_KEY` are read only from environment variables (see [`.env.example`](./.env.example)) and are never written to outputs.
- **Sanitization:** No external PDFs, personal paths, or credentials are stored in this repository. Tests use synthetic drawings generated by `tests/fixtures/make_synthetic_plans.py`. Title blocks of real drawings can contain names of people and companies, and PDF metadata can contain file paths. The JSON, Markdown and chunks keep such text as it is in the drawing (only the card removes local paths), so check the outputs before you share them.
- **Test results:** a recorded run on plan sheets drawn from the open Duplex Apartment model (CC BY 4.0), with all commands and backends, is in [docs/test-results.md](./docs/test-results.md).

---

## License & Attribution

Licensed under the **[Apache License, Version 2.0](LICENSE)** (`SPDX-License-Identifier: Apache-2.0`).

The core runtime dependency is `pypdf` (`BSD-3-Clause`). PyMuPDF (`AGPL-3.0-or-later`) is an optional backend that is not bundled; you install it yourself (`.[pymupdf]`) and are responsible for complying with its licence. The licences of all dependencies and of the benchmark sources evaluated locally are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). See [CHANGELOG.md](CHANGELOG.md) for the version history.

---

## Citation, Security & Contributing

- **Citation:** use GitHub's **Cite this repository** button (based on [`CITATION.cff`](CITATION.cff)). Archived on Zenodo: DOI [10.5281/zenodo.24952017](https://doi.org/10.5281/zenodo.24952017) (all versions; it resolves to the latest).
- **Security & privacy reporting:** see [`SECURITY.md`](SECURITY.md).
- **Issues & contributions:** bug reports and pull requests are welcome through GitHub Issues. Please never attach confidential construction drawings; reproduce the problem with a synthetic drawing (see `tests/fixtures/make_synthetic_plans.py`) or a public one. Run `python3 -m unittest discover -s tests` before opening a pull request.
