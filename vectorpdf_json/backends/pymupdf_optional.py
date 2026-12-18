# SPDX-License-Identifier: Apache-2.0
"""Optional high-speed PDF backend plugin using PyMuPDF (fitz).

NOTE ON LICENSING:
PyMuPDF is licensed under AGPL-3.0 (not bundled with haparchida-vectorpdf-json).
This adapter is strictly optional and only activates if the user installs `pymupdf`
separately. Core functionality runs 100% on the Apache-2.0 compatible `pypdf` backend.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any

from ..models import OCGLayer, SheetGeometry, TextSpan, VectorStyleSummary
from ..ocg import classify_ocg_layers
from .base import (
    PT_TO_MM,
    BackendDocumentExtraction,
    BackendPageExtraction,
    BackendUnavailableError,
    PDFBackend,
    classify_vector_drawing,
    detect_sheet_format,
)


def is_available() -> bool:
    try:
        import fitz  # noqa: F401

        return True
    except Exception:
        return False


def _color_tuple_to_hex(color: Any) -> str | None:
    if not color or not isinstance(color, (tuple, list)):
        return None
    if len(color) == 1:
        v = max(0, min(255, int(round(float(color[0]) * 255))))
        return f"#{v:02X}{v:02X}{v:02X}"
    if len(color) >= 3:
        r = max(0, min(255, int(round(float(color[0]) * 255))))
        g = max(0, min(255, int(round(float(color[1]) * 255))))
        b = max(0, min(255, int(round(float(color[2]) * 255))))
        return f"#{r:02X}{g:02X}{b:02X}"
    return None


class PyMuPdfOptionalBackend(PDFBackend):
    name = "pymupdf"

    def extract(
        self,
        pdf_path: Path,
        *,
        export_crops_dir: Path | None = None,
    ) -> BackendDocumentExtraction:
        try:
            import fitz
        except Exception as exc:
            raise BackendUnavailableError(
                "Optional backend 'pymupdf' is not installed. Install it separately or use '--backend pypdf'."
            ) from exc

        doc = fitz.open(str(pdf_path))
        try:
            pdf_info_raw = {str(k): str(v) for k, v in (doc.metadata or {}).items() if v}
            ocg_map = doc.get_ocgs() or {}
            pages_out: list[BackendPageExtraction] = []
            doc_warnings: list[str] = []

            for idx, page in enumerate(doc, start=1):
                rect = page.rect
                eff_w, eff_h = float(rect.width), float(rect.height)
                width_mm = eff_w * PT_TO_MM
                height_mm = eff_h * PT_TO_MM
                rot = int(page.rotation or 0) % 360
                orientation = (
                    "landscape" if width_mm > height_mm else ("portrait" if height_mm > width_mm else "square")
                )
                fmt = detect_sheet_format(width_mm, height_mm)

                drawings = page.get_drawings()
                vec = VectorStyleSummary()
                stroke_widths: Counter[float] = Counter()
                colors: Counter[str] = Counter()
                layer_prim_counts: Counter[str] = Counter()

                for d in drawings:
                    vec.total_primitives += 1
                    layer_name = d.get("layer")
                    if layer_name:
                        layer_prim_counts[str(layer_name)] += 1
                    if d.get("color") is not None:
                        vec.stroked_paths += 1
                        hx = _color_tuple_to_hex(d.get("color"))
                        if hx:
                            colors[hx] += 1
                        w = d.get("width")
                        if w is not None:
                            stroke_widths[round(float(w), 3)] += 1
                    if d.get("fill") is not None:
                        vec.filled_paths += 1
                        hx = _color_tuple_to_hex(d.get("fill"))
                        if hx:
                            colors[hx] += 1
                    if d.get("dashes") and d.get("dashes") not in ("[] 0", ""):
                        vec.dash_pattern_paths += 1
                    for item in d.get("items", []):
                        kind = item[0]
                        if kind == "l":
                            vec.lines += 1
                        elif kind == "c":
                            vec.curves += 1
                        elif kind == "re":
                            vec.rectangles += 1

                vec.top_stroke_widths_pt = [
                    {"width_pt": w, "count": c} for w, c in stroke_widths.most_common(6)
                ]
                vec.top_colors_hex = [
                    {"hex": hx, "count": c} for hx, c in colors.most_common(8)
                ]

                text_spans: list[TextSpan] = []
                # PyMuPDF leaves out text outside the sheet. A second reading without the clip finds it: it is listed
                # as hidden, not dropped. The text on the sheet comes from the normal reading only.
                on_sheet = page.get_text("dict").get("blocks", [])
                everything = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_MEDIABOX_CLIP, clip=fitz.INFINITE_RECT()).get("blocks", [])
                rot_mat = page.rotation_matrix
                origin_x, origin_y = float(rect.x0), float(rect.y0)
                for block, off_page_only in [(b, False) for b in on_sheet] + [(b, True) for b in everything]:
                    if block.get("type") != 0:
                        continue
                    for line in block.get("lines", []):
                        dir_vec = line.get("dir", (1.0, 0.0))
                        # Adjust line direction by page rotation
                        raw_angle = math.degrees(math.atan2(-dir_vec[1], dir_vec[0]))
                        angle = round((raw_angle - rot) % 360, 1)
                        if angle > 180:
                            angle = round(angle - 360, 1)
                        for span in line.get("spans", []):
                            txt = str(span.get("text", "")).strip()
                            if not txt:
                                continue
                            # Transform unrotated get_text("dict") bbox into upright visual page.rect space
                            vis_rect = fitz.Rect(span.get("bbox", (0, 0, 0, 0))) * rot_mat
                            x0 = float(vis_rect.x0) - origin_x
                            y0 = float(vis_rect.y0) - origin_y
                            x1 = float(vis_rect.x1) - origin_x
                            y1 = float(vis_rect.y1) - origin_y
                            hidden_reason = None
                            if x1 < -2.0 or y1 < -2.0 or x0 > eff_w + 2.0 or y0 > eff_h + 2.0:
                                hidden_reason = "off_page"
                            elif float(span.get("size", 0)) < 1.5:
                                hidden_reason = "micro_font_lt_1.5pt"
                            if (hidden_reason == "off_page") != off_page_only:
                                continue
                            text_spans.append(
                                TextSpan(
                                    text=txt,
                                    bbox_norm=[
                                        round(max(0.0, min(1.0, x0 / max(eff_w, 1.0))), 4),
                                        round(max(0.0, min(1.0, y0 / max(eff_h, 1.0))), 4),
                                        round(max(0.0, min(1.0, x1 / max(eff_w, 1.0))), 4),
                                        round(max(0.0, min(1.0, y1 / max(eff_h, 1.0))), 4),
                                    ],
                                    bbox_pt=[round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                                    font=str(span.get("font", "")),
                                    size_pt=round(float(span.get("size", 0.0)), 2),
                                    rotation_deg=angle,
                                    hidden_reason=hidden_reason,
                                    source_backend=self.name,
                                )
                            )

                # Independent drawn-letter coverage check via get_texttrace()
                text_coverage_ratio: float | None = None
                outlined_suspected = False
                page_warnings: list[str] = []
                try:
                    traces = page.get_texttrace()
                    trace_chars = sum(len(t.get("chars", [])) for t in traces)
                    extracted_chars = sum(len(s.text) for s in text_spans if s.hidden_reason is None)
                    if trace_chars > 0:
                        text_coverage_ratio = round(min(1.0, extracted_chars / trace_chars), 4)
                        if text_coverage_ratio < 0.85:
                            page_warnings.append(
                                f"Low text coverage ratio ({text_coverage_ratio:.2%}); check for broken font maps."
                            )
                    elif vec.total_primitives >= 300 and extracted_chars < 40:
                        outlined_suspected = True
                        page_warnings.append(
                            "High vector density with very few text characters; CAD text may be outlined as vector strokes."
                        )
                except Exception as exc:
                    page_warnings.append(f"get_texttrace audit skipped: {exc}")

                ocg_layers: list[OCGLayer] = []
                for _xref, info in ocg_map.items():
                    lname = str(info.get("name", f"OCG_{_xref}"))
                    ocg_layers.append(
                        OCGLayer(
                            name=lname,
                            visible=bool(info.get("on", True)),
                            primitive_count=layer_prim_counts.get(lname, 0),
                            source_backend=self.name,
                        )
                    )
                classify_ocg_layers(ocg_layers)

                crop_assets: list[str] = []
                if export_crops_dir is not None:
                    export_crops_dir.mkdir(parents=True, exist_ok=True)
                    overview_path = export_crops_dir / f"{pdf_path.stem}_p{idx}_overview.png"
                    pix = page.get_pixmap(dpi=96)
                    pix.save(str(overview_path))
                    crop_assets.append(overview_path.name)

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
                        text_coverage_ratio=text_coverage_ratio,
                        outlined_text_suspected=outlined_suspected,
                        crop_assets=crop_assets,
                        warnings=page_warnings,
                    )
                )

            return BackendDocumentExtraction(
                backend_name=self.name,
                pdf_info_raw=pdf_info_raw,
                pages=pages_out,
                warnings=doc_warnings,
                diagnostics={"page_count": len(pages_out), "ocg_total": len(ocg_map)},
            )
        finally:
            doc.close()
