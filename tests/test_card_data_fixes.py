# SPDX-License-Identifier: Apache-2.0
"""Regression tests: values that reach the card, and through it haparchida-aec-orchestrator."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from vectorpdf_json.analyzer import derive_logical_plan_candidate, parse_filename_candidates
from vectorpdf_json.backends import pymupdf_available, run_extraction
from vectorpdf_json.cli import main
from vectorpdf_json.converter import convert_pdf
from vectorpdf_json.entities import extract_drawing_entities
from vectorpdf_json.models import ObservedMetadata, TextSpan
from vectorpdf_json.plankopf import parse_plankopf

LINES = "0 0 m 10 10 l S\n" * 30


def text(x: float, y: float, s: str, size: float = 10) -> str:
    escaped = s.replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {size} Tf 1 0 0 1 {x} {y} Tm ({escaped}) Tj ET\n"


def make_pdf(path: Path, content: str, *, box=(0, 0, 1684, 1191), layers=(), forms=(), membership=()) -> Path:
    """A one-page PDF. layers: (key, name, visible); forms: (key, content, layer key or None, matrix or None);
    membership: (key, layer key) pairs, each an /OCMD that points to one layer."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream(head: str, body: str) -> bytes:
        data = body.encode("cp1252")
        return f"<<{head}/Length {len(data)}>>stream\n".encode() + data + b"\nendstream"

    catalog, pages, page = add(b""), add(b""), add(b"")
    font = add(b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    ocg = {key: add(f"<</Type/OCG/Name({name})>>".encode()) for key, name, _on in layers}
    props = {**ocg, **{key: add(f"<</Type/OCMD/OCGs[{ocg[to]} 0 R]>>".encode()) for key, to in membership}}
    xobjects = []
    for key, body, layer, matrix in forms:
        head = f"/Type/XObject/Subtype/Form/BBox[0 0 5000 5000]/Resources<</Font<</F1 {font} 0 R>>>>"
        head += f"/OC {props[layer]} 0 R" if layer else ""
        head += f"/Matrix[{matrix}]" if matrix else ""
        xobjects.append(f"/{key} {add(stream(head, body))} 0 R")
    contents = add(stream("", content))
    off = " ".join(f"{ocg[key]} 0 R" for key, _name, on in layers if not on)
    every = " ".join(f"{n} 0 R" for n in ocg.values())
    oc = f"/OCProperties<</OCGs[{every}]/D<</OFF[{off}]>>>>" if layers else ""
    objects[catalog - 1] = f"<</Type/Catalog/Pages {pages} 0 R{oc}>>".encode()
    objects[pages - 1] = f"<</Type/Pages/Kids[{page} 0 R]/Count 1>>".encode()
    properties = " ".join(f"/{key} {n} 0 R" for key, n in props.items())
    objects[page - 1] = (
        f"<</Type/Page/Parent {pages} 0 R/MediaBox[{' '.join(map(str, box))}]/Contents {contents} 0 R/Resources<</Font<</F1 {font} 0 R>>"
        f"/Properties<<{properties}>>/XObject<<{' '.join(xobjects)}>>>>>>"
    ).encode()
    out, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)
    path.write_bytes(out)
    return path


def span(value: str, x: float = 0.3, y: float = 0.3) -> TextSpan:
    return TextSpan(text=value, bbox_norm=[x, y, x + 0.05, y + 0.01], bbox_pt=[0] * 4)


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def spans(self, path: Path, backend: str = "pypdf"):
        return run_extraction(path, backend=backend).fused.pages[0].text_spans


class PypdfPositionTests(Folder):
    """The default backend has to place text where it is printed."""

    def test_scaled_page_content(self) -> None:
        body = "q 0.1 0 0 0.1 0 0 cm\n" + text(12000, 1000, "Title block", 100) + "Q"
        (got,) = self.spans(make_pdf(self.dir / "a.pdf", body))
        self.assertIsNone(got.hidden_reason)
        self.assertAlmostEqual(got.bbox_pt[0], 1200, delta=1)
        self.assertAlmostEqual(got.size_pt, 10, delta=0.1)
        body = "q 10 0 0 10 0 0 cm\n" + text(120, 10, "Small units", 1) + "Q"
        (got,) = self.spans(make_pdf(self.dir / "b.pdf", body))
        self.assertIsNone(got.hidden_reason)
        self.assertAlmostEqual(got.size_pt, 10, delta=0.1)

    def test_page_box_that_does_not_start_at_zero(self) -> None:
        pdf = make_pdf(self.dir / "a.pdf", text(-800, -500, "bottom left") + text(700, 500, "top right"), box=(-842, -595.5, 842, 595.5))
        by_text = {s.text: s for s in self.spans(pdf)}
        self.assertTrue(all(s.hidden_reason is None for s in by_text.values()))
        self.assertAlmostEqual(by_text["bottom left"].bbox_pt[0], 42, delta=1)
        self.assertAlmostEqual(by_text["top right"].bbox_pt[0], 1542, delta=1)

    def test_text_in_a_moved_form(self) -> None:
        pdf = make_pdf(self.dir / "a.pdf", "q 1 0 0 1 500 0 cm /X Do Q\n" + text(10, 10, "after"),
                       forms=[("X", text(100, 100, "in form"), None, "2 0 0 2 0 0")])
        by_text = {s.text: s for s in self.spans(pdf)}
        self.assertAlmostEqual(by_text["in form"].bbox_pt[0], 700, delta=1)
        self.assertAlmostEqual(by_text["in form"].size_pt, 20, delta=0.1)
        self.assertAlmostEqual(by_text["after"].bbox_pt[0], 10, delta=1)


class HiddenLayerTests(Folder):
    LAYERS = (("H", "INTERNAL", False), ("V", "WALLS", True))

    def check(self, content: str, visible: list[str], hidden: list[str], **kw) -> None:
        got = self.spans(make_pdf(self.dir / "a.pdf", content, layers=self.LAYERS, **kw))
        self.assertEqual(sorted(s.text for s in got if s.hidden_reason is None), sorted(visible))
        self.assertEqual(sorted(s.text for s in got if s.hidden_reason == "ocg_layer_off:INTERNAL"), sorted(hidden))

    def test_form_on_a_hidden_layer(self) -> None:
        self.check(text(100, 900, "vis") + "/X Do\n", ["vis"], ["SECRET"], forms=[("X", text(100, 100, "SECRET"), "H", None)])
        self.check(text(100, 900, "vis") + "/OC /H BDC\n/X Do\nEMC\n", ["vis"], ["SECRET"], forms=[("X", text(100, 100, "SECRET"), None, None)])

    def test_visible_layer_inside_a_hidden_one(self) -> None:
        self.check("/OC /H BDC\n/OC /V BDC\n" + text(100, 100, "SECRET") + "EMC\nEMC\n" + text(100, 900, "vis"), ["vis"], ["SECRET"])

    def test_hidden_text_on_the_same_line(self) -> None:
        self.check(text(100, 100, "Raum 1") + "/OC /H BDC\n" + text(135, 100, "SECRET COST") + "EMC\n", ["Raum 1"], ["SECRET COST"])
        one = "BT /F1 10 Tf 1 0 0 1 100 100 Tm (Raum 1) Tj /OC /H BDC (SECRET) Tj EMC ET\n"
        self.check(one, ["Raum 1"], ["SECRET"])

    def test_same_words_on_a_visible_and_a_hidden_layer(self) -> None:
        self.check("/OC /H BDC\n" + text(100, 100, "OK") + "EMC\n" + text(900, 900, "OK"), ["OK"], ["OK"])

    def test_layer_membership(self) -> None:
        self.check("/OC /M BDC\n" + text(100, 100, "SECRET") + "EMC\n" + text(100, 900, "vis"), ["vis"], ["SECRET"], membership=[("M", "H")])

    def test_no_leak_into_the_written_files(self) -> None:
        pdf = make_pdf(self.dir / "a.pdf", LINES + text(100, 900, "vis") + "/X Do\n", layers=self.LAYERS,
                       forms=[("X", text(100, 100, "SECRET"), "H", None)])
        _doc, written = convert_pdf(pdf, out_dir=self.dir / "out", backend="pypdf")
        self.assertNotIn("SECRET", written["chunks"].read_text(encoding="utf-8"))
        self.assertNotIn("SECRET", written["card"].read_text(encoding="utf-8"))

    @unittest.skipUnless(pymupdf_available(), "PyMuPDF not installed")
    def test_both_backends_agree(self) -> None:
        pdf = make_pdf(self.dir / "a.pdf", text(100, 900, "vis") + "/X Do\n", layers=self.LAYERS,
                       forms=[("X", text(100, 100, "SECRET"), "H", None)])
        for backend in ("pypdf", "dual"):
            got = self.spans(pdf, backend)
            self.assertEqual([s.text for s in got if s.hidden_reason is None], ["vis"], backend)


class AreaTests(unittest.TestCase):
    def area(self, *lines: str):
        rooms = extract_drawing_entities([span(t, y=0.3 + 0.015 * i) for i, t in enumerate(lines)], [], [])["rooms"]
        return [(r["room_id"], r["area_m2"]) for r in rooms]

    def test_thousands(self) -> None:
        for written in ("1.234,50", "1 234,50", "1 234,50", "1,234.50"):
            self.assertEqual(self.area(f"Raum 0.01 Halle NRF {written} m²"), [("0.01", "1234.50")], written)
            self.assertEqual(self.area("0.01", "Halle", f"{written} m²"), [("0.01", "1234.50")], written)

    def test_plain_values_stay(self) -> None:
        for written, want in (("24,50", "24.50"), ("234.5", "234.5"), ("18", "18"), ("1234,50", "1234.50")):
            self.assertEqual(self.area(f"Raum 0.01 Halle NRF {written} m²"), [("0.01", want)], written)

    def test_unclear_separator_gives_no_area(self) -> None:
        self.assertEqual(self.area("Raum 0.01 Halle NRF 1.234 m²"), [("0.01", None)])


class RevisionAndPlanTests(Folder):
    def fields(self, *lines: str) -> dict:
        spans = [span(t, 0.8, 0.9) for t in lines]
        return parse_plankopf(spans, spans)["fields"]

    def test_words_are_not_revisions(self) -> None:
        self.assertEqual(self.fields("Rev. C", "Revision by: SW").get("revision"), "C")
        self.assertEqual(self.fields("Revision C", "Index der Änderungen").get("revision"), "C")
        self.assertIsNone(self.fields("Index", "Datum", "Name").get("revision"))
        self.assertIsNone(self.fields("Revision", "Date").get("revision"))

    def test_real_revisions_stay(self) -> None:
        for line, want in (("Rev. A", "A"), ("Index: b", "b"), ("Revision P02.01", "P02.01"), ("rev 03", "03"), ("Index AB", "AB"), ("REVISION: C01", "C01")):
            self.assertEqual(self.fields(line).get("revision"), want, line)

    def test_negated_status(self) -> None:
        self.assertNotEqual(str(self.fields("Nicht freigegeben").get("status")).casefold(), "freigegeben")
        self.assertNotEqual(str(self.fields("Not published").get("status")).casefold(), "published")
        self.assertEqual(self.fields("Freigegeben").get("status"), "Freigegeben")

    def test_plan_id_of_the_title_block_wins(self) -> None:
        for sheet in ("01", "02"):
            pdf = make_pdf(self.dir / f"{sheet}.pdf", LINES + text(100, 1100, "siehe Plan PRJ01-ARC-B1-00-GR-0100") + text(150, 1050, "DIN-EN-ISO-7200")
                           + text(1300, 120, "Title block") + text(1300, 100, f"PRJ01-ARC-B1-{sheet}-GR-01{sheet}"))
            self.assertEqual(convert_pdf(pdf, backend="pypdf")[0].logical_plan_candidate, f"PRJ01-ARC-B1-{sheet}-GR-01{sheet}")

    def test_file_names_are_not_cut_inside_a_word(self) -> None:
        def key(name: str) -> str:
            return derive_logical_plan_candidate(ObservedMetadata(filename_raw=name, filename_candidates=parse_filename_candidates(name)))
        self.assertEqual(key("Grundriss_Kindergarten.pdf"), "Grundriss_Kindergarten")
        self.assertEqual(key("Plan_Preview.pdf"), "Plan_Preview")
        self.assertEqual(key("Grundriss_EG_rev_B.pdf"), "Grundriss_EG")
        self.assertEqual(key("Grundriss_EG-IndexC.pdf"), "Grundriss_EG")


class OutputTests(Folder):
    def run_cli(self, *args: str) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = main([*args])
        return code, err.getvalue()

    def test_two_drawings_never_share_a_file(self) -> None:
        src, out = self.dir / "in", self.dir / "out"
        src.mkdir()
        for name in ("Ä1", "Ü1", "Plan A", "Plan_A"):
            make_pdf(src / f"{name}.pdf", LINES + text(100, 100, name))
        for _run in range(2):
            self.assertEqual(self.run_cli("convert", str(src), "--out", str(out), "--no-history", "--backend", "pypdf")[0], 0)
            names = {json.loads(p.read_text(encoding="utf-8"))["source_filename"] for p in out.glob("*.json") if not p.name.endswith(".card.json")}
            self.assertEqual(len(names), 4)
            self.assertEqual(len(list(out.glob("*.card.json"))), 4)

    def test_one_damaged_file_does_not_stop_the_folder(self) -> None:
        src, out = self.dir / "in", self.dir / "out"
        src.mkdir()
        make_pdf(src / "a.pdf", LINES + text(100, 100, "a"))
        (src / "b.pdf").write_bytes(b"not a pdf")
        make_pdf(src / "c_max@example.com.pdf", LINES + text(100, 100, "c"))
        code, err = self.run_cli("convert", str(src), "--out", str(out), "--no-history", "--backend", "pypdf")
        self.assertEqual(code, 1)
        self.assertIn("b.pdf", err)
        cards = sorted(out.glob("*.card.json"))
        self.assertEqual(len(cards), 2)
        self.assertFalse(any("@" in p.read_text(encoding="utf-8") for p in cards))

    def test_every_evidence_pointer_leads_somewhere(self) -> None:
        pdf = make_pdf(self.dir / "a.pdf", LINES + text(300, 600, "Raum 1.01 Flur NRF 10,0 m²") + text(1300, 120, "Title block")
                       + text(1300, 100, "PRJ01-ARC-B1-01-DR-A-0101") + text(1300, 80, "OKFF +3,20 m"))
        _doc, written = convert_pdf(pdf, out_dir=self.dir / "out", backend="pypdf")
        native = json.loads(written["json"].read_text(encoding="utf-8"))
        card = json.loads(written["card"].read_text(encoding="utf-8"))
        levels = 0
        for subject in card["subjects"]:
            for claim in subject["claims"]:
                node = native
                for token in claim["evidence"][len("native:/"):].split("/"):
                    node = node[int(token)] if isinstance(node, list) else node[token]
                levels += claim["key"] == "level_code"
        self.assertEqual(levels, 2)


class JoinTest(unittest.TestCase):
    def test_a_column_gap_is_kept_when_pieces_are_joined(self):
        from vectorpdf_json.backends.pypdf_backend import _merge_colinear_fragments

        def piece(s, tx, end, spaced):
            return {"text": s, "tx": tx, "ty": 0.0, "end_tx": end, "end_ty": 0.0, "ux": 1.0, "uy": 0.0, "eff_size": 8.0,
                    "font": "", "layer": None, "spaced": spaced}

        joined = _merge_colinear_fragments([piece("tap fitting", 0.0, 46.0, (False, False)), piece("Sanitary", 45.0, 78.0, (True, False))])
        self.assertEqual([f["text"] for f in joined], ["tap fitting Sanitary"])
        joined = _merge_colinear_fragments([piece("w", 0.0, 5.0, (False, False)), piece("all", 5.0, 18.0, (False, False))])
        self.assertEqual([f["text"] for f in joined], ["wall"])


if __name__ == "__main__":
    unittest.main()
