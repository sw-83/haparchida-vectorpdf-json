# SPDX-License-Identifier: Apache-2.0
"""Drawing Body Entity Analyzers (Rooms, Dimensions, Grid Axes, Notes, Cross-Refs)."""

from __future__ import annotations

import re
from typing import Any

from .models import OCGLayer, TextSpan


# Room stamps: German/EN structured stamp OR common architectural room names
_ROOM_STAMP_RE = re.compile(
    r"\b(?:room|raum)\s+([A-Z0-9.\-]{1,10})\s+([A-Za-zÄÖÜäöüß0-9 /_-]{2,40}?)(?=\s+(?:NRF|BGF|NGF|OKFF|UKRD|LH\b|\d+[.,]\d+\s*m[²2])|$)",
    re.I,
)
# 24,50 / 1.234,50 / 1 234,50 / 1,234.50; a number is never cut out of a longer one
_AREA_NUMBER = r"(?<![\d.,])(\d{1,3}(?:[.,\u0020\u00a0\u2009\u202f'’]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
_AREA_RE = re.compile(
    r"\b(?:(?:NRF|BGF|NGF|NUF|GF|GIA|NIA|GEA|IPMS\s*[123]?[AB]?|BVO|GBO|VVO|HNF|NNF|SHON|SDP|SU)\s*[:=]?\s*)?" + _AREA_NUMBER + r"\s*(?:m²|m2)(?![A-Za-z0-9])",
    re.I,
)
_AREA_ONLY_RE = re.compile(
    r"^(?:(?:NRF|BGF|NGF|NUF|GF|GIA|NIA|GEA|IPMS\s*[123]?[AB]?|BVO|GBO|VVO|HNF|NNF|SHON|SDP|SU|A)\s*[:=]?\s*)?" + _AREA_NUMBER + r"\s*(?:m²|m2)$",
    re.I,
)
_STACKED_ROOM_ID_RE = re.compile(
    r"^(?:(?:raum|room|nr\.?)\s*)?((?=[A-Z0-9.\-]*\d)[A-Z]{0,4}\d{0,3}(?:[.\-][A-Z0-9]{1,4}){1,3}|[A-Z]{1,2}\d{2,4}[A-Za-z]?)$",
    re.I,
)
_ROOM_LABEL_RE = re.compile(
    r"^(?:(?:MASTER\s+)?(?:BEDROOM|BDRM|BATHROOM|BATH)|KITCHEN|LIVING(?:\s+ROOM)?|DINING(?:\s+ROOM)?|BREAKFAST(?:\s+NOOK)?|PANTRY|ENTRY|PATIO|PORCH|DECK|LAUNDRY|UTILITY|MECHANICAL|STORAGE|GARAGE|OFFICE|CORRIDOR|HALLWAY|LOBBY|FOYER|CLOSET|WC|TOILET|STAIR|BALCONY|TERRACE|FLUR|BÜRO|BUERO|KÜCHE|KUECHE|BAD|LAGER|TECHNIK|BESPRECHUNG|WOHNEN|SCHLAFEN|DIELE)(?:\s+\d{1,3})?$",
    re.I,
)

# Dimensions: metric (7.40 m, 3.55 m, 300x600) and imperial (11'-8 3/4", 28'-0", 8", 12'6" x 14'0")
_IMPERIAL_DIM_RE = re.compile(r"^\d+'-\d+(?:\s+\d+/\d+)?\"$|^\d+(?:\s+\d+/\d+)?\"$")
_IMPERIAL_SUBSTR_RE = re.compile(r"\b\d+'\s*-?\s*\d+(?:\s+\d+/\d+)?\"|\b\d+'\s*[xX×]\s*\d+'")
_METRIC_DIM_RE = re.compile(r"^\d+(?:[.,]\d+)?\s*(?:m|cm|mm)$|^\d{3,5}$|^[A-Z]?\d+\s+\d{2,4}x\d{2,4}$", re.I)
_METRIC_SUBSTR_RE = re.compile(r"\b\d+[.,]\d+\s*[xX×]\s*\d+[.,]\d+\s*(?:m|cm|mm)?\b", re.I)
_ISO_DIN_NUMBERS = {276, 277, 1992, 1993, 10025, 12006, 13567, 15978, 16739, 19650, 21597}
_ELEVATION_RE = re.compile(
    r"\b(?:OKFF|UKRD|OKRF|OKG|UKFD|FFL|SSL|EL\.?)\s*[±+-]?\s*\d+[.,]\d+(?:\s*m(?:\s*(?:ü\.\s*(?:NHN|NN|M\.?|A\.?)|NAP|NGF|IGN69|ODN))?)?(?![A-Za-z])"
    r"|[+-]\d+[.,]\d+\s*m(?:\s*(?:ü\.\s*(?:NHN|NN|M\.?|A\.?)|NAP|NGF|IGN69|ODN))?(?![A-Za-z])"
    r"|±\s*\d+[.,]\d+\s*m(?:\s*(?:ü\.\s*(?:NHN|NN|M\.?|A\.?)|NAP|NGF|IGN69|ODN))?(?![A-Za-z])",
    re.I,
)

# Grid axes: "Grid A", "Achse 1", or isolated single letters/digits on grid OCG layer
_GRID_EXPLICIT_RE = re.compile(r"^(?:grid|achse|axis)\s*([A-Z0-9]{1,3})$", re.I)
_GRID_BUBBLE_RE = re.compile(r"^[A-Z]$|^[1-9]\d?$")

# Cross-references to other plans/sections/details (excluding EN 10025 structural steel grades)
_XREF_RE = re.compile(
    r"\b(?:schnitt|section|detail|ansicht|elevation|siehe\s+plan|see\s+sheet)\s+[A-Z0-9.\-]{1,12}\b|\b[ASEM]\d{3}\b",
    re.I,
)
_STEEL_GRADE_RE = re.compile(r"^S(?:235|275|355|420|450|460|500|550|620|690|890|960)$", re.I)


# In front of an area: a label or a colon makes "1 234,50" one number; a plain word ("Area 1 234,50") leaves it open.
_AREA_LABEL_RE = re.compile(
    r"(?:[:=]|\b(?:NRF|BGF|NGF|NUF|GF|GIA|NIA|GEA|IPMS\s*[123]?[AB]?|BVO|GBO|VVO|HNF|NNF|SHON|SDP|SU|ca\.?))\s*$|^\s*A\s*$",
    re.I,
)
_AREA_WORD_RE = re.compile(r"(?:area|fläche|flaeche|oppervlakte|surface|superficie)\s*$", re.I)


def find_area(txt: str) -> str | None:
    """The area in a line of text. In "Raum 101 245,00 m²" the 101 is the room, so a plain space groups digits
    only at the start of the line or after a label. None when the text does not say which is meant."""
    m = _AREA_RE.search(txt)
    if not m:
        return None
    before, written = txt[:m.start(1)], m.group(1)
    if " " in written and before.strip() and not _AREA_LABEL_RE.search(before):
        if _AREA_WORD_RE.search(before):
            return None
        written = written.rsplit(" ", 1)[-1]
    return _area_value(written)


def _area_value(written: str) -> str | None:
    """The area as a plain decimal. None for `1.234`: one thousand or one and a bit, the drawing does not say."""
    groups = re.split(r"[.,\s'’]", written)
    marks = re.findall(r"[.,\s'’]", written)
    if not marks:
        return written
    if len(marks) == 1 and marks[0] in ".,":
        return None if len(groups[1]) == 3 and groups[0] != "0" else f"{groups[0]}.{groups[1]}"
    if marks[-1] in ".," and marks[-1] not in marks[:-1]:
        return "".join(groups[:-1]) + "." + groups[-1]
    return "".join(groups)


def _is_bare_year_or_standard_code(txt: str) -> bool:
    if not txt.isdigit():
        return False
    val = int(txt)
    if 1900 <= val <= 2099:
        return True
    return val in _ISO_DIN_NUMBERS


def _span_center(span: TextSpan) -> tuple[float, float]:
    x0, y0, x1, y1 = span.bbox_norm
    return ((x0 + x1) * 0.5, (y0 + y1) * 0.5)


def _looks_like_room_name(txt: str) -> bool:
    if len(txt) < 2 or len(txt) > 40:
        return False
    if _AREA_ONLY_RE.match(txt) or _ELEVATION_RE.search(txt) or _METRIC_DIM_RE.match(txt) or _IMPERIAL_DIM_RE.match(txt):
        return False
    if _GRID_EXPLICIT_RE.match(txt):
        return False
    return bool(re.search(r"[A-Za-zÄÖÜäöüß]{2,}", txt))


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
    consumed_room_indices: set[int] = set()

    for idx, span in enumerate(drawing_body_spans):
        txt = span.text.strip()
        if not txt:
            continue

        # 1. Single-line room stamps / labels
        m_rm = _ROOM_STAMP_RE.search(txt)
        if m_rm:
            rooms.append(
                {
                    "room_id": m_rm.group(1),
                    "name": m_rm.group(2).strip(),
                    "area_m2": find_area(txt),
                    "bbox_norm": span.bbox_norm,
                    "raw_line": txt,
                }
            )
            consumed_room_indices.add(idx)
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
            consumed_room_indices.add(idx)

        # 2. Elevations
        for ev in _ELEVATION_RE.findall(txt):
            ev_clean = ev.strip()
            if ev_clean and ev_clean not in elevations:
                elevations.append(ev_clean)

        # 3. Dimensions (exact span or compound substring dimensions e.g. 12'-6" x 14'-0")
        if _IMPERIAL_DIM_RE.match(txt):
            dimensions.append({"value": txt, "unit_system": "imperial", "bbox_norm": span.bbox_norm})
        elif _METRIC_DIM_RE.match(txt) and not _is_bare_year_or_standard_code(txt):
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

        # 5. Cross-references (filter out EN 10025 steel grades such as S235/S355)
        for xr in _XREF_RE.findall(txt):
            xr_clean = xr.strip()
            if xr_clean and not _STEEL_GRADE_RE.match(xr_clean) and xr_clean not in cross_refs:
                cross_refs.append(xr_clean)

    # 1b. Spatial clustering for stacked multi-line European room stamps (number + name + area m²)
    for area_idx, area_span in enumerate(drawing_body_spans):
        if area_idx in consumed_room_indices:
            continue
        area_txt = area_span.text.strip()
        m_area = _AREA_ONLY_RE.match(area_txt)
        if not m_area:
            continue
        ax, ay = _span_center(area_span)
        area_val = _area_value(m_area.group(1))

        # First check if a Pass-1 room label sits directly above this area span without an area yet
        attached_existing = False
        for rm in rooms:
            if rm["area_m2"] is not None:
                continue
            bx0, by0, bx1, by1 = rm["bbox_norm"]
            rx, ry = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5
            dy = ay - ry
            if 0.0 <= dy <= 0.045 and abs(ax - rx) <= 0.08:
                rm["area_m2"] = area_val
                if rm["room_id"] is None:
                    best_id: tuple[float, int, str, TextSpan] | None = None
                    for id_idx, id_sp in enumerate(drawing_body_spans):
                        if id_idx == area_idx or id_idx in consumed_room_indices:
                            continue
                        ix, iy = _span_center(id_sp)
                        idy = ry - iy
                        if 0.0 < idy <= 0.045 and abs(rx - ix) <= 0.08:
                            m_id = _STACKED_ROOM_ID_RE.match(id_sp.text.strip())
                            if m_id and (best_id is None or idy < best_id[0]):
                                best_id = (idy, id_idx, m_id.group(1), id_sp)
                    if best_id is not None:
                        rm["room_id"] = best_id[2]
                        consumed_room_indices.add(best_id[1])
                        rm["raw_line"] = f"{best_id[3].text.strip()} | {rm['raw_line']}"
                rm["raw_line"] = f"{rm['raw_line']} | {area_txt}"
                consumed_room_indices.add(area_idx)
                attached_existing = True
                break
        if attached_existing:
            continue

        # Otherwise gather 1..2 vertically stacked spans directly above the area span
        above: list[tuple[float, int, TextSpan]] = []
        for cand_idx, cand in enumerate(drawing_body_spans):
            if cand_idx == area_idx or cand_idx in consumed_room_indices:
                continue
            cx, cy = _span_center(cand)
            dy = ay - cy
            if 0.0 < dy <= 0.065 and abs(ax - cx) <= 0.09:
                above.append((cy, cand_idx, cand))
        if not above:
            continue
        above.sort(key=lambda item: item[0])  # top to bottom
        room_id: str | None = None
        room_name: str | None = None
        used_cands: list[tuple[int, TextSpan]] = []
        for _cy, c_idx, c_sp in above[-2:]:
            c_txt = c_sp.text.strip()
            m_id = _STACKED_ROOM_ID_RE.match(c_txt)
            if m_id and room_id is None:
                room_id = m_id.group(1)
                used_cands.append((c_idx, c_sp))
            elif _looks_like_room_name(c_txt) and room_name is None:
                room_name = c_txt
                used_cands.append((c_idx, c_sp))
        if room_id or room_name:
            cluster_spans = [sp for _i, sp in used_cands] + [area_span]
            bbox = [
                round(min(s.bbox_norm[0] for s in cluster_spans), 4),
                round(min(s.bbox_norm[1] for s in cluster_spans), 4),
                round(max(s.bbox_norm[2] for s in cluster_spans), 4),
                round(max(s.bbox_norm[3] for s in cluster_spans), 4),
            ]
            rooms.append(
                {
                    "room_id": room_id,
                    "name": room_name or room_id or "",
                    "area_m2": area_val,
                    "bbox_norm": bbox,
                    "raw_line": " | ".join(s.text.strip() for s in cluster_spans),
                }
            )
            consumed_room_indices.add(area_idx)
            for c_idx, _sp in used_cands:
                consumed_room_indices.add(c_idx)

    return {
        "rooms": rooms,
        "dimensions_count": len(dimensions),
        "dimensions_sample": dimensions[:40],
        "dimension_values": [d["value"] for d in dimensions],
        "elevations": elevations,
        "grid_axes": grid_axes,
        "general_notes": list(dict.fromkeys(notes)),
        "cross_references": cross_refs,
    }
