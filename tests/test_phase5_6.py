# SPDX-License-Identifier: Apache-2.0
"""Phase 5 & Phase 6 unit tests: openCDE adapter, _library/ graph, LLM guard, MCP tools."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf
from vectorpdf_json.cde_adapters import load_opencde_sidecar, normalize_opencde_metadata
from vectorpdf_json.library import build_library
from vectorpdf_json.llm_assist import build_llm_review_payload, verify_llm_response
from vectorpdf_json.mcp_server import (
    tool_diff_revisions,
    tool_get_plan_summary,
    tool_get_revision_timeline,
    tool_list_plans,
    tool_query_legend,
    tool_query_rooms,
)


class TestPhase5And6(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_opencde_sidecar_and_library_graph(self) -> None:
        sidecar = self.tmp / "opencde_meta.json"
        sidecar.write_text(
            json.dumps(
                {
                    "document_id": "cde-doc-0101",
                    "version_id": "v3",
                    "status": "Shared",
                    "author": "Studio X",
                }
            ),
            encoding="utf-8",
        )
        meta = load_opencde_sidecar(sidecar)
        self.assertEqual(meta["document_id"], "cde-doc-0101")
        self.assertEqual(meta["standard"], "buildingSMART openCDE Documents API")

        out_dir = self.tmp / "out_lib"
        hist_dir = self.tmp / "hist_lib"

        doc_b, _ = convert_pdf(
            self.fixtures["rev_b"],
            out_dir=out_dir,
            history_dir=hist_dir,
            open_cde_metadata=normalize_opencde_metadata({"document_id": "cde-doc-0101", "version_id": "v2"}),
        )
        doc_c, _ = convert_pdf(
            self.fixtures["rev_c"],
            out_dir=out_dir,
            history_dir=hist_dir,
            open_cde_metadata=meta,
        )

        lib = build_library(out_dir)
        self.assertEqual(lib["node_count"], 2)
        edge_types = {e["type"] for e in lib["edges"]}
        self.assertIn("version_of", edge_types)
        self.assertIn("same_opencde_container", edge_types)
        self.assertIn("shared_standard", edge_types)
        self.assertTrue((out_dir / "_library" / "catalog.jsonl").exists())
        self.assertTrue((out_dir / "_library" / "nodes.csv").exists())
        self.assertTrue((out_dir / "_library" / "edges.csv").exists())

        # MCP read-only tool handlers over the same output + history dirs
        plans = tool_list_plans(out_dir)
        self.assertEqual(len(plans), 2)
        summary = tool_get_plan_summary(out_dir, doc_c.doc_id)
        self.assertEqual(summary["logical_plan_candidate"], "PRJ01-ARC-B1-01-GR-0101")
        leg = tool_query_legend(out_dir, doc_c.doc_id, query="T30-RS")
        self.assertGreaterEqual(len(leg), 1)
        rooms = tool_query_rooms(out_dir, doc_c.doc_id, query="1.04")
        self.assertEqual(len(rooms), 1)
        timeline = tool_get_revision_timeline(hist_dir, logical_plan="PRJ01-ARC-B1-01-GR-0101")
        self.assertEqual(len(timeline), 2)
        diff_res = tool_diff_revisions(out_dir, doc_b.doc_id, doc_c.doc_id)
        self.assertEqual(diff_res["room_changes"][0]["area_delta_m2"], 2.8)

    def test_llm_anti_hallucination_guard(self) -> None:
        doc_c, _ = convert_pdf(self.fixtures["rev_c"], out_dir=None, history_dir=None)
        payload = build_llm_review_payload(doc_c)
        self.assertEqual(payload["logical_plan_candidate"], "PRJ01-ARC-B1-01-GR-0101")

        # Grounded response -> verified=True
        ok_guard = verify_llm_response("Room 1.04 has area 21.20 m2 at scale 1:100.", doc_c)
        self.assertTrue(ok_guard["verified"])

        # Hallucinated dimension -> verified=False and flagged!
        bad_guard = verify_llm_response("Room 1.04 was expanded to 99.75 m2 with ceiling height 4.88 m.", doc_c)
        self.assertFalse(bad_guard["verified"])
        self.assertIn("99.75", bad_guard["uncorroborated_numbers"])
        self.assertIn("4.88", bad_guard["uncorroborated_numbers"])


if __name__ == "__main__":
    unittest.main()
