# haparchida-vectorpdf-json: test results on drawings derived from an open building model

This page records one test run of `haparchida-vectorpdf-json` on vector plan sheets derived from an openly licensed building model. It lists what was run, what came out, and what the run does not show. The sheets and the outputs are not part of this repository.

- **Date:** 2026-12-15 with the release code (first run 2026-12-11). The MCP server section is from the first run and was not repeated.
- **Version:** `haparchida-vectorpdf-json` 0.2.0
- **Repeated:** 2026-12-16 with the release code of 0.3.0. All conversion commands ended with the expected exit code, and the cards of these sheets hold the same values as with 0.2.0. The tables below are from the run with 0.2.0.
- **Environment:** macOS 27.2, Python 3.13.11, pypdf 7.3.1, PyMuPDF 2.2 (MuPDF 1.28.6). The `--llm-assist` run used a local model served by LM Studio.

## Dataset

The source is the **Duplex Apartment** architecture model: BSI (2020) "Duplex Apartment Test Files," buildingSMART International, CC BY 4.0, <https://github.com/buildingsmart-community/Community-Sample-Test-Files>.

The Duplex has no drawing PDFs, so test sheets were **derived** from the model for this run:

- three A1 vector sheets at 1:50, drawn from the `IfcSpace`, `IfcWall` and `IfcDoor` footprints: Level 1 at revisions P01 and P02, Level 2 at P01;
- each sheet has the room stamps (number, name, net area from the model), a title block with an ISO 19650 container ID, a legend and a revision table;
- the content sits on six optional-content layers: `A-WALL-CUT`, `A-AREA-OUTLINE`, `A-DOOR`, `A-ROOM-STAMP`, `G-ANNO-TITLE`, `G-REV-CLOUD`; the title block and the revision table share `G-ANNO-TITLE`;
- revision P02 of Level 1 changes one value on purpose: room A102 shows 32.50 m² instead of the model's 30.14 m², with a revision cloud and a revision-table row.

These are changed (derived) works of the CC BY source. They are drawn by a script, not exported from a CAD tool.

## How to repeat it

```bash
vectorpdf-json convert path/to/drawings --out out/main --history-dir out/_history --backend auto --build-library --crops
vectorpdf-json convert path/to/drawings --out out/pypdf --no-history --backend pypdf      # also: pymupdf, dual
vectorpdf-json convert path/to/sheet_P02.pdf --out out/meta --no-history --opencde-meta sidecar.json
vectorpdf-json convert path/to/sheet.pdf --out out/llm --no-history --llm-assist        # needs a local OpenAI-compatible server
vectorpdf-json history --history-dir out/_history --plan DUP-ARC-ZZ-01-DR-A-0101 --json
vectorpdf-json diff --backend auto path/to/sheet_P01.pdf path/to/sheet_P02.pdf
vectorpdf-json library out/main
```

## Results: rooms and title block

Rooms read from each sheet, compared with the `IfcSpace` records of the model (number, name and net floor area).

| Sheet | Backends | Rooms found | Names correct | Areas equal to the model | Extra rooms |
| :--- | :--- | ---: | ---: | ---: | ---: |
| Level 1, P01 | auto, pypdf, pymupdf, dual | 10 / 10 | 10 | 10 | 0 |
| Level 1, P02 | auto, pypdf, pymupdf, dual | 10 / 10 | 10 | 9 (A102: 32.50 instead of 30.14, as drawn) | 0 |
| Level 2, P01 | auto, pypdf, pymupdf, dual | 10 / 10 | 10 | 10 | 0 |

For every sheet the title block gave the container ID, revision, issue date, status, scale 1:50 and the plan type. The six layers were listed for each page, and the four zones (title block, legend, revision table, drawing body) were found. The revision table of P02 has two rows (P01, P02), and its revision cloud was found.

## Results: commands

All 12 runs ended with the expected exit code.

| Command | Result |
| :--- | :--- |
| `convert` (folder, `--backend auto --build-library --crops`) | 3 sheets; library with 3 catalog rows, 3 nodes, 4 edges; one card per sheet; 1.0 s |
| `convert --backend pypdf` / `pymupdf` / `dual` | the same rooms and title-block fields with each backend; 0.4 to 0.6 s |
| `convert --opencde-meta` | the sidecar's document ID, version ID, status, title, date and author in the record's `open_cde` block |
| `convert --llm-assist` | an `llm_review` summary from the local model; 26.8 s for one sheet; the number check marked the summary as not verified, because the model cited one number that is not on the sheet |
| `history`, `history --plan … --json` | one line per ingested sheet (3); the P01 → P02 timeline of one container ID |
| `diff` P01 → P02 (`auto`, `pypdf`) | room A102 modified, 30.14 → 32.50 m² (Δ 2.36); revision and issue date changed in the title block; the new revision-table row and cloud as added text |
| `library` | library summary |
| `convert` on a missing file | exit code 1 with a message |

## Results: MCP server

`vectorpdf-json mcp` was started over stdio and each of its 6 tools was called once: `list_plans`, `get_plan_summary`, `query_legend`, `query_rooms`, `get_revision_timeline`, `diff_revisions`. None returned an error.

## Defects found and fixed

**Found in the first run.** With the title block and the revision table on one shared layer, the title-block zone started at the first text on that layer, which was the top row of the revision table. The revision rows were then read as part of the drawing body, so the text "Living room A102 enlarged" became an extra room and the diff reported a wrong change. The zone now starts at the title-block fields themselves. The case is covered by the automated test `test_shared_title_layer_keeps_revision_rows_out_of_rooms`; the results above are from after the fix.

**Found before the release (2026-12-15), on a synthetic rotated sheet.** When the legend and the title-block headings start at the same height, the legend zone has no height, but with PyMuPDF it still claimed every text on that line, and the room stamp there was lost. A zone without height now claims nothing. The case is covered by `TestRotatedSheetRooms`; the Duplex sheets are not rotated and give the same zones before and after this fix.

## Limits

- Three sheets of one building, drawn by a script with clean text and layers. Sheets exported from CAD tools (with outlined text, hatches, xrefs, missing layers or scanned stamps) are harder and were not part of this run.
- Room areas are read from the room stamps, not measured from the outlines.
- One run on one machine (macOS). Windows and Linux were not tested in this run.
- The `--llm-assist` text depends on the local model and is not deterministic; it is a review aid, not a result.
