# Open-Access Architectural Vector PDF Benchmark Catalog

This catalog tracks **open-access, public-domain, and Apache-2.0-compatible architectural vector PDF benchmarks** used for try-and-fail evaluation of `haparchida-vectorpdf-json`.

No external third-party benchmark PDFs are bundled in this repository (and non-commercial-only datasets are excluded to preserve clean `Apache-2.0` compatibility). For zero-network automated CI testing, see [`tests/fixtures/make_synthetic_plans.py`](../tests/fixtures/make_synthetic_plans.py).

---

## 1. External Open-Access & Public-Domain Benchmarks

| ID | Source / Collection | Drawing Type | Upstream License | Evaluation Focus |
| :--- | :--- | :--- | :--- | :--- |
| **B1** | **Library of Congress — HABS / HAER Architectural Drawings** (`https://www.loc.gov/collections/historic-american-buildings-survey-engineering-record-landscape-survey/`) | Multi-view measured architectural drawings (floor plans, sections, elevations, construction details) | `CC0-1.0` (US Federal Public Domain) | Real architectural sheet layouts with formal title blocks, scale bars, section callouts, north arrows, and mixed text/vector strokes. |
| **B2** | **`amareshhebbar/plyscope` (`examples/sample_structural.pdf`)** (`https://github.com/amareshhebbar/plyscope`) | 4-page DIN A3 CAD-exported structural general arrangement & beam section set with 11 PDF OCG layers | `MIT` | Multi-page CAD OCG layer classification (`S GRID`, `S DIM`, `S HATCH`, `S REBAR`, `TITLEBLOCK`, `DEFPOINTS`), grid axes, metric scales, and beam dimensions. |
| **B3** | **`jasoncobra3/Floorplan-Dimractor` (`data/input/*.pdf`)** (`https://github.com/jasoncobra3/Floorplan-Dimractor`) | US Letter & Arch B residential architectural floor plan sets (1-page and 8-page `/Rotate 90` CAD sets) | Open GitHub reference | Rotated `/Rotate 90` coordinate normalization, `/ToUnicode` CMap decoding in `pypdf`, co-linear rotated text merging, room schedules, and compound imperial dimensions (`27'6" X 12'0"`). |
| **B4** | **Zenodo Record `21908146` (`S5_author_validated_reference_annotation.pdf`)** (`https://doi.org/10.5281/zenodo.21908146`) | 1-page DIN A4 embedded raster plan | `CC-BY-4.0` | **Negative test:** verifies `is_vector_drawing: false` (`audit_status: non_vector_handoff`) with zero fabricated vector geometry. |

---

## 2. Offline Synthetic Vector PDF Benchmark Suite (Included)

`tests/fixtures/make_synthetic_plans.py` generates **4 deterministic vector PDF drawings** in pure Python (`pypdf`) with genuine PDF 1.5 `/OCProperties` CAD layers:

1. **`PRJ01-ARC-B1-01-GR-0101_RevB.pdf`** — DIN A1 Floor Plan (`1:100`, Rev B) with 6 CAD OCG layers, `Plankopf`, `Legende`, `Änderungsindex`, and `Raumstempel`.
2. **`PRJ01-ARC-B1-01-GR-0101_RevC.pdf`** — Chronological successor (`Rev C`) with modified room area (`18.40 → 21.20 m²`), updated door fire rating (`T30 → T30-RS`), revision cloud, and undocumented dimension change (`3.45 → 3.55 m`).
3. **`2026-11-20_PRJ01-ARC-B1-01-GR-0101_IndexC.pdf`** — Edge-case sheet testing **human error resilience** (filename `IndexC` vs. on-sheet `Rev B`), rotated landscape (`/Rotate 90`), and switched-off hidden OCG layer (`A-INTERNAL-SCRATCH`).
4. **`PRJ01-ARC-B1-01-DT-0404_RevA.pdf`** — English ISO 19650 multi-scale detail sheet (`DIN A3`, `1:20` & `1:5`).

---

## 3. Measured Evaluation Log (Post-Debug Multi-Backend Verification)

| Benchmark PDF | Pages & Format | `pypdf` Core (Apache-2.0) | `dual` (`pypdf` + optional `pymupdf`) | Debugging Milestones Verified |
| :--- | :--- | :--- | :--- | :--- |
| **`House_Floor_Plans_02.pdf`** | 8p `Arch B` (`/Rotate 90`) | `Vector=True`, 9 rooms, **130 imperial dims**, `Preliminary` status | `Vector=True`, **11 rooms, 131 dims**, `cov=0.9932`, **`audit=verified`** (0 false `off_page` spans) | Fixed `page.rotation_matrix` bbox transform in `pymupdf` (eliminated 1,041 false `off_page` spans) and `/ToUnicode` `visitor_text` decoding in `pypdf`. |
| **`Plyscope_sample_structural.pdf`** | 4p `DIN A3` (11 OCGs) | `Vector=True`, `S 01`, `Rev 0`, `1:100`, 9 grid axes, 8 dims, **`audit=verified`** | `Vector=True`, `S 01`, `Rev 0`, `1:100`, 9 grid axes, 8 dims, `cov=1.0`, **`audit=verified`** | Both backends extract identical `Plankopf`, 11 OCG layers, grid axes `1–5`/`A–D`, and notes. |
| **`Floorplan_Dimractor_01.pdf`** | 1p `US Letter` | `Vector=True`, **17 rooms, 32 dims**, **`audit=verified`** | `Vector=True`, **17 rooms, 32 dims**, `cov=0.8491`, `audit=verified_with_warnings` | Co-linear rotated glyph merging in `pypdf` raised room recall from `1 → 17` (matching `pymupdf` 100%); substring parser raised dims `0 → 32`. |
| **`zenodo_21908146_S5_reference_plan.pdf`** | 1p `DIN A4` (raster) | `Vector=False`, `audit=non_vector_handoff` | `Vector=False`, `audit=non_vector_handoff` | Negative raster check passes identically on all backends. |
