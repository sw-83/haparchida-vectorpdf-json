# SPDX-License-Identifier: Apache-2.0
"""Default Apache-2.0 compatible PDF backend powered by pypdf (BSD-3-Clause).

Strengths:
- Zero copyleft dependencies; 100% Apache-2.0 compatible core.
- Direct, transparent inspection of PDF /OCProperties, /OCGs, /OFF hidden layers,
  raw /Info metadata, and exact content-stream vector + BDC /OC operators.
- Full /ToUnicode CMap text decoding via `extract_text(visitor_text=...)` with
  co-linear glyph merging and `/Rotate` upright coordinate normalization.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.generic import ArrayObject, ContentStream, DictionaryObject, IndirectObject

from ..models import OCGLayer, SheetGeometry, TextSpan, VectorStyleSummary
from ..ocg import classify_ocg_layers
from .base import (
    PT_TO_MM,
    BackendDocumentExtraction,
    BackendPageExtraction,
    PDFBackend,
    classify_vector_drawing,
    detect_sheet_format,
)


def _resolve(obj: Any) -> Any:
    if isinstance(obj, IndirectObject):
        return obj.get_object()
    return obj


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(float(r) * 255))))
    gi = max(0, min(255, int(round(float(g) * 255))))
    bi = max(0, min(255, int(round(float(b) * 255))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _is_printable_text(txt: str) -> bool:
    if not txt:
        return False
    printable = sum(1 for ch in txt if ch.isprintable() and ord(ch) >= 32)
    return printable / len(txt) >= 0.75


def _to_upright_top_left(
    x_bl: float,
    y_bl: float,
    raw_w: float,
    raw_h: float,
    rot: int,
) -> tuple[float, float]:
    """Map PDF bottom-left unrotated (x, y) -> upright top-left (vx, vy) in pt."""
    if rot == 90:
        # Clockwise 90 deg: visual width = raw_h, visual height = raw_w
        return y_bl, x_bl
    if rot == 180:
        return raw_w - x_bl, y_bl
    if rot == 270:
        return raw_h - y_bl, raw_w - x_bl
    return x_bl, raw_h - y_bl


def _extract_document_ocgs(reader: PdfReader) -> tuple[dict[str, bool], dict[int, str]]:
    """Return ({layer_name: visible}, {indirect_idnum: layer_name}) from /OCProperties."""
    root = _resolve(reader.trailer.get("/Root"))
    if not isinstance(root, DictionaryObject):
        return {}, {}
    oc_props = _resolve(root.get("/OCProperties"))
    if not isinstance(oc_props, DictionaryObject):
        return {}, {}

    off_ids: set[int] = set()
    on_ids: set[int] = set()
    base_state = "/ON"
    default_cfg = _resolve(oc_props.get("/D"))
    if isinstance(default_cfg, DictionaryObject):
        bs = default_cfg.get("/BaseState")
        if bs:
            base_state = str(bs)
        off_arr = _resolve(default_cfg.get("/OFF"))
        if isinstance(off_arr, ArrayObject):
            for item in off_arr:
                if isinstance(item, IndirectObject):
                    off_ids.add(item.idnum)
        on_arr = _resolve(default_cfg.get("/ON"))
        if isinstance(on_arr, ArrayObject):
            for item in on_arr:
                if isinstance(item, IndirectObject):
                    on_ids.add(item.idnum)

    layer_visibility: dict[str, bool] = {}
    id_to_name: dict[int, str] = {}
    ocgs = _resolve(oc_props.get("/OCGs"))
    if isinstance(ocgs, ArrayObject):
        for item in ocgs:
            idnum = item.idnum if isinstance(item, IndirectObject) else None
            ocg_dict = _resolve(item)
            if not isinstance(ocg_dict, DictionaryObject):
                continue
            name = str(ocg_dict.get("/Name", f"OCG_{idnum or len(layer_visibility)}"))
            if idnum is not None:
                id_to_name[idnum] = name
                if idnum in off_ids:
                    visible = False
                elif idnum in on_ids:
                    visible = True
                else:
                    visible = base_state != "/OFF"
            else:
                visible = base_state != "/OFF"
            layer_visibility[name] = visible

    return layer_visibility, id_to_name


def _page_oc_resource_map(page: Any, id_to_name: dict[int, str]) -> dict[str, str]:
    """Map page /Resources /Properties keys (e.g. '/MC0') -> OCG layer name."""
    mapping: dict[str, str] = {}
    resources = _resolve(page.get("/Resources"))
    if not isinstance(resources, DictionaryObject):
        return mapping
    props = _resolve(resources.get("/Properties"))
    if not isinstance(props, DictionaryObject):
        return mapping
    for key, val in props.items():
        if isinstance(val, IndirectObject) and val.idnum in id_to_name:
            mapping[str(key)] = id_to_name[val.idnum]
        else:
            obj = _resolve(val)
            if isinstance(obj, DictionaryObject) and "/Name" in obj:
                mapping[str(key)] = str(obj["/Name"])
    return mapping


def _merge_colinear_fragments(raw_frags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge character/kerned glyph fragments that lie on the same baseline."""
    if not raw_frags:
        return []
    merged: list[dict[str, Any]] = []
    for frag in raw_frags:
        if not merged:
            merged.append(dict(frag))
            continue
        prev = merged[-1]
        dx_dir, dy_dir = prev["ux"], prev["uy"]
        same_dir = (abs(dx_dir - frag["ux"]) < 0.08) and (abs(dy_dir - frag["uy"]) < 0.08)
        if same_dir:
            rel_x = frag["tx"] - prev["end_tx"]
            rel_y = frag["ty"] - prev["end_ty"]
            along = rel_x * dx_dir + rel_y * dy_dir
            perp = abs(-rel_x * dy_dir + rel_y * dx_dir)
            eff_sz = max(prev["eff_size"], 4.0)
            if perp <= max(1.8, eff_sz * 0.25) and -eff_sz * 0.4 <= along <= eff_sz * 1.6:
                sep = " " if (along > eff_sz * 0.28 and not prev["text"].endswith(" ") and not frag["text"].startswith(" ")) else ""
                prev["text"] = prev["text"] + sep + frag["text"]
                prev["end_tx"] = frag["end_tx"]
                prev["end_ty"] = frag["end_ty"]
                continue
        merged.append(dict(frag))
    return merged


class PyPdfBackend(PDFBackend):
    name = "pypdf"

    def extract(
        self,
        pdf_path: Path,
        *,
        export_crops_dir: Path | None = None,
    ) -> BackendDocumentExtraction:
        reader = PdfReader(str(pdf_path))
        pdf_info_raw: dict[str, str] = {}
        if reader.metadata:
            for k, v in reader.metadata.items():
                if v is not None:
                    pdf_info_raw[str(k).lstrip("/")] = str(v)

        doc_ocgs, id_to_name = _extract_document_ocgs(reader)
        pages_out: list[BackendPageExtraction] = []
        doc_warnings: list[str] = []

        if export_crops_dir is not None:
            doc_warnings.append(
                "pypdf backend does not render PNG crops; install optional 'pymupdf' or use '--backend dual' for visual crops."
            )

        for idx, page in enumerate(reader.pages, start=1):
            box = page.mediabox
            raw_w = float(box.width)
            raw_h = float(box.height)
            rot = int(page.get("/Rotate", 0) or 0) % 360
            if rot in (90, 270):
                eff_w, eff_h = raw_h, raw_w
            else:
                eff_w, eff_h = raw_w, raw_h

            width_mm = eff_w * PT_TO_MM
            height_mm = eff_h * PT_TO_MM
            orientation = (
                "landscape" if width_mm > height_mm else ("portrait" if height_mm > width_mm else "square")
            )
            fmt = detect_sheet_format(width_mm, height_mm)

            prop_to_ocg = _page_oc_resource_map(page, id_to_name)
            layer_prim_counts: Counter[str] = Counter()
            layer_text_counts: Counter[str] = Counter()

            vec = VectorStyleSummary()
            stroke_widths: Counter[float] = Counter()
            colors: Counter[str] = Counter()
            cur_width = 1.0
            cur_stroke_hex = "#000000"
            cur_fill_hex = "#000000"
            cur_dashed = False
            oc_stack: list[str | None] = []

            # Map (round(tx,1), round(ty,1)) -> OCG layer from content stream + capture hidden OCG strings
            coord_to_layer: dict[tuple[int, int], str] = {}
            hidden_ocg_texts: set[str] = set()
            hidden_spans: list[TextSpan] = []

            try:
                content = ContentStream(page.get_contents(), reader)
                in_text = False
                tx, ty = 0.0, 0.0
                font_name = ""
                font_size = 0.0
                for operands, operator in content.operations:
                    op = operator.decode("latin1") if isinstance(operator, bytes) else str(operator)
                    cur_layer = next((x for x in reversed(oc_stack) if x is not None), None)

                    if op == "BDC" and len(operands) >= 2:
                        tag = str(operands[0])
                        prop_key = str(operands[1])
                        if tag == "/OC" and prop_key in prop_to_ocg:
                            oc_stack.append(prop_to_ocg[prop_key])
                        else:
                            oc_stack.append(None)
                    elif op == "EMC" and oc_stack:
                        oc_stack.pop()
                    elif op == "w" and operands:
                        try:
                            cur_width = round(float(operands[0]), 3)
                        except (TypeError, ValueError):
                            pass
                    elif op == "d" and operands:
                        arr = operands[0]
                        cur_dashed = bool(isinstance(arr, list) and len(arr) > 0)
                    elif op == "RG" and len(operands) == 3:
                        cur_stroke_hex = _rgb_to_hex(operands[0], operands[1], operands[2])
                    elif op == "rg" and len(operands) == 3:
                        cur_fill_hex = _rgb_to_hex(operands[0], operands[1], operands[2])
                    elif op == "G" and len(operands) == 1:
                        cur_stroke_hex = _rgb_to_hex(operands[0], operands[0], operands[0])
                    elif op == "g" and len(operands) == 1:
                        cur_fill_hex = _rgb_to_hex(operands[0], operands[0], operands[0])
                    elif op == "l":
                        vec.lines += 1
                    elif op in ("c", "v", "y"):
                        vec.curves += 1
                    elif op == "re":
                        vec.rectangles += 1
                    elif op in ("S", "s"):
                        vec.stroked_paths += 1
                        vec.total_primitives += 1
                        stroke_widths[cur_width] += 1
                        colors[cur_stroke_hex] += 1
                        if cur_dashed:
                            vec.dash_pattern_paths += 1
                        if cur_layer:
                            layer_prim_counts[cur_layer] += 1
                    elif op in ("f", "F", "f*"):
                        vec.filled_paths += 1
                        vec.total_primitives += 1
                        colors[cur_fill_hex] += 1
                        if cur_layer:
                            layer_prim_counts[cur_layer] += 1
                    elif op in ("B", "B*", "b", "b*"):
                        vec.stroked_paths += 1
                        vec.filled_paths += 1
                        vec.total_primitives += 1
                        stroke_widths[cur_width] += 1
                        colors[cur_stroke_hex] += 1
                        colors[cur_fill_hex] += 1
                        if cur_dashed:
                            vec.dash_pattern_paths += 1
                        if cur_layer:
                            layer_prim_counts[cur_layer] += 1
                    elif op == "BT":
                        in_text = True
                        tx, ty = 0.0, 0.0
                    elif op == "ET":
                        in_text = False
                    elif in_text and op == "Tf" and len(operands) >= 2:
                        font_name = str(operands[0]).lstrip("/")
                        try:
                            font_size = float(operands[1])
                        except (TypeError, ValueError):
                            font_size = 0.0
                    elif in_text and op == "Tm" and len(operands) >= 6:
                        try:
                            tx = float(operands[4])
                            ty = float(operands[5])
                        except (TypeError, ValueError):
                            pass
                    elif in_text and op in ("Td", "TD") and len(operands) >= 2:
                        try:
                            tx += float(operands[0])
                            ty += float(operands[1])
                        except (TypeError, ValueError):
                            pass
                    elif in_text and op in ("Tj", "TJ", "'", '"') and operands:
                        if op == "TJ" and isinstance(operands[0], list):
                            raw_txt = "".join(str(x) for x in operands[0] if isinstance(x, str)).strip()
                        else:
                            raw_txt = str(operands[0]).strip()
                        if cur_layer:
                            coord_to_layer[(int(round(tx / 4.0)), int(round(ty / 4.0)))] = cur_layer
                            layer_text_counts[cur_layer] += 1
                            if not doc_ocgs.get(cur_layer, True) and _is_printable_text(raw_txt):
                                hidden_ocg_texts.add(raw_txt)
                                vx, vy = _to_upright_top_left(tx, ty, raw_w, raw_h, rot)
                                nx = max(0.0, min(1.0, vx / max(eff_w, 1.0)))
                                ny = max(0.0, min(1.0, vy / max(eff_h, 1.0)))
                                hidden_spans.append(
                                    TextSpan(
                                        text=raw_txt,
                                        bbox_norm=[round(nx, 4), round(ny, 4), round(min(1.0, nx + 0.08), 4), round(min(1.0, ny + 0.015), 4)],
                                        bbox_pt=[round(vx, 2), round(vy, 2), round(vx + 40.0, 2), round(vy + 10.0, 2)],
                                        font=font_name,
                                        size_pt=round(font_size, 2),
                                        rotation_deg=float(rot),
                                        ocg_layer=cur_layer,
                                        hidden_reason=f"ocg_layer_off:{cur_layer}",
                                        source_backend=self.name,
                                    )
                                )
            except Exception as exc:
                doc_warnings.append(f"Page {idx}: pypdf content-stream walk partial failure: {exc}")

            # Extract /ToUnicode-decoded text spans via visitor_text
            raw_frags: list[dict[str, Any]] = []

            def _visitor(text: str, _cm: Any, tm: Any, font_dict: Any, fsize: float) -> None:
                if not text or not text.strip():
                    return
                clean = text.strip()
                if not _is_printable_text(clean):
                    return
                a, b = float(tm[0]), float(tm[1])
                tx_v, ty_v = float(tm[4]), float(tm[5])
                scale = math.hypot(a, b) or 1.0
                eff_sz = max(1.0, float(fsize or 1.0) * scale)
                ux, uy = a / scale, b / scale
                adv = len(clean) * eff_sz * 0.52
                fname = ""
                if isinstance(font_dict, dict) and "/BaseFont" in font_dict:
                    fname = str(font_dict["/BaseFont"]).lstrip("/")
                raw_frags.append(
                    {
                        "text": clean,
                        "tx": tx_v,
                        "ty": ty_v,
                        "end_tx": tx_v + ux * adv,
                        "end_ty": ty_v + uy * adv,
                        "ux": ux,
                        "uy": uy,
                        "eff_size": eff_sz,
                        "font": fname,
                    }
                )

            try:
                page.extract_text(visitor_text=_visitor)
            except Exception as exc:
                doc_warnings.append(f"Page {idx}: pypdf visitor_text partial failure: {exc}")

            merged_frags = _merge_colinear_fragments(raw_frags)
            text_spans: list[TextSpan] = []

            for mf in merged_frags:
                for line_txt in mf["text"].splitlines():
                    line_txt = line_txt.strip()
                    if not line_txt or line_txt in hidden_ocg_texts:
                        continue
                    key = (int(round(mf["tx"] / 4.0)), int(round(mf["ty"] / 4.0)))
                    layer = coord_to_layer.get(key)
                    if layer and not doc_ocgs.get(layer, True):
                        continue  # Already quarantined in hidden_spans
                    vx0, vy0 = _to_upright_top_left(mf["tx"], mf["ty"], raw_w, raw_h, rot)
                    vx1, vy1 = _to_upright_top_left(mf["end_tx"], mf["end_ty"], raw_w, raw_h, rot)
                    x0 = min(vx0, vx1)
                    x1 = max(vx0, vx1, x0 + max(mf["eff_size"] * 0.5, 4.0))
                    y0 = min(vy0, vy1) - mf["eff_size"] * 0.8
                    y1 = max(vy0, vy1) + mf["eff_size"] * 0.2

                    hidden_reason = None
                    if x1 < -2.0 or y1 < -2.0 or x0 > eff_w + 2.0 or y0 > eff_h + 2.0:
                        hidden_reason = "off_page"
                    elif mf["eff_size"] < 1.5:
                        hidden_reason = "micro_font_lt_1.5pt"

                    angle = round((math.degrees(math.atan2(mf["uy"], mf["ux"])) - rot) % 360, 1)
                    if angle > 180:
                        angle = round(angle - 360, 1)

                    text_spans.append(
                        TextSpan(
                            text=line_txt,
                            bbox_norm=[
                                round(max(0.0, min(1.0, x0 / max(eff_w, 1.0))), 4),
                                round(max(0.0, min(1.0, y0 / max(eff_h, 1.0))), 4),
                                round(max(0.0, min(1.0, x1 / max(eff_w, 1.0))), 4),
                                round(max(0.0, min(1.0, y1 / max(eff_h, 1.0))), 4),
                            ],
                            bbox_pt=[round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                            font=mf["font"],
                            size_pt=round(mf["eff_size"], 2),
                            rotation_deg=angle,
                            ocg_layer=layer,
                            hidden_reason=hidden_reason,
                            source_backend=self.name,
                        )
                    )

            text_spans.extend(hidden_spans)

            vec.top_stroke_widths_pt = [
                {"width_pt": w, "count": c} for w, c in stroke_widths.most_common(6)
            ]
            vec.top_colors_hex = [
                {"hex": hx, "count": c} for hx, c in colors.most_common(8)
            ]

            ocg_layers: list[OCGLayer] = []
            for lname, is_vis in doc_ocgs.items():
                ocg_layers.append(
                    OCGLayer(
                        name=lname,
                        visible=is_vis,
                        primitive_count=layer_prim_counts.get(lname, 0),
                        text_count=layer_text_counts.get(lname, 0),
                        source_backend=self.name,
                    )
                )
            classify_ocg_layers(ocg_layers)

            visible_spans = [s for s in text_spans if s.hidden_reason is None]
            is_vec, reason = classify_vector_drawing(
                width_mm, height_mm, vec.total_primitives, len(visible_spans), len(ocg_layers)
            )
            geom = SheetGeometry(
                page_number=idx,
                width_pt=round(eff_w, 2),
                height_pt=round(eff_h, 2),
                width_mm=round(width_mm, 1),
                height_mm=round(height_mm, 1),
                rotation_deg=rot,
                orientation=orientation,
                detected_format=fmt,
                is_vector_drawing=is_vec,
                drawing_classification_reason=reason,
            )
            pages_out.append(
                BackendPageExtraction(
                    geometry=geom,
                    ocg_layers=ocg_layers,
                    vector_summary=vec,
                    text_spans=text_spans,
                )
            )

        return BackendDocumentExtraction(
            backend_name=self.name,
            pdf_info_raw=pdf_info_raw,
            pages=pages_out,
            warnings=doc_warnings,
            diagnostics={"page_count": len(pages_out), "ocg_total": len(doc_ocgs)},
        )
