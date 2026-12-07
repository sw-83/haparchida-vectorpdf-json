# SPDX-License-Identifier: Apache-2.0
"""Phase 3 & Phase 4 unit tests: schema validation, zone crops, audit, entity-level diffs."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf
from vectorpdf_json.backends import pymupdf_available
from vectorpdf_json.converter import diff_pdfs
from vectorpdf_json.schema_check import validate_drawing_dict


class TestPhase3And4(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_schema_validation_audit_and_zone_crops(self) -> None:
        out_dir = self.tmp / "out_p3"
        doc, _ = convert_pdf(
            self.fixtures["rev_c"],
            out_dir=out_dir,
            backend="auto",
            history_dir=None,
            export_crops=pymupdf_available(),
        )
        errors = validate_drawing_dict(doc.to_dict())
        self.assertEqual(errors, [])
        self.assertEqual(doc.schema, "vectorpdf.drawing/1")
        self.assertIn(doc.quality_audit.audit_status, ("verified", "verified_with_warnings"))
        self.assertGreaterEqual(doc.quality_audit.confidence_scores["overall_readability"], 0.8)

        if pymupdf_available():
            crops = doc.pages[0].crop_assets
            self.assertTrue(any("title_block" in c for c in crops))
            self.assertTrue(any("legend" in c for c in crops))

    def test_entity_level_rev_diff_and_undocumented_change_audit(self) -> None:
        hist_dir = self.tmp / "hist_p4"
        out_dir = self.tmp / "out_p4"

        convert_pdf(self.fixtures["rev_b"], out_dir=out_dir, backend="auto", history_dir=hist_dir)
        doc_c, written_c = convert_pdf(
            self.fixtures["rev_c"], out_dir=out_dir, backend="auto", history_dir=hist_dir
        )
        comp = doc_c.chronological_comparison

        # Room area delta: 18.40 -> 21.20 (+2.80 m2)
        self.assertEqual(len(comp.room_changes), 1)
        rc = comp.room_changes[0]
        self.assertEqual(rc["change"], "modified")
        self.assertEqual(rc["room_key"], "1.04")
        self.assertEqual(rc["area_delta_m2"], 2.8)

        # Dimension change: 3.45 m -> 3.55 m
        added_dims = [d["value"] for d in comp.dimension_changes if d["change"] == "added"]
        removed_dims = [d["value"] for d in comp.dimension_changes if d["change"] == "removed"]
        self.assertIn("3.55 m", added_dims)
        self.assertIn("3.45 m", removed_dims)

        # Consistency audit flags 3.55 m as not explicitly named in revision description
        undoc_vals = [u["value"] for u in comp.undocumented_changes]
        self.assertIn("3.55 m", undoc_vals)

        # Markdown renders the Phase 4 diff sections
        md = written_c["markdown"].read_text(encoding="utf-8")
        self.assertIn("Room Schedule Changes", md)
        self.assertIn("Plankopf-vs-Reality Consistency Audit", md)

    def test_direct_diff_pdfs_cli_helper(self) -> None:
        res = diff_pdfs(self.fixtures["rev_b"], self.fixtures["rev_c"], backend="auto")
        self.assertEqual(res["diff"]["room_changes"][0]["area_delta_m2"], 2.8)


if __name__ == "__main__":
    unittest.main()
