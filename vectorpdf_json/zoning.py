# SPDX-License-Identifier: Apache-2.0
"""Sheet-Region Segmentation Engine.

Segments each architectural drawing page into normalized functional zones:
  - title_block (`Plankopf`)
  - legend (`Legende`)
  - revision_table (`Änderungsindex`)
  - general_notes (`Hinweise`)
  - drawing_body (primary architectural viewport area)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import TextSpan


_TITLEBLOCK_RE = re.compile(
    r"\b(plankopf|schriftfeld|title\s*block|cartouche|stempel|cartiglio|cajetín|sheet\s+[a-z0-9]|plan[\s-]?nr|drawing\s*no)\b",
    re.I,
)
_XREF_CALLOUT_RE = re.compile(r"\b(?:see|siehe|vgl\.?|refer\s+to|voir)\s+(?:sheet|plan|drawing)\b", re.I)
_LEGEND_RE = re.compile(r"\b(legende|légende|legenda|leyenda|zeichenerklärung|abkürzungen|legend|renvooi|symbol\s*key)\b", re.I)
_REVTABLE_RE = re.compile(r"\b(änderungsindex|aenderungsindex|revisionsindex|revision\s*history|revisions|revisies|tableau\s+des\s+indices)\b", re.I)
_NOTES_RE = re.compile(r"\b(general\s+notes|hinweise|allgemeine\s+angaben|vorbemerkungen|remarques\s+générales|opmerkingen|all\s+dimensions\s+in)\b", re.I)


def _is_edge_titleblock_anchor(span: TextSpan) -> bool:
    """Title block text anchors must lie near sheet margins/frames, never mid-drawing callouts."""
    if _XREF_CALLOUT_RE.search(span.text):
        return False
    x0, y0, x1, _y1 = span.bbox_norm
    return x0 >= 0.55 or y0 >= 0.78 or x1 <= 0.25


@dataclass
class SheetZones:
    zone_bboxes: dict[str, list[float]] = field(default_factory=dict)
    spans_by_zone: dict[str, list[TextSpan]] = field(
        default_factory=lambda: {
            "title_block": [],
            "legend": [],
            "revision_table": [],
            "general_notes": [],
            "drawing_body": [],
        }
    )


def _union_bbox(spans: list[TextSpan]) -> list[float]:
    if not spans:
        return [0.0, 0.0, 0.0, 0.0]
    x0 = min(s.bbox_norm[0] for s in spans)
    y0 = min(s.bbox_norm[1] for s in spans)
    x1 = max(s.bbox_norm[2] for s in spans)
    y1 = max(s.bbox_norm[3] for s in spans)
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def segment_sheet_zones(visible_spans: list[TextSpan]) -> SheetZones:
    """Assign each visible text span to a semantic sheet zone."""
    zones = SheetZones()
    if not visible_spans:
        return zones

    # Locate anchor spans for legend, revision table, and title block.
    # Text anchors are constrained to sheet margins so interior callouts ("See Sheet A101")
    # cannot pull the title block boundary across the drawing body.
    tb_anchors = [
        s
        for s in visible_spans
        if (s.ocg_layer and re.search(r"(title|plankopf)", s.ocg_layer, re.I))
        or (_TITLEBLOCK_RE.search(s.text) and _is_edge_titleblock_anchor(s))
    ]
    leg_anchors = [s for s in visible_spans if _LEGEND_RE.search(s.text)]
    rev_anchors = [s for s in visible_spans if _REVTABLE_RE.search(s.text)]

    # Estimate right-strip or bottom-right title block boundary. Text anchors ("Title block", "Drawing No") place it;
    # a layer named like the title block may also carry the legend and revision table (one annotation layer), so
    # its spans set the boundary only when the sheet has no title block text.
    tb_text_anchors = [
        s for s in tb_anchors if _TITLEBLOCK_RE.search(s.text) and _is_edge_titleblock_anchor(s)
    ] or tb_anchors
    tb_x_min = min((s.bbox_norm[0] for s in tb_text_anchors), default=0.70)
    tb_y_min = min((s.bbox_norm[1] for s in tb_text_anchors), default=0.72)
    bottom_strip_tb = bool(tb_anchors and tb_y_min >= 0.84 and tb_x_min < 0.50)
    leg_y_min = min((s.bbox_norm[1] for s in leg_anchors), default=None)
    rev_y_min = min((s.bbox_norm[1] for s in rev_anchors), default=None)

    # The legend and the revision table are bands above the title block. On a rotated strip all headings start at the
    # same height, so a band can have no height; it must then claim nothing, or a room stamp on that line is lost.
    min_band = 0.01
    leg_y_max = rev_y_min if rev_y_min is not None else tb_y_min
    has_leg_band = leg_y_min is not None and leg_y_max - leg_y_min > min_band
    has_rev_band = rev_y_min is not None and tb_y_min - rev_y_min > min_band

    for s in visible_spans:
        x0, y0, x1, y1 = s.bbox_norm
        layer = s.ocg_layer or ""

        # 1. Explicit OCG layer hints for title block
        if re.search(r"(titleblock|title_block|plankopf)", layer, re.I) and not _LEGEND_RE.search(s.text):
            # Inside combined G-ANNO-PLANKOPF layers, still separate legend / revision table / body notes
            if leg_y_min is not None and x0 >= max(0.65, tb_x_min - 0.05) and leg_y_min - 0.02 <= y0 < (rev_y_min or tb_y_min) - 0.01:
                zones.spans_by_zone["legend"].append(s)
                continue
            if rev_y_min is not None and x0 >= max(0.65, tb_x_min - 0.05) and rev_y_min - 0.02 <= y0 < tb_y_min - 0.01:
                zones.spans_by_zone["revision_table"].append(s)
                continue
            if _NOTES_RE.search(s.text) and x0 < 0.65:
                zones.spans_by_zone["general_notes"].append(s)
                continue
            if x0 >= max(0.65, tb_x_min - 0.05) and y0 >= tb_y_min - 0.03:
                zones.spans_by_zone["title_block"].append(s)
                continue
            if re.fullmatch(r"titleblock", layer, re.I):
                zones.spans_by_zone["title_block"].append(s)
                continue

        # 2. Explicit anchor matches
        if _LEGEND_RE.search(s.text):
            zones.spans_by_zone["legend"].append(s)
        elif _REVTABLE_RE.search(s.text):
            zones.spans_by_zone["revision_table"].append(s)
        elif _NOTES_RE.search(s.text):
            zones.spans_by_zone["general_notes"].append(s)
        elif has_leg_band and x0 >= 0.65 and leg_y_min <= y0 <= leg_y_max:
            zones.spans_by_zone["legend"].append(s)
        elif has_rev_band and x0 >= 0.65 and rev_y_min <= y0 <= tb_y_min:
            zones.spans_by_zone["revision_table"].append(s)
        elif tb_anchors and x0 >= max(0.62, tb_x_min - 0.04) and y0 >= max(0.62, tb_y_min - 0.04):
            zones.spans_by_zone["title_block"].append(s)
        elif bottom_strip_tb and y0 >= max(0.84, tb_y_min - 0.02):
            zones.spans_by_zone["title_block"].append(s)
        else:
            zones.spans_by_zone["drawing_body"].append(s)

    for zname, spans in zones.spans_by_zone.items():
        if spans:
            zones.zone_bboxes[zname] = _union_bbox(spans)

    return zones
