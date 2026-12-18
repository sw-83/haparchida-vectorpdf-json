# SPDX-License-Identifier: Apache-2.0
"""Non-overestimating metadata observer & semantic hint analyzer.

Core epistemic rule (User Decision #10):
Filenames and title-block (`Plankopf`) text frequently contain human mistakes.
This module NEVER silently trusts one source over another or invents certainty.
Instead it records all raw observations with their source, compares them for
conflicts, and emits structured `llm_assistance_hints` for complex/ambiguous zones.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .backends.dual import DualExtractionResult
from .entities import extract_drawing_entities
from .legende import parse_legende
from .models import ObservedMetadata, PageRecord, QualityAudit
from .plankopf import is_plan_id, is_revision, parse_plankopf
from .revisions import parse_revisions
from .zoning import segment_sheet_zones


# ISO 19650 / studio plan identifier pattern (e.g. PRJ01-ARC-B1-01-GR-0101), delimited cleanly around underscores
_PLAN_ID_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z0-9]{2,8}(?:-[A-Z0-9]{1,6}){3,6})(?![A-Za-z0-9-])")
# Revision tokens (Rev A, Rev. C, Revision: B, Index B, P02.01, C01) — require explicit separator
_REV_EXPLICIT_RE = re.compile(
    r"\b(?:revision|rev\.?|änderungsindex|index|ind\.?)(?:\s*[:#\-_]\s*|\s+)([A-Z0-9]{1,6}(?:\.[0-9]{1,2})?)\b",
    re.I,
)
_REV_STOPWORDS = {"HISTORY", "CLOUD", "TABLE", "DATE", "STATUS", "INDEX", "AENDERUNGSINDEX", "LIST"}
_REV_FILENAME_RE = re.compile(r"(?:^|[_\-\s])(rev|index|ind)[_\-\s]?([A-Z0-9]{1,5})(?![A-Za-z0-9])", re.I)
_SCALE_RE = re.compile(
    r"\b(1\s*:\s*(?:1|2|5|10|20|25|50|75|100|125|200|250|500|1000|2000|5000)|\d+/\d+\"\s*=\s*\d+'-\d+\")\b"
)
_DATE_RE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4}|\d{2}/\d{2}/\d{4})\b")
_STANDARD_RE = re.compile(r"\b(?:DIN(?:\s+EN)?(?:\s+ISO)?|ISO|EN|VDI|ASR|GEG|HOAI)\s*[0-9]{2,5}(?:-[0-9]{1,3})?\b", re.I)
_STATUS_RE = re.compile(
    r"\b(WIP|Shared|Published|Archived|S[0-7]|A[1-5]|Vorabzug|Freigegeben|Ausführung|Entwurf|Genehmigung|For\s+Construction|Preliminary)\b",
    re.I,
)

_SECTION_ANCHORS: list[tuple[str, re.Pattern[str]]] = [
    ("title_block_plankopf", re.compile(r"\b(plankopf|schriftfeld|title\s*block|plan[\s-]?nr|drawing\s*no|maßstab|scale)\b", re.I)),
    ("legend_legende", re.compile(r"\b(legende|zeichenerklärung|abkürzungen|legend|symbol\s*key|key\s*notes)\b", re.I)),
    ("revision_history", re.compile(r"\b(änderungsindex|revisionsindex|änderung|revision\s*history|revisions|index\s*table)\b", re.I)),
    ("general_notes", re.compile(r"\b(hinweise|allgemeine\s+angaben|vorbemerkungen|general\s+notes|notes)\b", re.I)),
    ("room_stamps", re.compile(r"\b(raum|room|nrf|bgf|m²|m2|okff|ukrd)\b", re.I)),
]


def _dedup_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        norm = item.strip()
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def parse_filename_candidates(filename: str) -> dict[str, Any]:
    """Observe candidate tokens from filename WITHOUT treating them as ground truth."""
    stem = Path(filename).stem
    plan_ids = _dedup_keep_order(_PLAN_ID_RE.findall(stem))
    revs = _dedup_keep_order([m.group(2).upper() for m in _REV_FILENAME_RE.finditer(stem)])
    dates = _dedup_keep_order(_DATE_RE.findall(stem))
    return {
        "stem": stem,
        "plan_id_candidates": plan_ids,
        "revision_candidates": revs,
        "date_candidates": dates,
    }


def derive_logical_plan_candidate(observed: ObservedMetadata, title_block_id: str | None = None) -> str:
    """Derive a best-effort logical plan grouping key (strip revision suffix).

    Never overrides raw observations; used only to cluster historical snapshots. The ID in the title block comes
    first: other IDs on the sheet are often references to other drawings or numbers of standards.
    """
    if title_block_id:
        return title_block_id
    sheet_ids = [i for i in observed.sheet_text_candidates.get("plan_id_candidates", []) if is_plan_id(i)]
    file_ids = observed.filename_candidates.get("plan_id_candidates", [])
    if sheet_ids:
        return sheet_ids[0]
    if file_ids:
        return file_ids[0]
    # Fallback: filename stem with trailing rev/index/date stripped
    stem = observed.filename_candidates.get("stem", observed.filename_raw)
    cleaned = re.sub(r"[_\-\s]+(?:rev|index|ind)(?:[_\-\s][A-Z0-9]{1,5}|[A-Z]|\d{1,3})$", "", stem, flags=re.I)
    cleaned = re.sub(r"^\d{4}-\d{2}-\d{2}[_\-\s]*", "", cleaned)
    return cleaned or stem


def analyze_document(
    pdf_path: Path,
    dual_result: DualExtractionResult,
) -> tuple[list[PageRecord], ObservedMetadata, QualityAudit, str]:
    """Build PageRecords, ObservedMetadata, QualityAudit, and logical_plan_candidate."""
    fused = dual_result.fused
    filename_raw = pdf_path.name
    fn_candidates = parse_filename_candidates(filename_raw)

    pages: list[PageRecord] = []
    all_visible_lines: list[str] = []
    total_visible_spans = 0
    total_hidden_spans = 0
    total_visible_ocgs = 0
    total_hidden_ocgs = 0
    coverage_ratios: list[float] = []
    outlined_any = False
    warnings: list[str] = list(fused.warnings)

    for bp in fused.pages:
        visible_spans = [s for s in bp.text_spans if s.hidden_reason is None]
        hidden_spans = [s for s in bp.text_spans if s.hidden_reason is not None]
        vis_lines = _dedup_keep_order([s.text for s in visible_spans])
        all_visible_lines.extend(vis_lines)

        hidden_entries: list[dict[str, Any]] = []
        for s in hidden_spans:
            hidden_entries.append(
                {
                    "text": s.text,
                    "reason": s.hidden_reason,
                    "ocg_layer": s.ocg_layer,
                    "bbox_norm": s.bbox_norm,
                }
            )
        for layer in bp.ocg_layers:
            if not layer.visible:
                hidden_entries.append(
                    {
                        "ocg_layer": layer.name,
                        "reason": "ocg_layer_switched_off",
                        "primitive_count": layer.primitive_count,
                        "text_count": layer.text_count,
                    }
                )

        total_visible_spans += len(visible_spans)
        total_hidden_spans += len(hidden_spans)
        total_visible_ocgs += sum(1 for l in bp.ocg_layers if l.visible)
        total_hidden_ocgs += sum(1 for l in bp.ocg_layers if not l.visible)

        if bp.text_coverage_ratio is not None:
            coverage_ratios.append(bp.text_coverage_ratio)
        if bp.outlined_text_suspected:
            outlined_any = True
        warnings.extend(bp.warnings)

        # Sheet-Region Segmentation & Semantic Analyzers
        sheet_zones = segment_sheet_zones(visible_spans)
        plankopf_data = parse_plankopf(sheet_zones.spans_by_zone["title_block"], visible_spans)
        legende_data = parse_legende(
            sheet_zones.spans_by_zone["legend"],
            sheet_zones.spans_by_zone["drawing_body"],
            bp.vector_summary,
            page_number=bp.geometry.page_number,
        )
        rev_rows, rev_clouds = parse_revisions(
            sheet_zones.spans_by_zone["revision_table"],
            visible_spans,
            bp.ocg_layers,
            page_number=bp.geometry.page_number,
        )
        entities_data = extract_drawing_entities(
            sheet_zones.spans_by_zone["drawing_body"],
            sheet_zones.spans_by_zone["general_notes"],
            bp.ocg_layers,
        )

        pages.append(
            PageRecord(
                geometry=bp.geometry,
                ocg_layers=bp.ocg_layers,
                vector_summary=bp.vector_summary,
                zones=sheet_zones.zone_bboxes,
                plankopf=plankopf_data,
                legende=legende_data,
                revision_history=rev_rows,
                revision_clouds=rev_clouds,
                entities=entities_data,
                visible_text_sample=visible_spans[:60],
                all_visible_text_lines=vis_lines,
                hidden_content=hidden_entries,
                crop_assets=bp.crop_assets,
            )
        )

    joined_visible = "\n".join(all_visible_lines)

    sheet_text_candidates: dict[str, list[str]] = {
        "plan_id_candidates": _dedup_keep_order(_PLAN_ID_RE.findall(joined_visible)),
        "revision_candidates": _dedup_keep_order(
            [
                m.group(1).upper()
                for m in _REV_EXPLICIT_RE.finditer(joined_visible)
                if is_revision(m.group(1)) and m.group(1).upper() not in _REV_STOPWORDS
            ]
        ),
        "scale_candidates": _dedup_keep_order(
            [re.sub(r"\s+", "", s) for s in _SCALE_RE.findall(joined_visible)]
        ),
        "date_candidates": _dedup_keep_order(_DATE_RE.findall(joined_visible)),
        "status_candidates": _dedup_keep_order(_STATUS_RE.findall(joined_visible)),
    }

    detected_sections = [
        sec_name for sec_name, pat in _SECTION_ANCHORS if pat.search(joined_visible)
    ]
    standards_ref = _dedup_keep_order(_STANDARD_RE.findall(joined_visible))

    discrepancies: list[dict[str, Any]] = []
    uncertainty_notes: list[str] = [
        "All filename, PDF /Info, and on-sheet text values are recorded as-is; none are assumed error-free without cross-checking.",
    ]

    # Compare filename vs. on-sheet revision candidates (never silently overwrite!)
    fn_revs = set(fn_candidates.get("revision_candidates", []))
    sh_revs = set(sheet_text_candidates.get("revision_candidates", []))
    if fn_revs and sh_revs and not (fn_revs & sh_revs):
        discrepancies.append(
            {
                "field": "revision",
                "severity": "warning",
                "filename_observed": sorted(fn_revs),
                "sheet_text_observed": sorted(sh_revs),
                "note": "Filename revision token does not match any explicit revision label found on the drawing sheet (possible human naming or title-block error).",
            }
        )

    # Compare filename vs. on-sheet plan ID candidates
    fn_ids = set(fn_candidates.get("plan_id_candidates", []))
    sh_ids = set(sheet_text_candidates.get("plan_id_candidates", []))
    if fn_ids and sh_ids and not (fn_ids & sh_ids):
        discrepancies.append(
            {
                "field": "plan_id",
                "severity": "warning",
                "filename_observed": sorted(fn_ids),
                "sheet_text_observed": sorted(sh_ids),
                "note": "Filename plan identifier does not match on-sheet plan identifier candidates.",
            }
        )

    if len(sheet_text_candidates["scale_candidates"]) > 1:
        uncertainty_notes.append(
            f"Multiple scales observed on sheet ({', '.join(sheet_text_candidates['scale_candidates'])}); the sheet may hold several viewports; check which scale applies to which view."
        )

    if not detected_sections:
        uncertainty_notes.append(
            "No standard title-block or legend headings detected deterministically; LLM-assisted visual/text review is recommended."
        )

    observed = ObservedMetadata(
        filename_raw=filename_raw,
        filename_candidates=fn_candidates,
        pdf_info_raw=fused.pdf_info_raw,
        sheet_text_candidates=sheet_text_candidates,
        detected_sheet_sections=detected_sections,
        standards_referenced=standards_ref,
        discrepancies=discrepancies,
        uncertainty_notes=uncertainty_notes,
    )

    # Build LLM-readability assistance hints
    llm_hints: list[dict[str, Any]] = []
    if discrepancies:
        llm_hints.append(
            {
                "topic": "metadata_discrepancy_resolution",
                "reason": "Observed conflict between filename and on-sheet text.",
                "recommended_action": "Ask local/cloud LLM to inspect the Plankopf/Title Block text and historical revisions before trusting either revision label.",
            }
        )
    if outlined_any:
        llm_hints.append(
            {
                "topic": "outlined_vector_text",
                "reason": "High vector primitive density with sparse PDF text spans.",
                "recommended_action": "Provide cropped PNG regions to a VLM or OCR pass to recover vector-stroked CAD labels.",
            }
        )
    if "legend_legende" in detected_sections:
        llm_hints.append(
            {
                "topic": "legend_semantic_mapping",
                "reason": "Legend section anchor detected; graphic swatches/hatches need a visual check or an LLM-assisted review.",
                "recommended_action": "Pair legend labels with vector colors/hatches so downstream AI interprets drawing symbols accurately.",
            }
        )
    if total_hidden_ocgs > 0:
        llm_hints.append(
            {
                "topic": "hidden_ocg_layers_quarantined",
                "reason": f"{total_hidden_ocgs} CAD OCG layer(s) are switched off in the PDF.",
                "recommended_action": "Keep hidden layers excluded from primary answers unless auditing internal drafting notes.",
            }
        )

    avg_cov = round(sum(coverage_ratios) / len(coverage_ratios), 4) if coverage_ratios else None
    quality = QualityAudit(
        backends_used=dual_result.backends_used,
        backend_agreement=dual_result.backend_agreement,
        visible_text_spans=total_visible_spans,
        hidden_text_spans=total_hidden_spans,
        visible_ocg_layers=total_visible_ocgs,
        hidden_ocg_layers=total_hidden_ocgs,
        text_coverage_ratio=avg_cov,
        outlined_text_suspected=outlined_any,
        warnings=_dedup_keep_order(warnings),
        llm_assistance_hints=llm_hints,
    )

    title_block_id = next(
        (p.plankopf["fields"]["plan_id"] for p in pages if p.plankopf.get("provenance", {}).get("plan_id") == "title_block_zone"), None
    )
    logical_plan_candidate = derive_logical_plan_candidate(observed, title_block_id)
    return pages, observed, quality, logical_plan_candidate
