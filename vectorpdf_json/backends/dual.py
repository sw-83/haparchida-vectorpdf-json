# SPDX-License-Identifier: Apache-2.0
"""Dual-Backend Fusion Adapter (QOC-1).

Combines the Apache-2.0/BSD `pypdf` backend (authoritative /OCProperties, /OFF layers,
raw /Info, content-stream BDC /OC text attribution) with the optional `pymupdf` plugin
(C-speed vector drawings, exact rotated text bboxes, `get_texttrace()` outlined-text
coverage check, and optional visual crop rendering).

When `pymupdf` is not installed, gracefully degrades to pure `pypdf` and records that
fact transparently in `quality_audit`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..models import OCGLayer
from ..ocg import classify_ocg_layers
from .base import BackendDocumentExtraction, BackendPageExtraction
from .pymupdf_optional import PyMuPdfOptionalBackend, is_available as pymupdf_available
from .pypdf_backend import PyPdfBackend


@dataclass
class DualExtractionResult:
    fused: BackendDocumentExtraction
    backends_used: list[str] = field(default_factory=list)
    backend_agreement: dict[str, Any] = field(default_factory=dict)


def _merge_ocg_layers(pypdf_layers: list[OCGLayer], mupdf_layers: list[OCGLayer]) -> list[OCGLayer]:
    by_name: dict[str, OCGLayer] = {}
    for layer in pypdf_layers:
        by_name[layer.name] = OCGLayer(
            name=layer.name,
            visible=layer.visible,
            primitive_count=layer.primitive_count,
            text_count=layer.text_count,
            source_backend="pypdf",
        )
    for layer in mupdf_layers:
        if layer.name in by_name:
            existing = by_name[layer.name]
            existing.primitive_count = max(existing.primitive_count, layer.primitive_count)
            existing.source_backend = "dual"
        else:
            by_name[layer.name] = OCGLayer(
                name=layer.name,
                visible=layer.visible,
                primitive_count=layer.primitive_count,
                text_count=layer.text_count,
                source_backend="pymupdf",
            )
    return classify_ocg_layers(list(by_name.values()))


def run_extraction(
    pdf_path: Path,
    *,
    backend: str = "auto",
    export_crops_dir: Path | None = None,
) -> DualExtractionResult:
    """Run extraction using `pypdf`, optional `pymupdf`, or fused `dual` mode."""
    mode = backend.lower().strip()
    if mode == "auto":
        mode = "dual" if pymupdf_available() else "pypdf"

    if mode == "pypdf":
        res = PyPdfBackend().extract(pdf_path, export_crops_dir=export_crops_dir)
        return DualExtractionResult(
            fused=res,
            backends_used=["pypdf"],
            backend_agreement={"mode": "single_backend", "backend": "pypdf"},
        )

    if mode == "pymupdf":
        res = PyMuPdfOptionalBackend().extract(pdf_path, export_crops_dir=export_crops_dir)
        return DualExtractionResult(
            fused=res,
            backends_used=["pymupdf"],
            backend_agreement={"mode": "single_backend", "backend": "pymupdf"},
        )

    if mode != "dual":
        raise ValueError(f"Unsupported backend mode: {backend!r}. Expected auto|dual|pypdf|pymupdf.")

    pypdf_res = PyPdfBackend().extract(pdf_path, export_crops_dir=None)
    if not pymupdf_available():
        pypdf_res.warnings.append(
            "Dual backend requested, but optional 'pymupdf' is not installed; fell back to 'pypdf'."
        )
        return DualExtractionResult(
            fused=pypdf_res,
            backends_used=["pypdf"],
            backend_agreement={"mode": "dual_fallback_to_pypdf"},
        )

    mupdf_res = PyMuPdfOptionalBackend().extract(pdf_path, export_crops_dir=export_crops_dir)

    # Fuse PDF /Info (preserve all keys from both)
    merged_info = dict(pypdf_res.pdf_info_raw)
    for k, v in mupdf_res.pdf_info_raw.items():
        if k not in merged_info and v:
            merged_info[k] = v

    fused_pages: list[BackendPageExtraction] = []
    page_agreements: list[dict[str, Any]] = []
    n_pages = max(len(pypdf_res.pages), len(mupdf_res.pages))

    for i in range(n_pages):
        p_py = pypdf_res.pages[i] if i < len(pypdf_res.pages) else None
        p_mu = mupdf_res.pages[i] if i < len(mupdf_res.pages) else None
        if p_py and p_mu:
            merged_ocgs = _merge_ocg_layers(p_py.ocg_layers, p_mu.ocg_layers)
            # Keep pypdf's quarantined hidden-OCG text spans (MuPDF omits /OFF layer text)
            hidden_from_pypdf = [
                s for s in p_py.text_spans if (s.hidden_reason or "").startswith("ocg_layer_off:")
            ]
            # Use MuPDF's exact rotated bboxes for visible text, enriched with pypdf OCG layer tags where matched
            py_layer_by_text: dict[str, str] = {}
            for s in p_py.text_spans:
                if s.ocg_layer and s.hidden_reason is None:
                    py_layer_by_text.setdefault(s.text, s.ocg_layer)
            merged_spans = list(p_mu.text_spans)
            for s in merged_spans:
                if s.ocg_layer is None and s.text in py_layer_by_text:
                    s.ocg_layer = py_layer_by_text[s.text]
            merged_spans.extend(hidden_from_pypdf)

            # Pick richer vector summary (MuPDF get_drawings is usually more complete on complex XObjects)
            vec = (
                p_mu.vector_summary
                if p_mu.vector_summary.total_primitives >= p_py.vector_summary.total_primitives
                else p_py.vector_summary
            )
            fused_pages.append(
                BackendPageExtraction(
                    geometry=p_mu.geometry,
                    ocg_layers=merged_ocgs,
                    vector_summary=vec,
                    text_spans=merged_spans,
                    text_coverage_ratio=p_mu.text_coverage_ratio,
                    outlined_text_suspected=p_mu.outlined_text_suspected,
                    crop_assets=p_mu.crop_assets,
                    warnings=list(dict.fromkeys(p_py.warnings + p_mu.warnings)),
                )
            )
            page_agreements.append(
                {
                    "page": i + 1,
                    "pypdf_primitives": p_py.vector_summary.total_primitives,
                    "pymupdf_primitives": p_mu.vector_summary.total_primitives,
                    "pypdf_visible_spans": sum(1 for s in p_py.text_spans if s.hidden_reason is None),
                    "pymupdf_visible_spans": sum(1 for s in p_mu.text_spans if s.hidden_reason is None),
                    "pypdf_hidden_ocg_spans": len(hidden_from_pypdf),
                    "pypdf_ocgs": len(p_py.ocg_layers),
                    "pymupdf_ocgs": len(p_mu.ocg_layers),
                }
            )
        elif p_py:
            fused_pages.append(p_py)
        elif p_mu:
            fused_pages.append(p_mu)

    fused = BackendDocumentExtraction(
        backend_name="dual",
        pdf_info_raw=merged_info,
        pages=fused_pages,
        warnings=list(dict.fromkeys(pypdf_res.warnings + mupdf_res.warnings)),
        diagnostics={"page_count": len(fused_pages)},
    )
    return DualExtractionResult(
        fused=fused,
        backends_used=["pypdf", "pymupdf"],
        backend_agreement={"mode": "dual_fused", "pages": page_agreements},
    )
