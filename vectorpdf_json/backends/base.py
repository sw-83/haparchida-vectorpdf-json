# SPDX-License-Identifier: Apache-2.0
"""Abstract backend interface for dual-backend vector PDF ingestion."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..models import OCGLayer, SheetGeometry, TextSpan, VectorStyleSummary


PT_TO_MM = 25.4 / 72.0

# Standard architectural sheet formats (long_mm, short_mm, tolerance_mm)
_SHEET_FORMATS: list[tuple[str, float, float, float]] = [
    ("DIN A0", 1189.0, 841.0, 15.0),
    ("DIN A1", 841.0, 594.0, 12.0),
    ("DIN A2", 594.0, 420.0, 10.0),
    ("DIN A3", 420.0, 297.0, 8.0),
    ("DIN A4", 297.0, 210.0, 6.0),
    ("Arch E", 1219.2, 914.4, 15.0),
    ("Arch D", 914.4, 609.6, 12.0),
    ("Arch C", 609.6, 457.2, 10.0),
    ("Arch B", 457.2, 304.8, 8.0),
    ("Arch A", 304.8, 228.6, 6.0),
    ("ANSI D", 863.6, 558.8, 12.0),
    ("ANSI C", 558.8, 431.8, 10.0),
    ("US Letter", 279.4, 215.9, 6.0),
]


def detect_sheet_format(width_mm: float, height_mm: float) -> str:
    long_side = max(width_mm, height_mm)
    short_side = min(width_mm, height_mm)
    for label, target_long, target_short, tol in _SHEET_FORMATS:
        if abs(long_side - target_long) <= tol and abs(short_side - target_short) <= tol:
            return label
    return f"Custom ({width_mm:.0f}x{height_mm:.0f} mm)"


def classify_vector_drawing(
    width_mm: float,
    height_mm: float,
    total_primitives: int,
    visible_text_spans: int,
    ocg_count: int,
) -> tuple[bool, str]:
    """Heuristic check for whether a PDF page is a vector architectural drawing."""
    is_large_sheet = max(width_mm, height_mm) >= 400.0  # A3+ / Arch C+
    if ocg_count >= 2 and total_primitives >= 15:
        return True, f"CAD OCG layers ({ocg_count}) with {total_primitives} vector primitives"
    if is_large_sheet and total_primitives >= 20:
        return True, f"Large architectural sheet ({width_mm:.0f}x{height_mm:.0f} mm) with {total_primitives} vector primitives"
    if total_primitives >= 150:
        return True, f"High vector primitive count ({total_primitives}) relative to {visible_text_spans} text spans"
    if total_primitives >= 10 and visible_text_spans <= 250:
        return True, f"Vector drawing geometry detected ({total_primitives} primitives, {visible_text_spans} text spans)"
    return False, f"Low vector density ({total_primitives} primitives, {visible_text_spans} text spans); may be prose/scan"


class BackendUnavailableError(RuntimeError):
    """Raised when an optional PDF backend is not installed."""


@dataclass
class BackendPageExtraction:
    geometry: SheetGeometry
    ocg_layers: list[OCGLayer] = field(default_factory=list)
    vector_summary: VectorStyleSummary = field(default_factory=VectorStyleSummary)
    text_spans: list[TextSpan] = field(default_factory=list)
    text_coverage_ratio: float | None = None
    outlined_text_suspected: bool = False
    crop_assets: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class BackendDocumentExtraction:
    backend_name: str
    pdf_info_raw: dict[str, str] = field(default_factory=dict)
    pages: list[BackendPageExtraction] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)


class PDFBackend(ABC):
    name: str = "base"

    @abstractmethod
    def extract(
        self,
        pdf_path: Path,
        *,
        export_crops_dir: Path | None = None,
    ) -> BackendDocumentExtraction:
        """Extract geometry, OCG layers, vector summaries, and text spans."""
