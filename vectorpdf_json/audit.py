# SPDX-License-Identifier: Apache-2.0
"""Phase 3 deterministic quality & confidence auditor.

Computes transparent, non-overestimating confidence scores and `audit_status`
so downstream AI agents know which fields are deterministically verified and
which require LLM-assisted or human review.
"""

from __future__ import annotations

from .models import ObservedMetadata, PageRecord, QualityAudit


def compute_quality_audit(
    pages: list[PageRecord],
    observed: ObservedMetadata,
    quality: QualityAudit,
) -> QualityAudit:
    """Populate `audit_status` and `confidence_scores` on `quality` in place."""
    if not pages:
        quality.audit_status = "empty_document"
        quality.confidence_scores = {"overall_readability": 0.0}
        return quality

    any_vector = any(p.geometry.is_vector_drawing for p in pages)
    tb_detected = any(p.plankopf.get("zone_detected") for p in pages)
    has_trace_cov = quality.text_coverage_ratio is not None
    cov = quality.text_coverage_ratio if has_trace_cov else 0.85

    vector_fidelity = 1.0 if any_vector else 0.0
    title_block_conf = 0.85 if tb_detected else (0.5 if any(p.plankopf.get("fields") for p in pages) else 0.2)
    if observed.discrepancies:
        title_block_conf = round(max(0.25, title_block_conf - 0.25), 2)

    overall = round(0.4 * vector_fidelity + 0.35 * min(1.0, cov) + 0.25 * title_block_conf, 3)

    if not any_vector:
        status = "non_vector_handoff"
    elif quality.outlined_text_suspected or observed.discrepancies or (has_trace_cov and cov < 0.80):
        status = "needs_llm_review"
    elif quality.warnings:
        status = "verified_with_warnings"
    else:
        status = "verified"

    quality.audit_status = status
    quality.confidence_scores = {
        "overall_readability": overall,
        "vector_fidelity": round(vector_fidelity, 2),
        "text_coverage": round(cov, 3),
        "title_block_confidence": round(title_block_conf, 2),
    }
    return quality
