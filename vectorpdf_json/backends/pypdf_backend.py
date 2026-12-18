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
from pypdf.generic import ArrayObject, ContentStream, DictionaryObject, IndirectObject, TextStringObject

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


def _extract_document_ocgs(reader: PdfReader) -> tuple[dict[str, bool], dict[int, str], dict[int, bool]]:
    """Return ({layer_name: visible}, {indirect_idnum: layer_name}, {indirect_idnum: visible}) from /OCProperties."""
    root = _resolve(reader.trailer.get("/Root"))
    if not isinstance(root, DictionaryObject):
        return {}, {}, {}
    oc_props = _resolve(root.get("/OCProperties"))
    if not isinstance(oc_props, DictionaryObject):
        return {}, {}, {}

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
    id_visible: dict[int, bool] = {}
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
                id_visible[idnum] = visible
            else:
                visible = base_state != "/OFF"
            layer_visibility[name] = visible

    return layer_visibility, id_to_name, id_visible


def _oc_state(ref: Any, id_to_name: dict[int, str], id_visible: dict[int, bool]) -> tuple[str, bool] | None:
    """(layer name, visible) of an /OC entry: a layer (OCG), or a membership dictionary (OCMD) that points to layers."""
    if isinstance(ref, IndirectObject) and ref.idnum in id_to_name:
        return id_to_name[ref.idnum], id_visible.get(ref.idnum, True)
    obj = _resolve(ref)
    if not isinstance(obj, DictionaryObject):
        return None
    if "/OCGs" not in obj:
        return (str(obj["/Name"]), True) if "/Name" in obj else None
    raw = obj.raw_get("/OCGs")
    members = raw if isinstance(raw, ArrayObject) else _resolve(raw) if isinstance(_resolve(raw), ArrayObject) else [raw]
    states = [st for st in (_oc_state(m, id_to_name, id_visible) for m in members) if st]
    if not states:
        return None
    on = [visible for _name, visible in states]
    policy = str(obj.get("/P", "/AnyOn"))
    visible = {"/AllOn": all(on), "/AnyOff": not all(on), "/AllOff": not any(on)}.get(policy, any(on))
    return next((name for name, state in states if state == visible), states[0][0]), visible


def _properties(resources: Any) -> Any:
    resources = _resolve(resources)
    props = _resolve(resources.get("/Properties")) if isinstance(resources, DictionaryObject) else None
    return props if isinstance(props, DictionaryObject) else None


def _marked_layer(operands: Any, props: Any, id_to_name: dict[int, str], id_visible: dict[int, bool]) -> tuple[str, bool] | None:
    """The layer a `BDC` operator opens; None for other marked content."""
    if len(operands) < 2 or str(operands[0]) != "/OC" or props is None or str(operands[1]) not in props:
        return None
    return _oc_state(props.raw_get(str(operands[1])), id_to_name, id_visible)


def _mult(m: Any, n: Any) -> list[float]:
    """The matrix that applies `m` first and then `n`."""
    return [
        m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5],
    ]


_SHOW_OPERATORS = {"Tj", "TJ", "'", '"'}


class _TextPass:
    """One run of pypdf's text extraction that keeps only the visible, or only the hidden, text of a page.

    The decision is made for each text operator and before pypdf joins pieces into lines, also inside Form XObjects. So
    hidden words can neither end up in a visible line nor remove the same words from the visible sheet.
    """

    def __init__(self, page: Any, id_to_name: dict[int, str], id_visible: dict[int, bool], *, hidden: bool) -> None:
        self.page, self.names, self.visible, self.hidden = page, id_to_name, id_visible, hidden
        self.fragments: list[dict[str, Any]] = []
        self.hidden_seen = False
        self.layer_counts: Counter[str] = Counter()
        self._base = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        self._resources = [page.get("/Resources")]
        self._layers: list[tuple[str, bool] | None] = []
        self._forms: list[tuple[list[float], int]] = []
        self._layer: str | None = None          # of the text that pypdf is collecting
        self._showing: str | None = None        # of the text operator that is being processed
        self._collecting = self._is_showing = False
        self._removed: list[tuple[Any, int, Any]] = []

    def run(self) -> list[dict[str, Any]]:
        self.page.extract_text(
            visitor_operand_before=self._before, visitor_operand_after=self._after, visitor_text=self._text
        )
        return self.fragments

    def _state(self) -> tuple[str | None, bool]:
        """(layer, hidden): the innermost layer, or the one that is switched off."""
        off = next((s for s in reversed(self._layers) if s and not s[1]), None)
        if off:
            return off[0], True
        return next((s[0] for s in reversed(self._layers) if s), None), False

    def _form(self, operands: Any) -> Any:
        resources = _resolve(self._resources[-1])
        xobjects = _resolve(resources.get("/XObject")) if isinstance(resources, DictionaryObject) else None
        form = _resolve(xobjects.get(str(operands[0]))) if operands and isinstance(xobjects, DictionaryObject) else None
        return form if isinstance(form, DictionaryObject) and form.get("/Subtype") == "/Form" else None

    def _before(self, operator: Any, operands: Any, cm: Any, _tm: Any) -> None:
        op = operator.decode("latin1") if isinstance(operator, bytes) else str(operator)
        if op == "BDC":
            self._layers.append(_marked_layer(operands, _properties(self._resources[-1]), self.names, self.visible))
        elif op == "BMC":
            self._layers.append(None)
        elif op == "EMC":
            floor = self._forms[-1][1] + 1 if self._forms else 0
            if len(self._layers) > floor:
                self._layers.pop()
        elif op == "Do":
            form = self._form(operands)
            self._forms.append((self._base, len(self._layers)))
            self._layers.append(_oc_state(form.raw_get("/OC"), self.names, self.visible) if form is not None and "/OC" in form else None)
            self._resources.append(form.get("/Resources", self._resources[-1]) if form is not None else self._resources[-1])
            matrix = _resolve(form.get("/Matrix")) if form is not None else None
            inner = [float(v) for v in matrix] if isinstance(matrix, ArrayObject) and len(matrix) == 6 else [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            self._base = _mult(inner, _mult(cm, self._base))
        elif op in _SHOW_OPERATORS and operands:
            layer, off = self._state()
            self.hidden_seen |= off
            if layer:
                self.layer_counts[layer] += 1
            if off != self.hidden:              # not wanted in this run: pypdf gets an empty string instead
                at = len(operands) - 1
                self._removed.append((operands, at, operands[at]))
                operands[at] = ArrayObject() if op == "TJ" else TextStringObject("")
            else:
                self._showing, self._is_showing = layer, True
                if not self._collecting:
                    self._layer, self._collecting = layer, True

    def _after(self, operator: Any, operands: Any, _cm: Any, _tm: Any) -> None:
        op = operator.decode("latin1") if isinstance(operator, bytes) else str(operator)
        if op == "Do" and self._forms:
            self._base, depth = self._forms.pop()
            del self._layers[depth:]
            self._resources.pop()
        elif op in _SHOW_OPERATORS:
            self._is_showing = False
            while self._removed and self._removed[-1][0] is operands:
                kept, at, value = self._removed.pop()
                kept[at] = value

    def _text(self, text: str, cm: Any, tm: Any, font_dict: Any, size: float) -> None:
        if not text or not text.strip() or not self._collecting:
            return                              # older pypdf versions report the text of a form a second time, after the form
        layer = self._layer
        self._layer, self._collecting = self._showing, self._is_showing
        clean = text.strip()
        if not _is_printable_text(clean):
            return
        m = _mult(tm, _mult(cm, self._base))
        scale = math.hypot(m[0], m[1]) or 1.0
        eff_sz = float(size or 1.0) * scale
        ux, uy = m[0] / scale, m[1] / scale
        adv = len(clean) * eff_sz * 0.52
        fname = ""
        if isinstance(font_dict, dict) and "/BaseFont" in font_dict:
            fname = str(font_dict["/BaseFont"]).lstrip("/")
        self.fragments.append(
            {
                "text": clean,
                "tx": m[4],
                "ty": m[5],
                "end_tx": m[4] + ux * adv,
                "end_ty": m[5] + uy * adv,
                "ux": ux,
                "uy": uy,
                "eff_size": eff_sz,
                "font": fname,
                "layer": layer,
                "spaced": (text[:1] == " ", text[-1:] == " "),  # pypdf saw a gap before or after this piece
            }
        )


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
        if same_dir and prev.get("layer") == frag.get("layer"):
            rel_x = frag["tx"] - prev["end_tx"]
            rel_y = frag["ty"] - prev["end_ty"]
            along = rel_x * dx_dir + rel_y * dy_dir
            perp = abs(-rel_x * dy_dir + rel_y * dx_dir)
            eff_sz = max(prev["eff_size"], 4.0)
            if perp <= max(1.8, eff_sz * 0.25) and -eff_sz * 0.4 <= along <= eff_sz * 1.6:
                gap = along > eff_sz * 0.28 or prev.get("spaced", (False, False))[1] or frag.get("spaced", (False, False))[0]
                sep = " " if (gap and not prev["text"].endswith(" ") and not frag["text"].startswith(" ")) else ""
                prev["text"] = prev["text"] + sep + frag["text"]
                prev["end_tx"] = frag["end_tx"]
                prev["end_ty"] = frag["end_ty"]
                prev["spaced"] = (prev.get("spaced", (False, False))[0], frag.get("spaced", (False, False))[1])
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

        doc_ocgs, id_to_name, id_visible = _extract_document_ocgs(reader)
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
            box_x, box_y = float(box.left), float(box.bottom)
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

            properties = _properties(page.get("/Resources"))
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

            try:
                content = ContentStream(page.get_contents(), reader)
                for operands, operator in content.operations:
                    op = operator.decode("latin1") if isinstance(operator, bytes) else str(operator)
                    cur_layer = next((x for x in reversed(oc_stack) if x is not None), None)

                    if op in ("BDC", "BMC"):
                        marked = _marked_layer(operands, properties, id_to_name, id_visible) if op == "BDC" else None
                        oc_stack.append(marked[0] if marked else None)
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
            except Exception as exc:
                doc_warnings.append(f"Page {idx}: pypdf content-stream walk partial failure: {exc}")

            # /ToUnicode-decoded text, first the visible and then the switched-off layers
            found: list[tuple[dict[str, Any], bool]] = []
            for hidden in (False, True):
                text_pass = _TextPass(page, id_to_name, id_visible, hidden=hidden)
                try:
                    text_pass.run()
                except Exception as exc:
                    doc_warnings.append(f"Page {idx}: pypdf visitor_text partial failure: {exc}")
                found.extend((frag, hidden) for frag in _merge_colinear_fragments(text_pass.fragments))
                if not hidden:
                    layer_text_counts = text_pass.layer_counts
                    if not text_pass.hidden_seen:
                        break

            text_spans: list[TextSpan] = []
            for mf, is_hidden in found:
                for line_txt in mf["text"].splitlines():
                    line_txt = line_txt.strip()
                    if not line_txt:
                        continue
                    layer = mf["layer"]
                    vx0, vy0 = _to_upright_top_left(mf["tx"] - box_x, mf["ty"] - box_y, raw_w, raw_h, rot)
                    vx1, vy1 = _to_upright_top_left(mf["end_tx"] - box_x, mf["end_ty"] - box_y, raw_w, raw_h, rot)
                    x0 = min(vx0, vx1)
                    x1 = max(vx0, vx1, x0 + max(mf["eff_size"] * 0.5, 4.0))
                    y0 = min(vy0, vy1) - mf["eff_size"] * 0.8
                    y1 = max(vy0, vy1) + mf["eff_size"] * 0.2

                    hidden_reason = None
                    if is_hidden:
                        hidden_reason = f"ocg_layer_off:{layer}"
                    elif x1 < -2.0 or y1 < -2.0 or x0 > eff_w + 2.0 or y0 > eff_h + 2.0:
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
