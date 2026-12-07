# SPDX-License-Identifier: Apache-2.0
"""Phase 2 Drawing Body Entity Analyzers (Rooms, Dimensions, Grid Axes, Notes, Cross-Refs)."""

from __future__ import annotations

import re
from typing import Any

from .models import OCGLayer, TextSpan


# Room stamps: German/EN structured stamp OR common architectural room names
_ROOM_STAMP_RE = re.compile(
    r"\b(?:room|raum)\s+([A-Z0-9.\-]{1,10})\s+([A-Za-zÄÖÜäöüß0-9 /_-]{2,40}?)(?=\s+(?:NRF|BGF|NGF|OKFF|UKRD|LH\b|\d+[.,]\d+\s*m[²2])|$)",
    re.I,
)
_AREA_RE = re.compile(r"\b(?:(?:NRF|BGF|NGF)\s*)?(\d+(?:[.,]\d+)?)\s*(?:m²|m2)\b", re.I)
_ROOM_LABEL_RE = re.compile(
    r"^(?:(?:MASTER\s+)?(?:BEDROOM|BDRM|BATHROOM|BATH)|KITCHEN|LIVING(?:\s+ROOM)?|DINING(?:\s+ROOM)?|BREAKFAST(?:\s+NOOK)?|PANTRY|ENTRY|PATIO|PORCH|DECK|LAUNDRY|UTILITY|MECHANICAL|STORAGE|GARAGE|OFFICE|CORRIDOR|HALLWAY|LOBBY|FOYER|CLOSET|WC|TOILET|STAIR|BALCONY|TERRACE|FLUR|BÜRO|KÜCHE|BAD|LAGER|TECHNIK|BESPRECHUNG)(?:\s+\d{1,3})?$",
    re.I,
)

# Dimensions: metric (7.40 m, 3.55 m, 300x600) and imperial (11'-8 3/4", 28'-0", 8", 12'6" x 14'0")
_IMPERIAL_DIM_RE = re.compile(r"^\d+'-\d+(?:\s+\d+/\d+)?\"$|^\d+(?:\s+\d+/\d+)?\"$")
_IMPERIAL_SUBSTR_RE = re.compile(r"\b\d+'\s*-?\s*\d+(?:\s+\d+/\d+)?\"|\b\d+'\s*[xX×]\s*\d+'")
_METRIC_DIM_RE = re.compile(r"^\d+(?:[.,]\d+)?\s*(?:m|cm|mm)$|^\d{3,5}$|^[A-Z]?\d+\s+\d{2,4}x\d{2,4}$", re.I)
_METRIC_SUBSTR_RE = re.compile(r"\b\d+[.,]\d+\s*[xX×]\s*\d+[.,]\d+\s*(?:m|cm|mm)?\b", re.I)
_ELEVATION_RE = re.compile(r"\b(?:OKFF|UKRD|OKRF|FFL|SSL|EL\.?)\s*[+-]?\d+[.,]\d+\b|[±+-]\d+[.,]\d+\s*(?:m|ü\.\s*NN)?", re.I)

# Grid axes: "Grid A", "Achse 1", or isolated single letters/digits on grid OCG layer
_GRID_EXPLICIT_RE = re.compile(r"^(?:grid|achse|axis)\s*([A-Z0-9]{1,3})$", re.I)
_GRID_BUBBLE_RE = re.compile(r"^[A-Z]$|^[1-9]\d?$")

# Cross-references to other plans/sections/details
_XREF_RE = re.compile(
    r"\b(?:schnitt|section|detail|ansicht|elevation|siehe\s+plan|see\s+sheet)\s+[A-Z0-9.\-]{1,12}\b|\b[ASEM]\d{3}\b",
    re.I,
)


def extract_drawing_entities(
    drawing_body_spans: list[TextSpan],
    general_notes_spans: list[TextSpan],
    ocg_layers: list[OCGLayer],
) -> dict[str, Any]:
    """Extract rooms, dimensions, elevations, grid axes, notes, and cross-references."""
    grid_layer_names = {l.name for l in ocg_layers if l.visible and l.functional_group == "grid_axes"}

    rooms: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    elevations: list[str] = []
    grid_axes: list[str] = []
    cross_refs: list[str] = []
    notes: list[str] = [s.text.strip() for s in general_notes_spans if s.text.strip()]

    for span in drawing_body_spans:
        txt = span.text.strip()
        if not txt:
            continue

        # 1. Room stamps / labels
        m_rm = _ROOM_STAMP_RE.search(txt)
        if m_rm:
            m_area = _AREA_RE.search(txt)
            rooms.append(
                {
                    "room_id": m_rm.group(1),
                    "name": m_rm.group(2).strip(),
                    "area_m2": m_area.group(1) if m_area else None,
                    "bbox_norm": span.bbox_norm,
                    "raw_line": txt,
                }
            )
        elif _ROOM_LABEL_RE.match(txt):
            rooms.append(
                {
                    "room_id": None,
                    "name": txt,
                    "area_m2": None,
                    "bbox_norm": span.bbox_norm,
                    "raw_line": txt,
                }
            )

        # 2. Elevations
        for ev in _ELEVATION_RE.findall(txt):
            ev_clean = ev.strip()
            if ev_clean and ev_clean not in elevations:
                elevations.append(ev_clean)

        # 3. Dimensions (exact span or compound substring dimensions e.g. 12'-6" x 14'-0")
        if _IMPERIAL_DIM_RE.match(txt):
            dimensions.append({"value": txt, "unit_system": "imperial", "bbox_norm": span.bbox_norm})
        elif _METRIC_DIM_RE.match(txt):
            dimensions.append({"value": txt, "unit_system": "metric", "bbox_norm": span.bbox_norm})
        else:
            imp_subs = _IMPERIAL_SUBSTR_RE.findall(txt)
            if imp_subs:
                for sub in imp_subs:
                    dimensions.append({"value": sub.strip(), "unit_system": "imperial", "bbox_norm": span.bbox_norm})
            else:
                for sub in _METRIC_SUBSTR_RE.findall(txt):
                    dimensions.append({"value": sub.strip(), "unit_system": "metric", "bbox_norm": span.bbox_norm})

        # 4. Grid axes
        m_grid = _GRID_EXPLICIT_RE.match(txt)
        if m_grid:
            g_id = m_grid.group(1).upper()
            if g_id not in grid_axes:
                grid_axes.append(g_id)
        elif span.ocg_layer in grid_layer_names and _GRID_BUBBLE_RE.match(txt):
            if txt not in grid_axes:
                grid_axes.append(txt)

        # 5. Cross-references
        for xr in _XREF_RE.findall(txt):
            xr_clean = xr.strip()
            if xr_clean and xr_clean not in cross_refs:
                cross_refs.append(xr_clean)

    return {
        "rooms": rooms,
        "dimensions_count": len(dimensions),
        "dimensions_sample": dimensions[:40],
        "elevations": elevations,
        "grid_axes": grid_axes,
        "general_notes": list(dict.fromkeys(notes)),
        "cross_references": cross_refs,
    }
