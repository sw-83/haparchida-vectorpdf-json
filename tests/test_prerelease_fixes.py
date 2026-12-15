# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the pre-release review fixes (context, history, card paths, MCP pin)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.fixtures.make_synthetic_plans import generate_all_fixtures
from vectorpdf_json import cli, convert_pdf
from vectorpdf_json.backends.dual import pymupdf_available, run_extraction
from vectorpdf_json.card_writer import _safe_raw
from vectorpdf_json.context import _valid_context_str, apply_registry_context
from vectorpdf_json.contract import card_check
from vectorpdf_json.history import list_history
from vectorpdf_json.llm_assist import _LoopbackRedirectHandler, ensure_loopback_url
from vectorpdf_json.models import TextSpan
from vectorpdf_json.zoning import segment_sheet_zones

_TOOL = "haparchida-vectorpdf-json"
_SHA = "a" * 64
_OTHER_SHA = "b" * 64
_REPO = Path(__file__).resolve().parent.parent


def _doc(fname: str = "A.pdf", sha: str = _SHA) -> dict:
    # Run time is later than the registry date below: that alone must not warn.
    return {"source_filename": fname, "sha256": sha, "ingested_at": "2026-12-15T10:00:00Z", "pages": []}


def _entity(key: str, links: list[dict]) -> dict:
    return {
        "key": key,
        "type": "container",
        "resolved": {"phase": {"value": "Construction", "state": "agreed", "confidence": "high"}},
        "links": links,
    }


def _write_registry(path: Path, entities: list[dict], questions: list[dict] | None = None) -> Path:
    path.write_text(json.dumps({
        "schema": "haparchida.registry/1",
        "producer": {
            "tool": "haparchida-aec-orchestrator",
            "version": "0.1.0",
            "schema": "haparchida.registry/1",
            "generated_at": "2026-11-18T12:00:00Z",
        },
        "entities": entities,
        "open_questions": questions or [],
    }), encoding="utf-8")
    return path


class TestContextFixes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmpdir.name)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_no_stale_warning_when_card_id_linked(self) -> None:
        cid = card_check.card_id(_TOOL, _SHA)
        reg = _write_registry(self.tmp / "r.json", [
            _entity("container:P-01", [{"card_id": cid, "filename": "A.pdf", "confidence": "exact"}]),
        ])
        res = apply_registry_context(_doc(), reg)
        self.assertEqual(res["warnings"], [])
        self.assertTrue(res["context_fills"])

    def test_no_stale_warning_for_filename_link_without_identity(self) -> None:
        reg = _write_registry(self.tmp / "r.json", [
            _entity("container:P-01", [{"filename": "A.pdf", "confidence": "high"}]),
        ])
        self.assertEqual(apply_registry_context(_doc(), reg)["warnings"], [])

    def test_stale_warning_when_linked_card_id_differs(self) -> None:
        old_cid = card_check.card_id(_TOOL, _OTHER_SHA)
        reg = _write_registry(self.tmp / "r.json", [
            _entity("container:P-01", [{"card_id": old_cid, "filename": "A.pdf", "confidence": "exact"}]),
        ])
        warnings = apply_registry_context(_doc(), reg)["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertTrue(warnings[0].startswith("context_stale:"))

    def test_stale_warning_when_not_linked(self) -> None:
        reg = _write_registry(self.tmp / "r.json", [
            _entity("container:P-01", [{"filename": "OTHER.pdf", "confidence": "high"}]),
        ])
        warnings = apply_registry_context(_doc(), reg)["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("was not linked", warnings[0])

    def test_card_id_match_beats_filename_match_on_other_entity(self) -> None:
        cid = card_check.card_id(_TOOL, _SHA)
        reg = _write_registry(self.tmp / "r.json", [
            _entity("container:BY-NAME", [{"filename": "A.pdf", "confidence": "high"}]),
            _entity("container:BY-CARD", [{"card_id": cid, "confidence": "exact"}]),
        ])
        fills = apply_registry_context(_doc(), reg)["context_fills"]
        self.assertTrue(fills)
        self.assertEqual({f["entity"] for f in fills}, {"container:BY-CARD"})

    def test_cross_check_source_needs_exact_basename(self) -> None:
        reg = _write_registry(
            self.tmp / "r.json",
            [_entity("container:P-01", [{"filename": "OTHER.pdf", "confidence": "high"}])],
            [
                {"id": "Q-0000000a", "kind": "conflict", "key": "status",
                 "subject": "container:X", "source": "incoming/DATA.pdf"},
                {"id": "Q-0000000b", "kind": "conflict", "key": "status",
                 "subject": "container:Y", "source": "incoming/A.pdf"},
            ],
        )
        ids = [c["question_id"] for c in apply_registry_context(_doc(), reg)["cross_checks"]]
        self.assertEqual(ids, ["Q-0000000b"])

    def test_cross_check_source_in_hub_format(self) -> None:
        reg = _write_registry(
            self.tmp / "r.json", [],
            [{"id": f"Q-0000000{c}", "kind": "ambiguous_match", "key": "file", "subject": f"file:{c}",
              "source": f"{_TOOL}:{name}"} for c, name in (("a", "DATA.pdf"), ("b", "A.pdf"))],
        )
        ids = [c["question_id"] for c in apply_registry_context(_doc(), reg)["cross_checks"]]
        self.assertEqual(ids, ["Q-0000000b"])

    def test_no_stale_warning_for_same_file_linked_by_another_tool(self) -> None:
        other = "haparchida-pdf-markdown"
        reg = _write_registry(self.tmp / "r.json", [_entity("container:P-01", [
            {"tool": other, "card_id": card_check.card_id(other, _SHA), "filename": "A.pdf", "confidence": "exact"}])])
        self.assertEqual(apply_registry_context(_doc(), reg)["warnings"], [])
        self.assertEqual(apply_registry_context(_doc(sha=""), reg)["warnings"], [])


class TestHistoryPriorSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmpdir.name)
        cls.fixtures = generate_all_fixtures(cls.tmp / "fixtures")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _run(self, key: str):
        doc, _ = convert_pdf(self.fixtures[key], out_dir=self.tmp / "out", backend="pypdf",
                             history_dir=self.tmp / "hist")
        return doc

    def test_rerun_of_older_revision_is_not_compared_with_newer(self) -> None:
        doc_b = self._run("rev_b")
        self.assertEqual(doc_b.chronological_comparison.prior_snapshot_count, 0)
        doc_c = self._run("rev_c")
        self.assertEqual(doc_c.chronological_comparison.prior_snapshot_count, 1)
        self.assertEqual(doc_c.chronological_comparison.previous_doc_id, doc_b.doc_id)

        # Identical rerun of C: same prior (B), same count.
        doc_c2 = self._run("rev_c")
        self.assertEqual(doc_c2.chronological_comparison.prior_snapshot_count, 1)
        self.assertEqual(doc_c2.chronological_comparison.previous_doc_id, doc_b.doc_id)

        # Rerun of B after C: B was the first snapshot, so there is no prior and no diff against C.
        doc_b2 = self._run("rev_b")
        self.assertEqual(doc_b2.chronological_comparison.prior_snapshot_count, 0)
        self.assertIsNone(doc_b2.chronological_comparison.previous_doc_id)

        plan = doc_b.logical_plan_candidate
        self.assertEqual(len(list_history(self.tmp / "hist", logical_plan=plan)), 2)


class TestCardPathFilter(unittest.TestCase):
    def test_paths_found_anywhere_in_string(self) -> None:
        for text in (
            "Page 2: see /Users/username/plan.pdf",
            "/home/username/a.pdf",
            "was at /Volumes/Example/a.pdf",
            "/mnt/c/a.pdf",
            "tmp at /private/tmp/a.pdf",
            "C:\\Users\\username\\a.pdf",
            "see D:/proj/a.pdf",
            "\\\\server\\share\\a.pdf",
            "link file:///Users/username/a.pdf",
            "open ~/plans/a.pdf",
        ):
            with self.subTest(text=text):
                self.assertTrue(card_check.has_local_path(text))

    def test_urls_and_plain_text_are_kept(self) -> None:
        for text in (
            "https://example.com/home/x/a.pdf",
            "see http://host/Users/x",
            "Room 1.04 Buero",
            "M 1:100",
            "WC/Dusche",
        ):
            with self.subTest(text=text):
                self.assertFalse(card_check.has_local_path(text))

    def test_safe_raw_keeps_text_and_basename(self) -> None:
        self.assertEqual(_safe_raw("Page 2: see /Users/username/plan.pdf"), "Page 2: see plan.pdf")
        self.assertEqual(_safe_raw("C:\\Users\\username\\a.pdf"), "a.pdf")
        url = "docs at https://example.com/Users/a"
        self.assertEqual(_safe_raw(url), url)

    def test_relative_paths_are_kept(self) -> None:
        for text in ("docs/home/a.pdf", "../var/a.pdf"):
            with self.subTest(text=text):
                self.assertFalse(card_check.has_local_path(text))
                self.assertEqual(_safe_raw(text), text)

    def test_context_filter_finds_paths_anywhere(self) -> None:
        for text in ("Page 2: see /Users/username/plan.pdf", "see D:/proj/a.pdf", "/home/username/a.pdf"):
            with self.subTest(text=text):
                self.assertFalse(_valid_context_str("title", text))
        for text in ("see https://example.com/home/x/a.pdf", "docs/home/a.pdf", "Grundriss EG"):
            with self.subTest(text=text):
                self.assertTrue(_valid_context_str("title", text))


class TestLoopbackResolution(unittest.TestCase):
    URL = "http://localhost:1234/v1"

    @staticmethod
    def _resolver(*addresses: str):
        # Replaces the system lookup, so the test does not depend on this machine's hosts file.
        infos = [(0, 0, 0, "", (a, 0)) for a in addresses]
        return mock.patch("vectorpdf_json.llm_assist.socket.getaddrinfo", return_value=infos)

    def test_localhost_accepted_when_all_addresses_are_loopback(self) -> None:
        with self._resolver("127.0.0.1", "::1"):
            self.assertEqual(ensure_loopback_url(self.URL), self.URL)

    def test_localhost_refused_when_any_address_is_not_loopback(self) -> None:
        for addresses in (("192.0.2.10",), ("127.0.0.1", "192.0.2.10"), ()):
            with self.subTest(addresses=addresses), self._resolver(*addresses):
                with self.assertRaises(ValueError):
                    ensure_loopback_url(self.URL)

    def test_redirect_to_remapped_localhost_is_refused(self) -> None:
        with self._resolver("192.0.2.10"), self.assertRaises(ValueError):
            _LoopbackRedirectHandler().redirect_request(None, None, 302, "Found", {}, self.URL)


class TestMcpDependency(unittest.TestCase):
    def test_mcp_pinned_below_2(self) -> None:
        text = (_REPO / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"mcp>=1.20.0,<2"', text)

    def test_missing_fastmcp_gives_one_line_error(self) -> None:
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(sys.modules, {"mcp.server.fastmcp": None}), \
                contextlib.redirect_stderr(err):
            rc = cli.main(["mcp", "--out", tmp, "--history-dir", tmp])
        self.assertEqual(rc, 1)
        lines = err.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("[ERROR]"))
        self.assertIn("mcp", lines[0])


class TestRotatedSheetRooms(unittest.TestCase):
    """A rotated sheet puts the legend and title block headings on one line; the room stamp there must survive."""

    def _span(self, text: str, y0: float, x0: float = 0.9) -> TextSpan:
        return TextSpan(text=text, bbox_norm=[x0, y0, x0 + 0.01, y0 + 0.1], bbox_pt=[0.0, 0.0, 1.0, 1.0])

    def test_band_without_height_claims_nothing(self) -> None:
        for heading in ("LEGENDE / LEGEND", "REVISION HISTORY"):
            zones = segment_sheet_zones([
                self._span("PLANKOPF / TITLE BLOCK", 0.071), self._span(heading, 0.071, 0.82),
                self._span("Room 1.04 Meeting NRF 18.40 m2", 0.071, 0.8),
            ])
            self.assertIn("Room 1.04 Meeting NRF 18.40 m2",
                          [s.text for s in zones.spans_by_zone["drawing_body"]], heading)

    def test_legend_band_above_title_block_still_works(self) -> None:
        zones = segment_sheet_zones([
            self._span("LEGENDE / LEGEND", 0.40), self._span("F90 wall", 0.45),
            self._span("PLANKOPF / TITLE BLOCK", 0.80),
        ])
        self.assertIn("F90 wall", [s.text for s in zones.spans_by_zone["legend"]])

    def test_every_backend_finds_the_room(self) -> None:
        backends = ["pypdf"] + (["pymupdf", "dual"] if pymupdf_available() else [])
        with tempfile.TemporaryDirectory() as td:
            pdf = generate_all_fixtures(Path(td))["mismatch_rotated"]
            for backend in backends:
                page = run_extraction(pdf, backend=backend).fused.pages[0]
                zones = segment_sheet_zones([s for s in page.text_spans if s.hidden_reason is None])
                body = " ".join(s.text for s in zones.spans_by_zone["drawing_body"])
                self.assertIn("Room 1.04 Meeting", body, backend)


if __name__ == "__main__":
    unittest.main()
