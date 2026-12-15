# SPDX-License-Identifier: Apache-2.0
"""Tests: contract kit pin, --generated-at determinism, English aliases, loopback LLM guard, native card writer."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import convert_pdf
from vectorpdf_json.contract import card_check
from vectorpdf_json.contract_pin import EXPECTED_KIT_SHA256
from vectorpdf_json.llm_assist import ensure_loopback_url


class TestPhase1Phase2Cards(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_contract_kit_intact_and_pinned(self) -> None:
        self.assertEqual(card_check.verify_kit(), [])
        self.assertEqual(card_check.kit_hash(), EXPECTED_KIT_SHA256)

    def test_loopback_only_llm_guard(self) -> None:
        self.assertEqual(ensure_loopback_url("http://127.0.0.1:1234/v1"), "http://127.0.0.1:1234/v1")
        self.assertEqual(ensure_loopback_url("http://localhost:11434/v1"), "http://localhost:11434/v1")
        with self.assertRaises(ValueError):
            ensure_loopback_url("https://api.openai.com/v1")
        with self.assertRaises(ValueError):
            ensure_loopback_url("https://example.invalid:1234/v1")

    def test_native_card_english_aliases_and_determinism(self) -> None:
        fixed_ts = "2026-11-18T12:00:00Z"
        doc_a, written_a = convert_pdf(
            self.fixtures["rev_c"],
            out_dir=self.tmp / "out_a",
            backend="auto",
            history_dir=None,
            generated_at=fixed_ts,
        )
        _doc_b, written_b = convert_pdf(
            self.fixtures["rev_c"],
            out_dir=self.tmp / "out_b",
            backend="auto",
            history_dir=None,
            generated_at=fixed_ts,
        )

        self.assertEqual(written_a["card"].read_bytes(), written_b["card"].read_bytes())
        self.assertEqual(written_a["json"].read_bytes(), written_b["json"].read_bytes())

        card_data = json.loads(written_a["card"].read_text(encoding="utf-8"))
        self.assertEqual(card_check.validate_card(card_data), [])
        self.assertEqual(card_data["producer"]["tool"], "haparchida-vectorpdf-json")
        self.assertEqual(card_data["producer"]["generated_at"], fixed_ts)

        raw_json = json.loads(written_a["json"].read_text(encoding="utf-8"))
        self.assertEqual(raw_json["producer"]["tool"], "haparchida-vectorpdf-json")
        self.assertEqual(raw_json["source"]["doc_id"], doc_a.doc_id)
        p0 = raw_json["pages"][0]
        self.assertIn("title_block", p0)
        self.assertIn("legend", p0)
        self.assertEqual(p0["title_block"], p0["plankopf"])
        self.assertEqual(p0["legend"], p0["legende"])
        self.assertTrue(p0["legend"][0]["id"].startswith("p1-leg-"))
        self.assertTrue(p0["revision_clouds"][0]["id"].startswith("p1-rc-"))

    def test_source_date_epoch_determinism(self) -> None:
        old = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "1763467200"
        try:
            _doc, written = convert_pdf(
                self.fixtures["rev_c"],
                out_dir=self.tmp / "out_epoch",
                backend="auto",
                history_dir=None,
            )
        finally:
            if old is None:
                os.environ.pop("SOURCE_DATE_EPOCH", None)
            else:
                os.environ["SOURCE_DATE_EPOCH"] = old

        card_data = json.loads(written["card"].read_text(encoding="utf-8"))
        self.assertEqual(card_data["producer"]["generated_at"], "2025-11-18T12:00:00Z")
        self.assertEqual(card_check.validate_card(card_data), [])


if __name__ == "__main__":
    unittest.main()
