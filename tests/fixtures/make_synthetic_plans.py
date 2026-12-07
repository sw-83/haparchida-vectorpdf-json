# SPDX-License-Identifier: Apache-2.0
"""Pure-Python synthetic architectural vector PDF generator (zero copyleft deps).

Generates 4 deterministic architectural vector PDF fixtures with genuine PDF 1.5
/OCProperties CAD layers, vector paths (lines, rectangles, curves, fills, dashes),
Plankopf / Title Block, Legende / Legend, Revision History, and deliberate edge cases
(human filename-vs-Plankopf mismatch, rotated landscape, switched-off OCG layer).
"""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)


MM_TO_PT = 72.0 / 25.4


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_vector_pdf(
    out_path: Path,
    *,
    width_mm: float,
    height_mm: float,
    rotate: int = 0,
    title: str,
    creator: str,
    layers: list[tuple[str, bool, list[str]]],
) -> Path:
    """Create a real PDF 1.5 file with /OCProperties and per-layer vector + text streams."""
    writer = PdfWriter()
    w_pt = round(width_mm * MM_TO_PT, 2)
    h_pt = round(height_mm * MM_TO_PT, 2)
    page = writer.add_blank_page(width=w_pt, height=h_pt)
    if rotate:
        page[NameObject("/Rotate")] = NumberObject(rotate)

    # Register Helvetica standard Type1 font
    font_ref = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )

    ocg_refs = []
    off_refs = []
    prop_dict = DictionaryObject()
    stream_lines: list[str] = []

    for i, (layer_name, visible, ops) in enumerate(layers):
        ocg_ref = writer._add_object(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/OCG"),
                    NameObject("/Name"): TextStringObject(layer_name),
                }
            )
        )
        ocg_refs.append(ocg_ref)
        if not visible:
            off_refs.append(ocg_ref)
        mc_key = f"/MC{i}"
        prop_dict[NameObject(mc_key)] = ocg_ref
        stream_lines.append(f"/OC {mc_key} BDC")
        stream_lines.extend(ops)
        stream_lines.append("EMC")

    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref}),
            NameObject("/Properties"): prop_dict,
        }
    )

    stream_obj = DecodedStreamObject()
    stream_obj.set_data("\n".join(stream_lines).encode("latin1"))
    page[NameObject("/Contents")] = writer._add_object(stream_obj)

    oc_props = DictionaryObject(
        {
            NameObject("/OCGs"): ArrayObject(ocg_refs),
            NameObject("/D"): DictionaryObject(
                {
                    NameObject("/BaseState"): NameObject("/ON"),
                    NameObject("/OFF"): ArrayObject(off_refs),
                }
            ),
        }
    )
    writer._root_object[NameObject("/OCProperties")] = oc_props
    writer.add_metadata({"/Title": title, "/Creator": creator, "/Producer": "haparchida-synthetic-cad"})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as fh:
        writer.write(fh)
    return out_path


def _text_op(x: float, y: float, text: str, size: float = 10.0) -> str:
    return f"BT /F1 {size} Tf 1 0 0 1 {x:.1f} {y:.1f} Tm ({_escape_pdf_text(text)}) Tj ET"


def _floorplan_layers(*, revision: str, room_area: str, door_tag: str, dim_val: str, include_rev_cloud: bool) -> list[tuple[str, bool, list[str]]]:
    walls = [
        "1.4 w 0 0 0 RG",
        "80 80 1500 1400 re S",
        "80 780 m 1580 780 l S",
        "820 80 m 820 1480 l S",
        "0.85 0.15 0.15 rg 100 100 40 200 re f",  # Neubau red fill
        "0.95 0.85 0.10 rg 160 100 40 200 re f",  # Abbruch yellow fill
    ]
    doors = [
        "0.7 w 0 0 0.6 RG",
        "820 400 m 820 490 l S",
        "820 490 865 490 910 445 c S",
        _text_op(830, 460, f"Door T-104 {door_tag}", 11),
    ]
    grid = [
        "0.35 w [6 3] 0 d 0.4 0.4 0.4 RG",
        "80 50 m 80 1540 l S",
        "820 50 m 820 1540 l S",
        "1580 50 m 1580 1540 l S",
        "[] 0 d",
        _text_op(75, 1550, "Grid A", 10),
        _text_op(815, 1550, "Grid B", 10),
        _text_op(1575, 1550, "Grid C", 10),
    ]
    dims = [
        "0.5 w 0 0 0 RG",
        "80 60 m 820 60 l S",
        "820 60 m 1580 60 l S",
        _text_op(420, 65, "7.40 m", 10),
        _text_op(1180, 65, f"{dim_val} m", 10),
    ]
    text_and_plankopf = [
        "0.8 w 0 0 0 RG",
        "1700 80 620 460 re S",  # Plankopf box
        "1700 580 620 420 re S",  # Legende box
        _text_op(1720, 510, "PLANKOPF / TITLE BLOCK", 13),
        _text_op(1720, 480, "Plan-Nr: PRJ01-ARC-B1-01-GR-0101", 11),
        _text_op(1720, 455, f"Revision: {revision}", 11),
        _text_op(1720, 430, "Scale: 1:100", 11),
        _text_op(1720, 405, "Status: Shared S3", 11),
        _text_op(1720, 380, "Date: 2026-11-18", 11),
        _text_op(1720, 355, "Standard: DIN EN ISO 7200 / ISO 19650-2", 10),
        _text_op(1720, 970, "LEGENDE / LEGEND", 13),
        _text_op(1720, 940, "Red solid = New construction (Neubau)", 10),
        _text_op(1720, 915, "Yellow solid = Demolition (Abbruch)", 10),
        _text_op(1720, 890, "T30-RS = Fire-retardant smoke-tight door", 10),
        _text_op(1720, 740, "REVISION HISTORY / AENDERUNGSINDEX", 12),
        _text_op(1720, 715, "Rev B | 2026-10-29 | M.S. | MEP shafts updated", 9),
        _text_op(1720, 695, f"Rev {revision} | 2026-11-18 | M.S. | Fire door and room 1.04 updated", 9),
        _text_op(200, 1100, f"Room 1.04 Meeting NRF {room_area} m2 OKFF +3.20", 12),
        _text_op(200, 1060, "General Notes: Verify all dimensions on site per DIN 1356-1 and DIN 4109.", 10),
    ]
    rev_ops = [
        "1.2 w 0.85 0 0.55 RG",
        "780 380 800 360 850 380 c S",
        "850 380 920 380 940 430 c S",
        "940 430 940 500 880 510 c S",
        _text_op(900, 515, f"Rev {revision} Cloud", 10),
    ] if include_rev_cloud else ["0.5 w 0.5 0.5 0.5 RG 10 10 m 20 20 l S"]

    return [
        ("A-WALL-CUT", True, walls),
        ("A-DOOR", True, doors),
        ("S-GRID", True, grid),
        ("A-DIM", True, dims),
        ("G-ANNO-PLANKOPF", True, text_and_plankopf),
        ("G-REV-CLOUD", True, rev_ops),
    ]


def generate_all_fixtures(out_dir: Path) -> dict[str, Path]:
    """Generate all 4 synthetic architectural vector PDF fixtures."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # 1. Fixture A: DIN A1 Floor Plan Rev B
    paths["rev_b"] = _build_vector_pdf(
        out_dir / "PRJ01-ARC-B1-01-GR-0101_RevB.pdf",
        width_mm=841.0,
        height_mm=594.0,
        title="Floor Plan Level 01 - Rev B",
        creator="Archicad 28 (Synthetic)",
        layers=_floorplan_layers(
            revision="B", room_area="18.40", door_tag="T30", dim_val="3.45", include_rev_cloud=False
        ),
    )

    # 2. Fixture B: DIN A1 Floor Plan Rev C (chronological successor of Rev B)
    paths["rev_c"] = _build_vector_pdf(
        out_dir / "PRJ01-ARC-B1-01-GR-0101_RevC.pdf",
        width_mm=841.0,
        height_mm=594.0,
        title="Floor Plan Level 01 - Rev C",
        creator="Archicad 28 (Synthetic)",
        layers=_floorplan_layers(
            revision="C", room_area="21.20", door_tag="T30-RS", dim_val="3.55", include_rev_cloud=True
        ),
    )

    # 3. Fixture C: Human error mismatch + rotated landscape + switched-off OCG layer
    mismatch_layers: list[tuple[str, bool, list[str]]] = [
        (
            "A-WALL-CUT",
            True,
            [
                "1.4 w 0 0 0 RG",
                "80 80 1400 1400 re S",
                "80 780 m 1480 780 l S",
                "780 80 m 780 1480 l S",
            ]
            + [f"0.5 w 0 0 0 RG {100 + i * 40} 100 m {100 + i * 40} 1460 l S" for i in range(18)],
        ),
        (
            "G-ANNO-PLANKOPF",
            True,
            [
                "0.8 w 0 0 0 RG 80 1600 1400 620 re S",
                _text_op(120, 2140, "PLANKOPF / TITLE BLOCK", 13),
                _text_op(120, 2100, "Plan-Nr: PRJ01-ARC-B1-01-GR-0101", 11),
                _text_op(120, 2060, "Revision: B", 11),
                _text_op(120, 2020, "Scale: 1:100", 11),
                _text_op(120, 1980, "Status: Shared S2", 11),
                _text_op(120, 1940, "LEGENDE / LEGEND", 12),
                _text_op(120, 1900, "Room 1.04 Meeting NRF 18.40 m2", 11),
            ],
        ),
        (
            "A-INTERNAL-SCRATCH",
            False,  # Switched OFF in /OCProperties /D /OFF!
            [
                "0.5 w 0.5 0.5 0.5 RG 50 50 m 120 120 l S",
                _text_op(120, 1800, "INTERNAL HIDDEN NOTE DO NOT ISSUE TO CLIENT", 10),
            ],
        ),
    ]
    paths["mismatch_rotated"] = _build_vector_pdf(
        out_dir / "2026-11-20_PRJ01-ARC-B1-01-GR-0101_IndexC.pdf",
        width_mm=594.0,
        height_mm=841.0,
        rotate=90,  # Stored portrait, rotated 90 deg -> effective DIN A1 landscape
        title="Floor Plan Level 01 - Mismatch Edge Case",
        creator="Revit 2026 (Synthetic)",
        layers=mismatch_layers,
    )

    # 4. Fixture D: English ISO 19650 Multi-Scale Detail Sheet (DIN A3)
    detail_layers = [
        (
            "A-WALL-DETAIL",
            True,
            [
                "1.0 w 0 0 0 RG 40 40 700 500 re S",
                "0.5 w 0.2 0.2 0.2 RG 40 290 m 740 290 l S",
                "0.5 w 0.2 0.2 0.2 RG 390 40 m 390 540 l S",
            ]
            + [f"0.4 w 0 0 0 RG {60 + i * 15} 60 m {60 + i * 15} 260 l S" for i in range(18)],
        ),
        (
            "G-ANNO-TITLE",
            True,
            [
                _text_op(800, 480, "TITLE BLOCK", 12),
                _text_op(800, 455, "Drawing No: PRJ01-ARC-B1-01-DT-0404", 10),
                _text_op(800, 435, "Revision: A", 10),
                _text_op(800, 415, "Scale: 1:20 / 1:5", 10),
                _text_op(800, 395, "Status: WIP S0", 10),
                _text_op(800, 360, "LEGEND", 11),
                _text_op(800, 340, "Thermal insulation per ISO 19650-1", 9),
                _text_op(80, 500, "Detail D-04 Facade Window Sill (1:5)", 11),
            ],
        ),
    ]
    paths["detail_en"] = _build_vector_pdf(
        out_dir / "PRJ01-ARC-B1-01-DT-0404_RevA.pdf",
        width_mm=420.0,
        height_mm=297.0,
        title="Facade Window Sill Detail - Rev A",
        creator="AutoCAD 2026 (Synthetic)",
        layers=detail_layers,
    )

    return paths


if __name__ == "__main__":
    generated = generate_all_fixtures(Path(__file__).parent / "generated")
    for k, p in generated.items():
        print(f"Generated {k}: {p}")
