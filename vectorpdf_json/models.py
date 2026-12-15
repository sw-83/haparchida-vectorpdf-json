# SPDX-License-Identifier: Apache-2.0
"""Core data models for haparchida-vectorpdf-json.

Design principle: never blindly trust filenames or title-block text. Always record
all observed raw values with explicit source attribution, flag discrepancies,
and emit uncertainty-aware semantic summaries plus LLM-assistance hints.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


SCHEMA_VERSION = "vectorpdf.drawing/1"


@dataclass
class SheetGeometry:
    page_number: int
    width_pt: float
    height_pt: float
    width_mm: float
    height_mm: float
    rotation_deg: int
    orientation: str  # "landscape" | "portrait" | "square"
    detected_format: str  # e.g. "DIN A1", "DIN A3", "Arch D", "Custom"
    is_vector_drawing: bool
    drawing_classification_reason: str


@dataclass
class OCGLayer:
    name: str
    visible: bool
    primitive_count: int = 0
    text_count: int = 0
    primitive_class: str = "unclassified"
    functional_group: str = "unclassified"
    operational_domain: str = "general"
    source_backend: str = "pypdf"


@dataclass
class VectorStyleSummary:
    total_primitives: int = 0
    lines: int = 0
    curves: int = 0
    rectangles: int = 0
    stroked_paths: int = 0
    filled_paths: int = 0
    dash_pattern_paths: int = 0
    top_stroke_widths_pt: list[dict[str, Any]] = field(default_factory=list)
    top_colors_hex: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TextSpan:
    text: str
    bbox_norm: list[float]  # [x0, y0, x1, y1] normalized 0..1 (top-left origin)
    bbox_pt: list[float]
    font: str = ""
    size_pt: float = 0.0
    rotation_deg: float = 0.0
    ocg_layer: str | None = None
    hidden_reason: str | None = None
    source_backend: str = "pypdf"


@dataclass
class ObservedMetadata:
    """Raw observations preserved as-is; never silently overwritten."""

    filename_raw: str
    filename_candidates: dict[str, Any] = field(default_factory=dict)
    pdf_info_raw: dict[str, str] = field(default_factory=dict)
    sheet_text_candidates: dict[str, list[str]] = field(default_factory=dict)
    detected_sheet_sections: list[str] = field(default_factory=list)
    standards_referenced: list[str] = field(default_factory=list)
    discrepancies: list[dict[str, Any]] = field(default_factory=list)
    uncertainty_notes: list[str] = field(default_factory=list)


@dataclass
class QualityAudit:
    backends_used: list[str] = field(default_factory=list)
    backend_agreement: dict[str, Any] = field(default_factory=dict)
    audit_status: str = "unverified"
    confidence_scores: dict[str, float] = field(default_factory=dict)
    visible_text_spans: int = 0
    hidden_text_spans: int = 0
    visible_ocg_layers: int = 0
    hidden_ocg_layers: int = 0
    text_coverage_ratio: float | None = None
    outlined_text_suspected: bool = False
    warnings: list[str] = field(default_factory=list)
    llm_assistance_hints: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ChronologicalComparison:
    history_enabled: bool = False
    prior_snapshot_count: int = 0
    previous_doc_id: str | None = None
    previous_ingested_at: str | None = None
    previous_filename: str | None = None
    added_text_lines: list[str] = field(default_factory=list)
    removed_text_lines: list[str] = field(default_factory=list)
    ocg_layers_added: list[str] = field(default_factory=list)
    ocg_layers_removed: list[str] = field(default_factory=list)
    metadata_drift: list[dict[str, Any]] = field(default_factory=list)
    legend_changes: list[dict[str, Any]] = field(default_factory=list)
    room_changes: list[dict[str, Any]] = field(default_factory=list)
    dimension_changes: list[dict[str, Any]] = field(default_factory=list)
    undocumented_changes: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class PageRecord:
    geometry: SheetGeometry
    ocg_layers: list[OCGLayer] = field(default_factory=list)
    vector_summary: VectorStyleSummary = field(default_factory=VectorStyleSummary)
    zones: dict[str, list[float]] = field(default_factory=dict)
    plankopf: dict[str, Any] = field(default_factory=dict)
    legende: list[dict[str, Any]] = field(default_factory=list)
    revision_history: list[dict[str, Any]] = field(default_factory=list)
    revision_clouds: list[dict[str, Any]] = field(default_factory=list)
    entities: dict[str, Any] = field(default_factory=dict)
    visible_text_sample: list[TextSpan] = field(default_factory=list)
    all_visible_text_lines: list[str] = field(default_factory=list)
    hidden_content: list[dict[str, Any]] = field(default_factory=list)
    crop_assets: list[str] = field(default_factory=list)


@dataclass
class DrawingDocument:
    schema: str
    doc_id: str
    sha256: str
    ingested_at: str
    source_filename: str
    logical_plan_candidate: str
    open_cde: dict[str, Any]
    observed_metadata: ObservedMetadata
    quality_audit: QualityAudit
    chronological_comparison: ChronologicalComparison
    pages: list[PageRecord] = field(default_factory=list)
    llm_review: dict[str, Any] | None = None
    producer: dict[str, Any] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)
    context_fills: list[dict[str, Any]] = field(default_factory=list)
    cross_checks: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for page in data.get("pages") or []:
            if isinstance(page, dict):
                page["title_block"] = page.get("plankopf", {})
                page["legend"] = page.get("legende", [])
        if not data.get("context_fills"):
            data.pop("context_fills", None)
        if not data.get("cross_checks"):
            data.pop("cross_checks", None)
        return data
