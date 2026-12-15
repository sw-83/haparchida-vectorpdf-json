# Supported Standards and Test Coverage

This document describes how **`haparchida-vectorpdf-json`** relates to European, international, and national AEC digitalisation standards, what has been verified through automated tests and open building sheets, and what has **not** yet been tested.

"Supported" means that the tool reads, writes or checks data of this kind. It is not a claim of conformance, certification or legal compliance.

## 1. European & International Standards Supported

| Standard / Regulation | Scope in `haparchida-vectorpdf-json` | Status |
| :--- | :--- | :--- |
| **ISO 7200 / DIN EN ISO 7200** (Technical Drawing Title Blocks) | Zone-constrained title-block extraction (`title_block` + legacy `plankopf` alias) for plan ID, revision, status, scale, issue date, and author/discipline metadata across EN/DE/FR/NL/IT/ES keywords. | Supported |
| **ISO 19650-2** (Container Naming & Revision Control) | Parses 7-field ISO 19650 plan IDs and filename revision candidates, keeps filename / PDF `/Info` / title-block values side by side without silent overwrite, and writes native `<slug>.card.json` (`haparchida.card/1`). | Supported |
| **ISO 9836** (Floor Area Measurement Basis) | Detects and preserves area basis tokens (`NRF`, `NGF`, `BGF`, `GIA`, `NIA`, `IPMS`, `BVO`, `GBO`, `HNF`, `SHON`, `SDP`, `SU`) next to room areas. | Supported |
| **buildingSMART openCDE Documents API** | Optional `--opencde-meta` sidecar ingestion linking drawings to CDE document/version IDs. | Supported |
| **PDF 1.5+ Optional Content Groups (ISO 32000 OCG)** | Extracts CAD layer hierarchy and quarantines text on switched-off layers or outside the MediaBox so hidden/draft annotations never silently enter observed values. | Supported |
| **EU AI Act Art. 14 & Data Sovereignty** | Deterministic extraction by default (zero LLM); opt-in `--llm-assist` enforces loopback-only endpoints (`127.0.0.1` / `::1` / `localhost`, blocking remote HTTP redirects) and flags any uncorroborated numeric claim. | Design aim, no conformance claim |

## 2. National Drawing Conventions Supported

| Jurisdiction | National Standard / Drawing Convention | What `haparchida-vectorpdf-json` reads |
| :--- | :--- | :--- |
| **Germany (DE)** | **DIN 1356-1**, **DIN 277**, **DIN EN ISO 7200**, **DHHN2016 / ü. NHN** | Legend parsing (`DIN 1356`), `Plankopf` labels, `OKFF`/`OKRF`/`UKRD` + `ü. NHN`/`ü. NN` elevation datums, `NRF`/`BGF`/`NGF`/`HNF` area labels, `EG`/`1. OG`/`UG`/`DG` storey labels. |
| **United Kingdom (UK)** | **BS 1192 / ISO 19650-2 UK NA**, **RICS IPMS / GIA / NIA**, **ODN / AOD** | `FFL`/`SSL`, `GIA`/`NIA`/`IPMS`, `ODN`/`AOD` datum recognition, UK title-block keys. |
| **France (FR)** | **NF / XP P07-150**, **SHON / SDP / SU**, **NGF / IGN69** | French title-block & legend keywords (`Légende`, `Indice`, `Échelle`, `Plan de niveau`), `RDC`/`R+1`/`R-1`, `NGF`/`IGN69` datums. |
| **Netherlands (NL)** | **NEN 2580 (BVO / GBO)**, **NL-ILS**, **NAP** | Dutch title-block & legend keywords (`Legenda`, `Revisie`, `Schaal`, `Plattegrond`), `Begane Grond`, `BVO`/`GBO`, `NAP` datum. |
| **Switzerland (CH) & Austria (AT)** | **SIA 400 / m ü. M.**, **ÖNORM / m ü. A.** | `m ü. M.` and `m ü. A.` elevation datums, DACH drawing conventions. |
| **Italy (IT) & Spain (ES)** | **UNI / UNE drawing labels** | Italian & Spanish title-block/legend keywords (`Legenda`/`Leyenda`, `Scala`/`Escala`, `Pianta`/`Planta`, `Piano Terra`/`Planta Baja`). |

## 3. What Has Been Tested (Verified)

| Area | Verification Method | Result |
| :--- | :--- | :--- |
| **Dual Extraction Backends (`pypdf` core + optional `PyMuPDF`)** | Automated tests on synthetic vector PDFs (title blocks, OCG layers, legends, stacked room stamps, revision tables, elevation datums). | Covered by the automated tests |
| **Chronological History & Revision Diff Engine** | Append-only `revisions.jsonl` + SQLite index + entity-level `diff` (`room_changes`, `dimension_changes`, `undocumented_changes`). | Verified |
| **Native Card Writer & `--context` Feedback Loop** | Native `<slug>.card.json` validated against `haparchida.card/1` (kit `1f48ec556406`); `--context` non-destructive fills & 0-echo check. | Verified |
| **Open Building Floor Plans (Duplex Apartment)** | Room stamps on plan sheets drawn from the open model, compared with the model's `IfcSpace` records and the CDE register in `haparchida-aec-orchestrator`. | Verified |
| **Loopback-Only LLM Guard & Numeric Verification** | Unit tests verifying non-loopback URL rejection and uncorroborated number flagging. | Verified |

## 4. What Has NOT Been Tested / Known Limitations

| Area | Status | Notes / Risk |
| :--- | :--- | :--- |
| **Scanned / Rasterized Drawings (No Vector Text Layer)** | Out of scope by design | Raster-only scans or outlined CAD fonts without text objects are flagged (`outlined_text` / audit warning), not OCR-reconstructed into CAD entities. |
| **Native `.dwg` / `.dxf` CAD Files** | Explicitly rejected | `.dwg` files are refused with a clear error; export version-controlled vector PDFs first. |
| **Large Multi-Discipline Real-World European Sheet Sets (FR / NL / IT / ES)** | Synthetic multilingual fixtures only | FR/NL/IT/ES title-block, area, and datum rules are unit-tested on synthetic fixtures, not yet benchmarked on real commercial CAD plots from France, Netherlands, Italy, or Spain. |
| **Live Local LLM Review (`--llm-assist`)** | One live run | Prompt payload builder, loopback guard, and numeric checker are tested offline; one sheet was reviewed by a local model in LM Studio (2026-12-15). The quality of the summary depends on the model and was not scored. |
| **Windows & Linux Runtime Execution** | Developed & tested on macOS | Pure Python code is portable, but test runs have only executed on macOS. |
