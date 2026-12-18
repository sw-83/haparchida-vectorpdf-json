# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the bugs found in the review before release 0.3.0. All drawings are invented."""

from __future__ import annotations

import copy
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from tests.test_card_data_fixes import LINES, make_pdf, text
from vectorpdf_json.backends import pymupdf_available
from vectorpdf_json.cde_adapters.opencde import OpenCDEClient
from vectorpdf_json.converter import convert_pdf, diff_pdfs
from vectorpdf_json.diff_engine import build_semantic_snapshot, compute_snapshot_diff
from vectorpdf_json.entities import find_area
from vectorpdf_json.library import build_library
from vectorpdf_json.mcp_server import tool_diff_revisions


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class Areas(unittest.TestCase):
    def test_a_number_before_the_area_is_not_part_of_it(self) -> None:
        cases = {"Wohnung 3 120,00 m²": "120.00", "Raum 101 245,00 m²": "245.00", "WE 12 100 m²": "100", "Büro 2 150 m²": "150",
                 "1 234,50 m²": "1234.50", "NUF 1 234,50 m²": "1234.50", "Fläche: 1 234,50 m²": "1234.50", "Halle 1\u00a0234,50 m²": "1234.50",
                 "Halle 1.234,50 m²": "1234.50", "Haus A 101 245,00 m²": "245.00", "Area 1 234,50 m²": None, "Büro 24,50 m²": "24.50"}
        for txt, area in cases.items():
            with self.subTest(txt=txt):
                self.assertEqual(find_area(txt), area)


class Dimensions(Folder):
    """60 dimensions on a sheet; the 50th changes."""

    def sheet(self, name: str, changed: str) -> Path:
        values = [f"{n}.25 m" for n in range(10, 70)]
        values[50] = changed
        return make_pdf(self.dir / name, LINES + "".join(text(60 + 150 * (n % 8), 1100 - 40 * (n // 8), v) for n, v in enumerate(values)))

    def changes(self, diff: dict) -> list[tuple[str, str]]:
        return [(c["change"], c["value"]) for c in diff["dimension_changes"]]

    def test_every_dimension_is_compared(self) -> None:
        a, b = self.sheet("a.pdf", "61.50 m"), self.sheet("b.pdf", "62.75 m")
        want = [("added", "62.75 m"), ("removed", "61.50 m")]
        self.assertEqual(self.changes(diff_pdfs(a, b, backend="pypdf")["diff"]), want)
        ids = [convert_pdf(p, out_dir=self.dir / "out", backend="pypdf")[0].doc_id for p in (a, b)]
        self.assertEqual(self.changes(tool_diff_revisions(self.dir / "out", *ids)), want)

    def test_files_of_an_earlier_version_are_compared_as_before(self) -> None:
        a, b = self.sheet("a.pdf", "61.50 m"), self.sheet("b.pdf", "62.75 m")
        ids = [convert_pdf(p, out_dir=self.dir / "out", backend="pypdf")[0].doc_id for p in (a, b)]
        record = self.dir / "out" / "a.json"
        data = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual(len(data["pages"][0]["entities"]["dimensions_sample"]), 40)
        del data["pages"][0]["entities"]["dimension_values"]           # as version 0.2.0 wrote it
        record.write_text(json.dumps(data), encoding="utf-8")
        diff = tool_diff_revisions(self.dir / "out", *ids)
        self.assertEqual(self.changes(diff), [])
        self.assertTrue(any("first 40 dimensions" in n for n in diff["notes"]), diff["notes"])

    def test_a_history_of_an_earlier_version(self) -> None:
        a, b = (build_semantic_snapshot(convert_pdf(self.sheet(n, v), backend="pypdf")[0]) for n, v in (("a.pdf", "61.50 m"), ("b.pdf", "62.75 m")))
        old = copy.deepcopy(a)
        old["dimensions"] = sorted(a["dimensions_sample"])             # version 0.2.0 kept only the sample
        del old["dimensions_sample"], old["dimensions_complete"]
        comp = compute_snapshot_diff(old, b)
        self.assertEqual(comp.dimension_changes, [])
        self.assertTrue(any("first 40 dimensions" in n for n in comp.notes))


class Rooms(unittest.TestCase):
    def snap(self, *rooms: tuple) -> dict:
        return {"rooms": [{"room_id": i, "name": n, "area_m2": a, "bbox_norm": [x, y, x + 0.05, y + 0.02]} for i, n, a, x, y in rooms]}

    def test_rooms_with_the_same_name(self) -> None:
        a = self.snap((None, "Bedroom", "12.0", 0.1, 0.1), (None, "Bedroom", "14.0", 0.6, 0.1), (None, "Bedroom", "9.0", 0.1, 0.7))
        b = self.snap((None, "Bedroom", "14.0", 0.61, 0.1), (None, "Bedroom", "13.5", 0.11, 0.1))
        changes = compute_snapshot_diff(a, b).room_changes
        self.assertEqual([(c["change"], c.get("previous_area_m2"), c.get("current_area_m2"), c.get("area_delta_m2")) for c in changes],
                         [("removed", None, None, None), ("modified", "12.0", "13.5", 1.5)])
        self.assertEqual(changes[0]["room"]["area_m2"], "9.0")
        self.assertEqual(changes[1]["bbox_norm"][0], 0.11)

    def test_the_number_counts_before_the_position(self) -> None:
        a = self.snap(("1.01", "Office", "12.0", 0.1, 0.1), ("1.02", "Office", "14.0", 0.6, 0.1))
        b = self.snap(("1.02", "Office", "14.0", 0.1, 0.1), ("1.01", "Office", "12.5", 0.6, 0.1))
        changes = compute_snapshot_diff(a, b).room_changes
        self.assertEqual([(c["room_key"], c["area_delta_m2"]) for c in changes], [("1.01", 0.5)])


class OutsideTheSheet(Folder):
    @unittest.skipUnless(pymupdf_available(), "needs PyMuPDF")
    def test_text_outside_the_sheet_is_listed(self) -> None:
        pdf = make_pdf(self.dir / "a.pdf", LINES + text(100, 100, "Plan A") + text(2500, 100, "Old note"))
        for backend in ("pypdf", "dual", "pymupdf"):
            with self.subTest(backend=backend):
                page = convert_pdf(pdf, backend=backend)[0].pages[0]
                self.assertEqual([(h["text"], h["reason"]) for h in page.hidden_content], [("Old note", "off_page")])
                self.assertNotIn("Old note", page.all_visible_text_lines)


class SheetReferences(Folder):
    def links(self, *notes: str) -> set[tuple[str, str]]:
        out = self.dir / "out"
        for n, note in enumerate(notes):
            make_pdf(self.dir / f"A10{n}.pdf", LINES + text(300, 600, note))
            convert_pdf(self.dir / f"A10{n}.pdf", out_dir=out, backend="pypdf")
        names = {json.loads(p.read_text(encoding="utf-8"))["doc_id"]: p.stem for p in out.glob("A10?.json")}
        return {(names[e["source"]], names[e["target"]]) for e in build_library(out)["edges"] if e["type"] == "references_plan"}

    def test_see_sheet(self) -> None:
        self.assertEqual(self.links("See sheet A101", "siehe Plan A102", "Section A"), {("A100", "A101"), ("A101", "A102")})

    def test_a_short_number_is_no_plan_number(self) -> None:
        self.assertEqual(self.links("See sheet 1", "-", "-"), set())


class Redirect(unittest.TestCase):
    """The access token stays with the host it was given for."""

    def serve(self, target: str = "") -> tuple[str, list]:
        seen: list = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                seen.append(self.headers.get("Authorization"))
                go = target if self.path != "/moved" else ""
                self.send_response(302 if go else 200)
                if go:
                    self.send_header("Location", go)
                self.end_headers()
                if not go:
                    self.wfile.write(b'{"document_id": "D"}')

            def log_message(self, *args) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}", seen

    def test_token(self) -> None:
        with mock.patch.dict(os.environ, {"OPENCDE_ACCESS_TOKEN": "t"}):
            for path in ("/doc", None):
                other, seen_other = self.serve()
                first, seen_first = self.serve(other + "/x")
                self.assertEqual(OpenCDEClient(first).get_document_metadata(path or first + "/doc")["document_id"], "D")
                self.assertEqual((seen_first, seen_other), (["Bearer t"], [None]))
            same, seen_same = self.serve("/moved")
            OpenCDEClient(same).get_document_metadata("/doc")
            self.assertEqual(seen_same, ["Bearer t", "Bearer t"])


if __name__ == "__main__":
    unittest.main()
