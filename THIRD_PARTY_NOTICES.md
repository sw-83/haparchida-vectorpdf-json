# Third-Party Notices & Attributions

`haparchida-vectorpdf-json` is licensed under the **Apache License, Version 2.0** (`Apache-2.0`).

## 1. Core Runtime Dependencies

- **`pypdf`** — Used as direct core runtime dependency for PDF `/OCProperties`, `/Info`, sheet geometry, and content-stream vector/text inspection; Author: Mathieu Fenniak and pypdf contributors; URL: `https://github.com/py-pdf/pypdf`; License: `BSD-3-Clause`.

## 2. Optional, Unbundled User-Installed Plugins

These packages are **not bundled** in this repository and are **not required** for core execution:

- **`PyMuPDF` (`fitz`)** — Optional high-speed vector geometry, `get_texttrace()`, and PNG crop backend (`--backend dual` / `--backend pymupdf`); Holder: Artifex Software, Inc.; URL: `https://github.com/pymupdf/PyMuPDF`; License: `AGPL-3.0-or-later` (or commercial license from Artifex). Users who install PyMuPDF separately are responsible for complying with its license terms.
- **`Pillow` (`PIL`)** — Optional image handling extra; Holder: Jeffrey A. Clark and contributors; URL: `https://github.com/python-pillow/Pillow`; License: `MIT-CMU`.
- **`mcp`** — Optional stdio Model Context Protocol SDK (`vectorpdf-json mcp`); Holder: Anthropic, PBC and contributors; URL: `https://github.com/modelcontextprotocol/python-sdk`; License: `MIT`.

## 3. External Benchmark Sources (Not Bundled)

No third-party benchmark PDFs are distributed in this repository. External open-access files evaluated locally during development (documented in `benchmarks/BENCHMARKS.md`) include:

- **`amareshhebbar/plyscope`** — Open-source CAD OCG PDF sample (`examples/sample_structural.pdf`) evaluated locally; Author: Amaresh Hebbar; URL: `https://github.com/amareshhebbar/plyscope`; License: `MIT`.
- **`jasoncobra3/Floorplan-Dimractor`** — Open-source floorplan vector PDF samples evaluated locally; Author: jasoncobra3; URL: `https://github.com/jasoncobra3/Floorplan-Dimractor`; License: `MIT` (public repository reference).
- **Zenodo Record `21908146`** — *Emergent Architectural Drawing Literacy in General-Purpose GPT Systems* (evaluated locally as a raster-only negative test); URL: `https://doi.org/10.5281/zenodo.21908146`; License: `CC-BY-4.0`.
- **Library of Congress HABS / HAER Collection** — Historic American Buildings Survey & Engineering Record measured architectural drawings; URL: `https://www.loc.gov/collections/historic-american-buildings-survey-engineering-record-landscape-survey/`; License: `CC0-1.0` (US Federal Public Domain).

Open dataset used for the recorded test run in `docs/test-results.md` (not included in this repository):

- **Duplex Apartment** — Attribution: BSI (2020) "Duplex Apartment Test Files," buildingSMART International. URL: `https://github.com/buildingsmart-community/Community-Sample-Test-Files`; License: `CC-BY-4.0`. Changes made: vector plan sheets were drawn from its architecture model for the test; the sheets are not included either.
