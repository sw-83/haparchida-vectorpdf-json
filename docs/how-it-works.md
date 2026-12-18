# How haparchida-vectorpdf-json works

This page explains what happens between a drawing PDF and the files that `vectorpdf-json convert` writes. The picture is the quick overview; the sections after it show the order of the steps, how a drawing is compared with its earlier revisions, and what the two extraction backends do.

![Overview of haparchida-vectorpdf-json: a vector drawing PDF is fingerprinted and extracted, the sheet is analyzed, observed values are kept side by side and disagreements flagged, the drawing is compared with its earlier revision and appended to the history, an optional LLM review checks numbers, and the JSON, a Markdown briefing and RAG chunks are written.](overview.svg)

Vector version: [overview.svg](overview.svg). Raster version: [overview.png](overview.png) (2400 × 1710 pixels).

> **Reading the picture:** solid blue steps always run (history can be switched off), and dashed steps need a flag. Everything shown exists in version 0.3.0.

---

## 1. The steps in order

```mermaid
flowchart TD
    A["Drawing PDF"] --> B{".dwg file?"}
    B -- yes --> B1["rejected: out of scope"]
    B -- no --> C["1 Fingerprint and extract<br/>SHA-256, document ID, layers, text, vectors"]
    C --> D["2 Analyze the sheet<br/>zones, title block, legend, revisions,<br/>rooms, dimensions, grids"]
    D --> E["3 Observe, flag and audit<br/>values side by side, disagreements flagged,<br/>hidden content quarantined"]
    E --> F{"history on?<br/>(default; off: --no-history)"}
    F -- yes --> G["4 Compare with the previous revision<br/>and append the snapshot (section 2)"]
    F -- no --> H{"--llm-assist?"}
    G --> H
    H -- yes --> I["5 LLM review and numeric check<br/>(a failure only adds a warning)"]
    H -- no --> J["6 Validate against the schema<br/>and write the files"]
    I --> J
    J --> K{"--build-library?"}
    K -- yes --> L["7 Build _library/"]
    K -- no --> M["done"]
    L --> M
```

1. **Fingerprint and extract.** The file's SHA-256 gives the document ID (its first 12 characters). Extraction uses `pypdf`, or `pypdf` plus the optional PyMuPDF if it is installed (`--backend auto`). See section 3.
2. **Analyze the sheet.** The page is divided into zones (title block, legend, revision table, notes, drawing body). The title block (Plankopf), the legend (Legende), the revision index (Änderungsindex) with revision clouds, and the drawing entities (rooms, metric and imperial dimensions, elevations, grid axes, cross-references) are read.
3. **Observe, flag and audit.** The file name, the PDF `/Info` and the values on the sheet are kept as observed, side by side. Disagreements are listed in `discrepancies` and never overwritten. Text on switched-off layers, outside the sheet or in micro-fonts (below 1.5 pt) goes to `hidden_content`. A deterministic audit rates how readable the drawing is. With `--opencde-meta` an openCDE JSON sidecar is attached.
4. **Compare with history.** See section 2.
5. **LLM review (`--llm-assist`).** A review packet of the first page goes to the OpenAI-compatible server you name (default: LM Studio on your own computer). Numbers in the answer that do not appear on the sheet are flagged.
6. **Validate and write.** The record is checked against the `vectorpdf.drawing/1` schema; problems become warnings. Then `<slug>.json`, `<slug>.md`, `<slug>.chunks.jsonl` and `<slug>.card.json` are written, and with `--crops` and PyMuPDF the zone crops in `assets/`.
7. **Cross-sheet graph (`--build-library`).** Links drawings and revisions across the folder into `_library/`.

`vectorpdf-json diff A.pdf B.pdf` compares two files directly and leaves the history alone.

---

## 2. Revision history and diff

The history is kept per logical plan. Its ID is a best guess: the plan ID printed on the sheet, otherwise the one in the file name, otherwise the file name without its revision suffix and date. It is used only to group snapshots and never replaces what was observed. Every snapshot is stored once per file hash.

```mermaid
flowchart TD
    N["New drawing<br/>plan ID and SHA-256"] --> Q["Look up the snapshots of the same plan<br/>in _history/"]
    Q --> E{"any earlier snapshot?"}
    E -- no --> F["first snapshot:<br/>it becomes the baseline"]
    E -- yes --> G{"one with a different SHA-256?"}
    G -- no --> H["the same file was recorded before:<br/>a note only, nothing is appended"]
    G -- yes --> I["diff against the latest such snapshot:<br/>room areas, legend, dimensions, layers, revision metadata"]
    I --> J["flag changes that no revision description explains"]
    F --> K["append the snapshot<br/>revisions.jsonl and drawing_history.db"]
    J --> K
```

- **Convert revisions in order.** The comparison partner is the most recently recorded snapshot of the same plan with a different file, not the revision with the next letter. If you convert an older revision after a newer one, it is compared with the newer one.
- **Append-only:** `_history/revisions.jsonl` is the record; the SQLite file `drawing_history.db` is an index for queries (`vectorpdf-json history`).
- **What counts as a change:** differences in rooms (including area changes), legend entries, dimensions and layers. Dimension changes that no revision description explains are reported as possibly undocumented.

---

## 3. The two extraction backends

| Backend | Licence | What it does |
|---|---|---|
| **pypdf** (the core, always available) | BSD-3-Clause | Layer (optional content group) catalog, switched-off layers, text with `/ToUnicode` decoding, vector primitive summaries |
| **PyMuPDF** (optional, `pip install ".[pymupdf]"`) | AGPL-3.0-or-later | Faster geometry, a text-trace audit that flags outlined CAD text, and PNG zone crops |

`--backend auto` uses both (`dual`) when PyMuPDF is installed and `pypdf` alone otherwise; `--backend pypdf` forces the core. PyMuPDF is not bundled and not a dependency: you install it yourself and are responsible for its licence.

---

## 4. Which file to open first

| You want | Open |
|---|---|
| A briefing for people and AI | `<slug>.md` |
| The complete structured record | `<slug>.json` (`vectorpdf.drawing/1`) |
| The card for `haparchida-aec-orchestrator` | `<slug>.card.json` (`haparchida.card/1`) |
| How a drawing changed over time | `vectorpdf-json history --history-dir _history`, or `chronological_comparison` in the JSON |
| Links between drawings | `_library/nodes.csv` and `_library/edges.csv` |

The full list of outputs is in the [README](../README.md#data-schema--output-format).

---

## 5. How it fits the haparchida series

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
