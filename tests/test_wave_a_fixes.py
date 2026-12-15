# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Plankopf latest-rev/date, edge zoning, stacked stamps, columnar revisions, and OCG boundaries."""

from __future__ import annotations

import unittest

from vectorpdf_json.entities import extract_drawing_entities
from vectorpdf_json.models import OCGLayer, TextSpan
from vectorpdf_json.ocg import classify_ocg_layer
from vectorpdf_json.plankopf import parse_plankopf
from vectorpdf_json.revisions import parse_revisions
from vectorpdf_json.zoning import segment_sheet_zones


class TestVectorPdfWaveAFixes(unittest.TestCase):
    def test_plankopf_picks_latest_revision_and_date_and_skips_standard_codes(self) -> None:
        tb_spans = [
            TextSpan(text="Basis: DIN-EN-ISO-19650-2", bbox_norm=[0.75, 0.76, 0.95, 0.78], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Plan-Nr: PRJ01-ARC-B1-01-GR-0101", bbox_norm=[0.75, 0.79, 0.95, 0.81], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Rev P01  01.10.2026  Initial draft", bbox_norm=[0.75, 0.82, 0.95, 0.84], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Rev P02  15.10.2026  Coordination", bbox_norm=[0.75, 0.85, 0.95, 0.87], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Rev P10  18.11.2026  Tender update", bbox_norm=[0.75, 0.88, 0.95, 0.90], bbox_pt=[0, 0, 0, 0]),
        ]
        res = parse_plankopf(tb_spans, tb_spans)
        self.assertEqual(res["fields"]["plan_id"], "PRJ01-ARC-B1-01-GR-0101")
        self.assertEqual(res["fields"]["revision"], "P10")
        self.assertEqual(res["fields"]["issue_date"], "18.11.2026")
        self.assertEqual(res["confidence"]["plan_id"], "high")
        self.assertEqual(res["confidence"]["revision"], "high")

    def test_plankopf_marks_sheet_body_fallback_low_confidence(self) -> None:
        body_spans = [
            TextSpan(text="Scale 1:100  Date 2026-11-18", bbox_norm=[0.10, 0.20, 0.30, 0.22], bbox_pt=[0, 0, 0, 0]),
        ]
        res = parse_plankopf([], body_spans)
        self.assertEqual(res["provenance"]["issue_date"], "sheet_body_fallback")
        self.assertEqual(res["confidence"]["issue_date"], "low")

    def test_zoning_ignores_interior_sheet_callout_as_title_block_anchor(self) -> None:
        spans = [
            TextSpan(text="See Sheet A101 for stair detail", bbox_norm=[0.30, 0.40, 0.48, 0.42], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Room 1.04 Office 21.20 m2", bbox_norm=[0.35, 0.65, 0.52, 0.67], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="PLANKOPF", bbox_norm=[0.76, 0.78, 0.92, 0.80], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Plan-Nr: PRJ01-ARC-B1-01-GR-0101", bbox_norm=[0.76, 0.82, 0.96, 0.84], bbox_pt=[0, 0, 0, 0]),
        ]
        zones = segment_sheet_zones(spans)
        body_texts = [s.text for s in zones.spans_by_zone["drawing_body"]]
        tb_texts = [s.text for s in zones.spans_by_zone["title_block"]]
        self.assertIn("See Sheet A101 for stair detail", body_texts)
        self.assertIn("Room 1.04 Office 21.20 m2", body_texts)
        self.assertIn("Plan-Nr: PRJ01-ARC-B1-01-GR-0101", tb_texts)

    def test_entities_clusters_stacked_room_stamps_and_filters_false_dims_and_steel(self) -> None:
        spans = [
            # Stacked 3-line European room stamp
            TextSpan(text="1.04", bbox_norm=[0.20, 0.30, 0.25, 0.315], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Besprechung", bbox_norm=[0.19, 0.32, 0.28, 0.335], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="NRF 24,50 m²", bbox_norm=[0.19, 0.34, 0.28, 0.355], bbox_pt=[0, 0, 0, 0]),
            # Stacked multi-building room stamp (two-separator room ID + non-dictionary German room name)
            TextSpan(text="BT1-01.04", bbox_norm=[0.60, 0.30, 0.68, 0.315], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Serverraum", bbox_norm=[0.60, 0.32, 0.68, 0.335], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="18,75 m²", bbox_norm=[0.60, 0.34, 0.68, 0.355], bbox_pt=[0, 0, 0, 0]),
            # False-positive traps: year, ISO code, steel grades, tolerance, valid NHN datum
            TextSpan(text="2026", bbox_norm=[0.40, 0.40, 0.43, 0.41], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="19650", bbox_norm=[0.44, 0.40, 0.48, 0.41], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Beam HEB 240 S355 / S235", bbox_norm=[0.40, 0.45, 0.55, 0.46], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Tolerance ±0.05 mm", bbox_norm=[0.40, 0.50, 0.52, 0.51], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="OKFF +45.20 m ü. NHN", bbox_norm=[0.40, 0.55, 0.55, 0.56], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="See Sheet A201", bbox_norm=[0.40, 0.60, 0.52, 0.61], bbox_pt=[0, 0, 0, 0]),
        ]
        ent = extract_drawing_entities(spans, [], [])
        self.assertEqual(len(ent["rooms"]), 2)
        by_id = {r["room_id"]: r for r in ent["rooms"]}
        self.assertIn("1.04", by_id)
        self.assertEqual(by_id["1.04"]["name"], "Besprechung")
        self.assertEqual(by_id["1.04"]["area_m2"], "24.50")
        self.assertIn("BT1-01.04", by_id)
        self.assertEqual(by_id["BT1-01.04"]["name"], "Serverraum")
        self.assertEqual(by_id["BT1-01.04"]["area_m2"], "18.75")
        self.assertEqual(ent["dimensions_count"], 0)
        self.assertNotIn("S355", ent["cross_references"])
        self.assertNotIn("S235", ent["cross_references"])
        self.assertTrue(any("A201" in x for x in ent["cross_references"]))
        self.assertTrue(any("NHN" in ev for ev in ent["elevations"]))
        self.assertFalse(any("0.05" in ev for ev in ent["elevations"]))

    def test_columnar_revision_table_rows_parsed_by_y_alignment(self) -> None:
        rev_spans = [
            TextSpan(text="Index", bbox_norm=[0.70, 0.50, 0.74, 0.51], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Date", bbox_norm=[0.75, 0.50, 0.80, 0.51], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Author", bbox_norm=[0.81, 0.50, 0.86, 0.51], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Description", bbox_norm=[0.87, 0.50, 0.96, 0.51], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="P02", bbox_norm=[0.70, 0.53, 0.74, 0.54], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="18.11.2026", bbox_norm=[0.75, 0.531, 0.80, 0.541], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="MK", bbox_norm=[0.81, 0.529, 0.85, 0.539], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Core wall shifted 200mm", bbox_norm=[0.86, 0.53, 0.97, 0.54], bbox_pt=[0, 0, 0, 0]),
        ]
        rows, _clouds = parse_revisions(rev_spans, rev_spans, [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["index"], "P02")
        self.assertEqual(rows[0]["date"], "18.11.2026")
        self.assertEqual(rows[0]["author"], "MK")
        self.assertIn("Core wall shifted", rows[0]["description"])

    def test_ocg_layer_classifier_enforces_token_and_prefix_boundaries(self) -> None:
        for bad_name, forbidden_group in [
            ("Format_Layer", "hatches_materials"),
            ("Legal_Notice", "legend"),
            ("Color_Legend_Fill", "walls_structure"),
            ("Preview_Overlay", "revisions"),
        ]:
            layer = classify_ocg_layer(OCGLayer(name=bad_name, visible=True))
            self.assertNotEqual(layer.functional_group, forbidden_group, f"{bad_name} misclassified")

        grid_a = classify_ocg_layer(OCGLayer(name="Grid-A", visible=True))
        self.assertEqual(grid_a.functional_group, "grid_axes")
        self.assertEqual(grid_a.operational_domain, "general")

        arch_wall = classify_ocg_layer(OCGLayer(name="A-WALL-CUT", visible=True))
        self.assertEqual(arch_wall.operational_domain, "architecture")
        self.assertEqual(arch_wall.functional_group, "walls_structure")


if __name__ == "__main__":
    unittest.main()
