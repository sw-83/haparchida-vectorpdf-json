# SPDX-License-Identifier: Apache-2.0
"""Phase 1 unit & integration tests for haparchida-vectorpdf-json."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf
from vectorpdf_json.backends import pymupdf_available
from vectorpdf_json.history import list_history


class TestPhase1Converter(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_pypdf_backend_extracts_din_a1_ocgs_and_vectors(self) -> None:
        out_dir = self.tmp / "out_pypdf"
        doc, written = convert_pdf(
            self.fixtures["rev_b"],
            out_dir=out_dir,
            backend="pypdf",
            history_dir=None,
        )
        self.assertEqual(len(doc.pages), 1)
        page = doc.pages[0]
        self.assertEqual(page.geometry.detected_format, "DIN A1")
        self.assertEqual(page.geometry.orientation, "landscape")
        self.assertTrue(page.geometry.is_vector_drawing)
        self.assertGreaterEqual(page.vector_summary.total_primitives, 8)
        self.assertEqual(len(page.ocg_layers), 6)

        domains = {l.name: l.operational_domain for l in page.ocg_layers}
        self.assertEqual(domains["A-WALL-CUT"], "architecture")
        self.assertEqual(domains["S-GRID"], "structural")
        self.assertIn("title_block_plankopf", doc.observed_metadata.detected_sheet_sections)
        self.assertIn("legend_legende", doc.observed_metadata.detected_sheet_sections)
        self.assertIn("revision_history", doc.observed_metadata.detected_sheet_sections)

        # Verify written outputs
        self.assertTrue(written["json"].exists())
        self.assertTrue(written["markdown"].exists())
        self.assertTrue(written["chunks"].exists())
        parsed_json = json.loads(written["json"].read_text(encoding="utf-8"))
        self.assertEqual(parsed_json["logical_plan_candidate"], "PRJ01-ARC-B1-01-GR-0101")

    def test_dual_backend_fusion_and_hidden_ocg_quarantine(self) -> None:
        out_dir = self.tmp / "out_dual"
        doc, _ = convert_pdf(
            self.fixtures["mismatch_rotated"],
            out_dir=out_dir,
            backend="dual",
            history_dir=None,
            export_crops=pymupdf_available(),
        )
        page = doc.pages[0]
        # Rotated 90 deg portrait -> effective landscape DIN A1
        self.assertEqual(page.geometry.detected_format, "DIN A1")
        self.assertEqual(page.geometry.orientation, "landscape")
        self.assertEqual(page.geometry.rotation_deg, 90)

        # Hidden OCG layer must be quarantined and NOT mixed into visible text
        hidden_layers = [l for l in page.ocg_layers if not l.visible]
        self.assertEqual(len(hidden_layers), 1)
        self.assertEqual(hidden_layers[0].name, "A-INTERNAL-SCRATCH")
        visible_joined = "\n".join(page.all_visible_text_lines)
        self.assertNotIn("INTERNAL HIDDEN NOTE", visible_joined)
        self.assertTrue(
            any("INTERNAL HIDDEN NOTE" in str(h) for h in page.hidden_content),
            "Hidden OCG text must be quarantined in hidden_content",
        )

        # Human error check: filename says IndexC while Plankopf says Rev B -> MUST flag discrepancy
        rev_discrepancies = [d for d in doc.observed_metadata.discrepancies if d["field"] == "revision"]
        self.assertEqual(len(rev_discrepancies), 1)
        self.assertIn("C", rev_discrepancies[0]["filename_observed"])
        self.assertIn("B", rev_discrepancies[0]["sheet_text_observed"])

        if pymupdf_available():
            self.assertEqual(doc.quality_audit.backends_used, ["pypdf", "pymupdf"])
            self.assertTrue(len(page.crop_assets) >= 1)

    def test_cumulative_chronological_history_rev_b_to_rev_c(self) -> None:
        hist_dir = self.tmp / "hist_rev_pair"
        out_dir = self.tmp / "out_rev_pair"

        doc_b, _ = convert_pdf(
            self.fixtures["rev_b"],
            out_dir=out_dir,
            backend="auto",
            history_dir=hist_dir,
        )
        self.assertEqual(doc_b.chronological_comparison.prior_snapshot_count, 0)
        self.assertIsNone(doc_b.chronological_comparison.previous_doc_id)

        doc_c, written_c = convert_pdf(
            self.fixtures["rev_c"],
            out_dir=out_dir,
            backend="auto",
            history_dir=hist_dir,
        )
        comp = doc_c.chronological_comparison
        self.assertTrue(comp.history_enabled)
        self.assertEqual(comp.previous_doc_id, doc_b.doc_id)
        added_joined = "\n".join(comp.added_text_lines)
        removed_joined = "\n".join(comp.removed_text_lines)
        self.assertIn("21.20", added_joined)
        self.assertIn("18.40", removed_joined)
        self.assertIn("T30-RS", added_joined)
        self.assertIn("3.55", added_joined)

        # Verify cumulative DB timeline has 2 snapshots
        timeline = list_history(hist_dir, logical_plan="PRJ01-ARC-B1-01-GR-0101")
        self.assertEqual(len(timeline), 2)

        # Verify Markdown briefing contains the chronological change section
        md_text = written_c["markdown"].read_text(encoding="utf-8")
        self.assertIn("Chronological History Comparison", md_text)
        self.assertIn("21.20", md_text)

    def test_multiscale_english_detail_sheet(self) -> None:
        doc, _ = convert_pdf(
            self.fixtures["detail_en"],
            out_dir=self.tmp / "out_detail",
            backend="pypdf",
            history_dir=None,
        )
        self.assertEqual(doc.pages[0].geometry.detected_format, "DIN A3")
        scales = doc.observed_metadata.sheet_text_candidates["scale_candidates"]
        self.assertIn("1:20", scales)
        self.assertIn("1:5", scales)
        self.assertTrue(
            any("Multiple scales" in n for n in doc.observed_metadata.uncertainty_notes)
        )

    def test_dwg_explicitly_rejected(self) -> None:
        fake_dwg = self.tmp / "plan.dwg"
        fake_dwg.write_bytes(b"AC1032")
        with self.assertRaises(ValueError):
            convert_pdf(fake_dwg)


if __name__ == "__main__":
    unittest.main()
