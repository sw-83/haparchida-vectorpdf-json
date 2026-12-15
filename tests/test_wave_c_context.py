# SPDX-License-Identifier: Apache-2.0
"""Tests: --context non-destructive feedback loop in haparchida-vectorpdf-json."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf
from vectorpdf_json.contract import card_check


class TestWaveCContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_vectorpdf_context_feedback_non_destructive(self) -> None:
        pdf_path = self.fixtures["rev_c"]
        reg_path = self.tmp / "registry.json"
        reg_path.write_text(
            json.dumps({
                "schema": "haparchida.registry/1",
                "producer": {
                    "tool": "haparchida-aec-orchestrator",
                    "version": "0.1.0",
                    "schema": "haparchida.registry/1",
                    "generated_at": "2026-11-18T12:00:00Z",
                },
                "entities": [
                    {
                        "key": "container:PRJ01-ARC-B1-01-GR-0101",
                        "type": "container",
                        "resolved": {
                            "phase": {"value": "Construction", "state": "agreed", "confidence": "high"},
                            "discipline": {"value": "architecture", "state": "agreed", "confidence": "high"},
                            "revision": {"value": "Z99", "state": "agreed", "confidence": "high"},  # must NOT overwrite observed C
                        },
                        "links": [{"filename": pdf_path.name, "tier": "T1", "confidence": "exact"}],
                    }
                ],
                "open_questions": [
                    {
                        "id": "Q-99887766",
                        "kind": "registry_conflict",
                        "subject": "container:PRJ01-ARC-B1-01-GR-0101",
                        "key": "status",
                        "title": "Status mismatch",
                    }
                ],
            }),
            encoding="utf-8",
        )
        doc, written = convert_pdf(
            pdf_path,
            out_dir=self.tmp / "out_ctx",
            backend="auto",
            history_dir=None,
            generated_at="2026-11-18T12:00:00Z",
            context_path=reg_path,
        )
        self.assertEqual(doc.pages[0].plankopf["fields"]["revision"], "C")  # never overwritten!
        raw_json = json.loads(written["json"].read_text(encoding="utf-8"))
        self.assertTrue(any(f["key"] == "phase" and f["value"] == "Construction" for f in raw_json["context_fills"]))
        self.assertFalse(any(f["key"] == "revision" for f in raw_json["context_fills"]))
        self.assertEqual(len(raw_json["cross_checks"]), 1)

        card = json.loads(written["card"].read_text(encoding="utf-8"))
        self.assertEqual(card_check.validate_card(card), [])
        self.assertIsNotNone(card["context"])
        ctx_claims = [c for s in card["subjects"] for c in s["claims"] if c["origin"] == "context"]
        self.assertTrue(any(c["key"] == "phase" and c["value"] == "Construction" for c in ctx_claims))


if __name__ == "__main__":
    unittest.main()
