# SPDX-License-Identifier: Apache-2.0
"""Regression tests for bugs found during multi-backend & real-PDF debugging."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf
from vectorpdf_json.backends import pymupdf_available
from vectorpdf_json.backends.pypdf_backend import _merge_colinear_fragments
from vectorpdf_json.cli import main as cli_main
from vectorpdf_json.library import build_library
from vectorpdf_json.zoning import segment_sheet_zones
from vectorpdf_json.models import TextSpan


class TestRegressionDebug(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_rotated_page_has_zero_false_off_page_spans(self) -> None:
        for mode in (["pypdf", "pymupdf", "dual"] if pymupdf_available() else ["pypdf"]):
            doc, _ = convert_pdf(self.fixtures["mismatch_rotated"], backend=mode)
            off_page = [
                h for h in doc.pages[0].hidden_content if h.get("reason") == "off_page"
            ]
            self.assertEqual(off_page, [], f"Backend {mode} produced false off_page spans on /Rotate 90 sheet")

    def test_pypdf_colinear_fragment_merging(self) -> None:
        # Simulate vertical 90-deg CAD label split across 3 Tj operations: 'PA' + 'N' + 'TRY'
        frags = [
            {"text": "PA", "tx": 295.0, "ty": 250.0, "end_tx": 295.0, "end_ty": 258.0, "ux": 0.0, "uy": 1.0, "eff_size": 8.0, "font": "F1"},
            {"text": "N", "tx": 295.0, "ty": 258.5, "end_tx": 295.0, "end_ty": 262.5, "ux": 0.0, "uy": 1.0, "eff_size": 8.0, "font": "F1"},
            {"text": "TRY", "tx": 295.0, "ty": 263.0, "end_tx": 295.0, "end_ty": 275.0, "ux": 0.0, "uy": 1.0, "eff_size": 8.0, "font": "F1"},
        ]
        merged = _merge_colinear_fragments(frags)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["text"], "PANTRY")

    def test_pypdf_only_clean_sheet_gets_verified_status(self) -> None:
        doc, _ = convert_pdf(self.fixtures["rev_b"], backend="pypdf")
        self.assertEqual(doc.quality_audit.audit_status, "verified")

    def test_bottom_horizontal_strip_title_block_zoning(self) -> None:
        spans = [
            TextSpan(text="BEDROOM 1", bbox_norm=[0.20, 0.30, 0.32, 0.33], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="SHEET S 01  SCALE 1:100  REV 0", bbox_norm=[0.10, 0.90, 0.60, 0.94], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="PROJECT XYZ STRUCTURAL", bbox_norm=[0.65, 0.90, 0.92, 0.94], bbox_pt=[0, 0, 0, 0]),
        ]
        zones = segment_sheet_zones(spans)
        tb_texts = [s.text for s in zones.spans_by_zone["title_block"]]
        self.assertIn("SHEET S 01  SCALE 1:100  REV 0", tb_texts)
        self.assertIn("PROJECT XYZ STRUCTURAL", tb_texts)
        self.assertEqual([s.text for s in zones.spans_by_zone["drawing_body"]], ["BEDROOM 1"])

    def test_shared_title_layer_keeps_revision_rows_out_of_rooms(self) -> None:
        # One annotation layer (G-ANNO-TITLE) holds title block, legend and revision history, as many CAD exports do.
        # A revision row that names a room ("Living room A102 enlarged") must not become a room stamp.
        title_layer = "G-ANNO-TITLE"
        spans = [
            TextSpan(text="Room A102 Living Room NRF 32.50 m2", bbox_norm=[0.10, 0.80, 0.25, 0.81], bbox_pt=[0, 0, 0, 0],
                     ocg_layer="A-ROOM-STAMP"),
            TextSpan(text="LEGEND", bbox_norm=[0.72, 0.42, 0.76, 0.43], bbox_pt=[0, 0, 0, 0], ocg_layer=title_layer),
            TextSpan(text="NRF = Net room floor area", bbox_norm=[0.72, 0.48, 0.80, 0.49], bbox_pt=[0, 0, 0, 0], ocg_layer=title_layer),
            TextSpan(text="REVISION HISTORY", bbox_norm=[0.72, 0.56, 0.80, 0.57], bbox_pt=[0, 0, 0, 0], ocg_layer=title_layer),
            TextSpan(text="Rev P02 | 2026-11-02 | DT | Living room A102 enlarged", bbox_norm=[0.72, 0.58, 0.81, 0.59],
                     bbox_pt=[0, 0, 0, 0], ocg_layer=title_layer),
            TextSpan(text="TITLE BLOCK", bbox_norm=[0.72, 0.70, 0.78, 0.71], bbox_pt=[0, 0, 0, 0], ocg_layer=title_layer),
            TextSpan(text="Drawing No: DUP-ARC-ZZ-01-DR-A-0101", bbox_norm=[0.72, 0.72, 0.85, 0.73], bbox_pt=[0, 0, 0, 0],
                     ocg_layer=title_layer),
        ]
        zones = segment_sheet_zones(spans)
        self.assertIn("Rev P02 | 2026-11-02 | DT | Living room A102 enlarged",
                      [s.text for s in zones.spans_by_zone["revision_table"]])
        self.assertEqual([s.text for s in zones.spans_by_zone["drawing_body"]], ["Room A102 Living Room NRF 32.50 m2"])
        self.assertIn("Drawing No: DUP-ARC-ZZ-01-DR-A-0101", [s.text for s in zones.spans_by_zone["title_block"]])

    def test_library_references_plan_uses_delimiter_boundaries(self) -> None:
        lib_dir = self.tmp / "lib_boundary"
        lib_dir.mkdir(parents=True, exist_ok=True)
        # Sheet 1 calls out 'A101'; Sheet 2 is 'A1010' (must NOT match 'A101'!)
        doc1 = {
            "schema": "vectorpdf.drawing/1",
            "doc_id": "111111111111",
            "logical_plan_candidate": "PLAN-MAIN",
            "source_filename": "main.pdf",
            "observed_metadata": {"sheet_text_candidates": {"revision_candidates": []}, "standards_referenced": []},
            "quality_audit": {"audit_status": "verified"},
            "open_cde": {},
            "chronological_comparison": {},
            "pages": [{"geometry": {"detected_format": "DIN A1"}, "plankopf": {"fields": {}}, "entities": {"cross_references": ["A101"]}}],
        }
        doc2 = {
            "schema": "vectorpdf.drawing/1",
            "doc_id": "222222222222",
            "logical_plan_candidate": "PLAN-A1010",
            "source_filename": "a1010.pdf",
            "observed_metadata": {"sheet_text_candidates": {"revision_candidates": []}, "standards_referenced": []},
            "quality_audit": {"audit_status": "verified"},
            "open_cde": {},
            "chronological_comparison": {},
            "pages": [{"geometry": {"detected_format": "DIN A1"}, "plankopf": {"fields": {"sheet_number": "A1010"}}, "entities": {"cross_references": []}}],
        }
        (lib_dir / "main.json").write_text(json.dumps(doc1), encoding="utf-8")
        (lib_dir / "a1010.json").write_text(json.dumps(doc2), encoding="utf-8")
        res = build_library(lib_dir)
        self.assertEqual(res["edge_count"], 0)

    def test_cli_graceful_errors_and_offline_llm_assist(self) -> None:
        # Missing file returns exit code 1 cleanly without traceback
        rc_missing = cli_main(["convert", str(self.tmp / "does_not_exist.pdf"), "--no-history"])
        self.assertEqual(rc_missing, 1)

        # Offline LLM port gracefully records warning and still writes JSON/MD
        out_llm = self.tmp / "out_offline_llm"
        rc_llm = cli_main(
            [
                "convert",
                str(self.fixtures["rev_b"]),
                "--out",
                str(out_llm),
                "--no-history",
                "--llm-assist",
                "--llm-url",
                "http://127.0.0.1:9/v1",
            ]
        )
        self.assertEqual(rc_llm, 0)
        written_json = json.loads((out_llm / "PRJ01-ARC-B1-01-GR-0101_RevB.json").read_text(encoding="utf-8"))
        self.assertTrue(
            any("llm_assist_skipped" in w for w in written_json["quality_audit"]["warnings"])
        )


if __name__ == "__main__":
    unittest.main()
