# SPDX-License-Identifier: Apache-2.0
"""Phase 2 unit & integration tests (zoning, Plankopf, Legende, revisions, entities)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf


class TestPhase2Analyzers(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_plankopf_legende_revisions_and_entities_on_rev_c(self) -> None:
        out_dir = self.tmp / "out_p2"
        doc, written = convert_pdf(
            self.fixtures["rev_c"],
            out_dir=out_dir,
            backend="auto",
            history_dir=None,
        )
        page = doc.pages[0]

        # 1. Zoning
        self.assertIn("title_block", page.zones)
        self.assertIn("legend", page.zones)
        self.assertIn("drawing_body", page.zones)

        # 2. Plankopf (DIN EN ISO 7200 / ISO 19650)
        pk_fields = page.plankopf["fields"]
        self.assertEqual(pk_fields.get("plan_id"), "PRJ01-ARC-B1-01-GR-0101")
        self.assertEqual(pk_fields.get("revision"), "C")
        self.assertIn("1:100", pk_fields.get("scales", []))
        self.assertEqual(pk_fields.get("issue_date"), "2026-11-18")

        # 3. Legende (with vector color matching & active body count)
        self.assertGreaterEqual(len(page.legende), 3)
        by_key = {item["symbol_key"]: item for item in page.legende}
        self.assertIn("T30-RS", by_key)
        self.assertGreaterEqual(by_key["T30-RS"]["active_body_occurrences"], 1)
        red_items = [i for i in page.legende if "Red" in i["symbol_key"]]
        self.assertTrue(red_items and red_items[0]["matched_vector_color_hex"] is not None)

        # 4. Revision History & Clouds
        self.assertGreaterEqual(len(page.revision_history), 2)
        indices = [r["index"] for r in page.revision_history]
        self.assertIn("B", indices)
        self.assertIn("C", indices)
        self.assertGreaterEqual(len(page.revision_clouds), 1)

        # 5. Drawing Body Entities (Rooms, Dimensions, Elevations, Grid Axes, Notes)
        ent = page.entities
        self.assertGreaterEqual(len(ent["rooms"]), 1)
        self.assertEqual(ent["rooms"][0]["room_id"], "1.04")
        self.assertEqual(ent["rooms"][0]["area_m2"], "21.20")
        self.assertGreaterEqual(ent["dimensions_count"], 2)
        self.assertTrue(any("OKFF +3.20" in ev for ev in ent["elevations"]))
        self.assertIn("A", ent["grid_axes"])
        self.assertIn("B", ent["grid_axes"])
        self.assertIn("C", ent["grid_axes"])
        self.assertGreaterEqual(len(ent["general_notes"]), 1)

        # 6. Markdown contains all Phase 2 sections
        md = written["markdown"].read_text(encoding="utf-8")
        self.assertIn("Plankopf / Title Block", md)
        self.assertIn("Legend / Symbol Dictionary", md)
        self.assertIn("Revision History & Clouds", md)
        self.assertIn("Drawing Body Semantic Summary", md)


if __name__ == "__main__":
    unittest.main()
