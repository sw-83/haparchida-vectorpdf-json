# SPDX-License-Identifier: Apache-2.0
"""Tests: multilingual European title blocks, zoning, vertical datums, and area standards."""

from __future__ import annotations

import unittest

from vectorpdf_json.entities import extract_drawing_entities
from vectorpdf_json.models import TextSpan
from vectorpdf_json.plankopf import parse_plankopf
from vectorpdf_json.zoning import segment_sheet_zones


class TestVectorPdfWaveBEuropean(unittest.TestCase):
    def test_multilingual_french_and_dutch_zoning_and_plankopf(self) -> None:
        spans = [
            TextSpan(text="Séjour 28,40 m²", bbox_norm=[0.20, 0.30, 0.35, 0.32], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="CARTOUCHE", bbox_norm=[0.74, 0.78, 0.90, 0.80], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Plan de niveau R+1  Bon pour exécution", bbox_norm=[0.74, 0.82, 0.95, 0.84], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Echelle 1:50  Rev C01  12.11.2026", bbox_norm=[0.74, 0.86, 0.95, 0.88], bbox_pt=[0, 0, 0, 0]),
        ]
        zones = segment_sheet_zones(spans)
        tb = zones.spans_by_zone["title_block"]
        self.assertGreaterEqual(len(tb), 3)
        pk = parse_plankopf(tb, spans)
        self.assertEqual(pk["fields"]["plan_type"], "Floor Plan / General Arrangement")
        self.assertEqual(pk["fields"]["revision"], "C01")
        self.assertEqual(pk["fields"]["status"], "Bon pour exécution")

    def test_european_area_standards_and_vertical_datums(self) -> None:
        spans = [
            TextSpan(text="01.02", bbox_norm=[0.20, 0.30, 0.26, 0.315], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="Vergaderzaal", bbox_norm=[0.20, 0.32, 0.30, 0.335], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="GBO 34,20 m²", bbox_norm=[0.20, 0.34, 0.30, 0.355], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="FFL +4.25 m NAP", bbox_norm=[0.40, 0.40, 0.55, 0.415], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="+125.60 m NGF", bbox_norm=[0.40, 0.45, 0.55, 0.465], bbox_pt=[0, 0, 0, 0]),
            TextSpan(text="+412.50 m ü. M.", bbox_norm=[0.40, 0.50, 0.55, 0.515], bbox_pt=[0, 0, 0, 0]),
        ]
        ent = extract_drawing_entities(spans, [], [])
        self.assertEqual(len(ent["rooms"]), 1)
        self.assertEqual(ent["rooms"][0]["room_id"], "01.02")
        self.assertEqual(ent["rooms"][0]["name"], "Vergaderzaal")
        self.assertEqual(ent["rooms"][0]["area_m2"], "34.20")
        self.assertTrue(any("NAP" in ev for ev in ent["elevations"]))
        self.assertTrue(any("NGF" in ev for ev in ent["elevations"]))
        self.assertTrue(any("M." in ev for ev in ent["elevations"]))


if __name__ == "__main__":
    unittest.main()
