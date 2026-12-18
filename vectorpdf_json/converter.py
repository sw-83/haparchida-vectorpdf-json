# SPDX-License-Identifier: Apache-2.0
"""High-level converter pipeline."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .analyzer import analyze_document
from .assets import export_zone_crops
from .audit import compute_quality_audit
from .backends import run_extraction
from .card_writer import write_vectorpdf_card
from .context import apply_registry_context
from .contract import card_check
from .diff_engine import build_semantic_snapshot, compute_snapshot_diff
from .history import compare_and_record_history
from .llm_assist import request_llm_summary
from .models import SCHEMA_VERSION, ChronologicalComparison, DrawingDocument
from .render import write_outputs
from .schema_check import validate_drawing_dict


def _slugify(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
    return slug or "drawing"


def _free_slug(out_dir: Path, filename: str) -> str:
    """The file name for the results of a drawing. A name that another drawing already uses gets a short, stable suffix."""
    slug = _slugify(Path(filename).stem)
    taken = out_dir / f"{slug}.json"
    if taken.exists():
        try:
            owner = json.loads(taken.read_text(encoding="utf-8")).get("source_filename")
        except (OSError, ValueError, AttributeError):
            owner = None
        if owner and owner != filename:
            return f"{slug}_{hashlib.sha256(filename.encode('utf-8', 'surrogatepass')).hexdigest()[:6]}"
    return slug


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def convert_pdf(
    pdf_path: Path,
    *,
    out_dir: Path | None = None,
    backend: str = "auto",
    history_dir: Path | None = None,
    export_crops: bool = False,
    open_cde_metadata: dict[str, Any] | None = None,
    llm_assist_config: dict[str, Any] | None = None,
    generated_at: str | None = None,
    context_path: Path | None = None,
) -> tuple[DrawingDocument, dict[str, Path]]:
    """Convert a single architectural vector PDF into a DrawingDocument + output files."""
    pdf_path = Path(pdf_path)
    if pdf_path.suffix.lower() == ".dwg":
        raise ValueError(
            "DWG files are explicitly out of scope for haparchida-vectorpdf-json. "
            "Export a version-controlled vector PDF first."
        )
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    from . import __version__

    sha256 = _sha256_file(pdf_path)
    doc_id = sha256[:12]
    size_bytes = pdf_path.stat().st_size
    ingested_at = card_check.resolve_generated_at(generated_at)

    crops_dir = (out_dir / "assets") if (export_crops and out_dir is not None) else None
    dual_res = run_extraction(pdf_path, backend=backend, export_crops_dir=crops_dir)
    pages, observed, quality, logical_plan = analyze_document(pdf_path, dual_res)
    compute_quality_audit(pages, observed, quality)

    if crops_dir is not None:
        export_zone_crops(pdf_path, pages, crops_dir)

    open_cde_slot: dict[str, Any] = {
        "standard": "buildingSMART openCDE Documents API",
        "server_url": None,
        "document_id": None,
        "version_id": None,
        "status": None,
    }
    if open_cde_metadata:
        open_cde_slot.update(open_cde_metadata)

    doc = DrawingDocument(
        schema=SCHEMA_VERSION,
        doc_id=doc_id,
        sha256=sha256,
        ingested_at=ingested_at,
        source_filename=pdf_path.name,
        logical_plan_candidate=logical_plan,
        open_cde=open_cde_slot,
        observed_metadata=observed,
        quality_audit=quality,
        chronological_comparison=ChronologicalComparison(history_enabled=False),
        pages=pages,
        producer={
            "tool": "haparchida-vectorpdf-json",
            "version": __version__,
            "schema": SCHEMA_VERSION,
            "generated_at": ingested_at,
        },
        source={
            "doc_id": doc_id,
            "sha256": sha256,
            "filename": pdf_path.name,
            "size_bytes": size_bytes,
        },
    )

    if history_dir is not None:
        doc.chronological_comparison = compare_and_record_history(doc, Path(history_dir))

    if llm_assist_config:
        try:
            doc.llm_review = request_llm_summary(
                doc,
                base_url=str(llm_assist_config.get("base_url", "http://127.0.0.1:1234/v1")),
                model=str(llm_assist_config.get("model", "local-model")),
                api_key_env=llm_assist_config.get("api_key_env"),
            )
        except Exception as exc:
            doc.quality_audit.warnings.append(f"llm_assist_skipped: {exc}")

    context_info: dict[str, Any] = {}
    if context_path is not None:
        context_info = apply_registry_context(doc.to_dict(), context_path)
        doc.context_fills = context_info.get("context_fills") or []
        doc.cross_checks = context_info.get("cross_checks") or []
        doc.quality_audit.warnings.extend(context_info.get("warnings") or [])

    schema_errors = validate_drawing_dict(doc.to_dict())
    if schema_errors:
        doc.quality_audit.warnings.extend(f"schema_validation: {e}" for e in schema_errors)

    written: dict[str, Path] = {}
    if out_dir is not None:
        slug = _free_slug(Path(out_dir), pdf_path.name)
        written = write_outputs(doc, Path(out_dir), slug)
        card_path = write_vectorpdf_card(
            doc.to_dict(),
            Path(out_dir),
            slug,
            json_filename=written["json"].name,
            version=__version__,
            size_bytes=size_bytes,
            generated_at=ingested_at,
            context_meta=context_info.get("context_meta"),
            context_claims_by_ref=context_info.get("context_claims_by_ref"),
        )
        written["card"] = card_path

    return doc, written


def diff_pdfs(
    pdf_a: Path,
    pdf_b: Path,
    *,
    backend: str = "auto",
) -> dict[str, Any]:
    """Compare two architectural vector PDF revisions directly without mutating history."""
    doc_a, _ = convert_pdf(pdf_a, out_dir=None, backend=backend, history_dir=None)
    doc_b, _ = convert_pdf(pdf_b, out_dir=None, backend=backend, history_dir=None)
    snap_a = build_semantic_snapshot(doc_a)
    snap_b = build_semantic_snapshot(doc_b)
    comp = compute_snapshot_diff(snap_a, snap_b, prior_snapshot_count=1, history_enabled=True)
    from dataclasses import asdict

    return {
        "from_file": doc_a.source_filename,
        "to_file": doc_b.source_filename,
        "from_doc_id": doc_a.doc_id,
        "to_doc_id": doc_b.doc_id,
        "diff": asdict(comp),
    }
