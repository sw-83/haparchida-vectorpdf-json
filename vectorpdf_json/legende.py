# SPDX-License-Identifier: Apache-2.0
"""Legende / Legend & Symbol Dictionary extractor (DIN 1356 aware).

Extracts symbol, hatch, color, and abbreviation definitions from the legend zone
and cross-checks active usage counts in the drawing body.
"""

from __future__ import annotations

import re
from typing import Any

from .models import TextSpan, VectorStyleSummary


_KV_SEP_RE = re.compile(r"^\s*([A-Za-z0-9ÄÖÜäöüß./+\- ]{2,35}?)\s*(?:=|:|–|—|\s-\s)\s*(.{3,140})\s*$")
_HEADER_ONLY_RE = re.compile(r"^(legende|legend|zeichenerklärung|abkürzungen|symbol\s*key)(\s*/\s*\w+)?$", re.I)

_COLOR_HINTS: dict[str, tuple[int, int, int]] = {
    "red": (217, 38, 38),
    "rot": (217, 38, 38),
    "yellow": (242, 217, 26),
    "gelb": (242, 217, 26),
    "blue": (26, 64, 191),
    "blau": (26, 64, 191),
    "green": (34, 139, 34),
    "grün": (34, 139, 34),
}


def _match_vector_color(label: str, vector_summary: VectorStyleSummary) -> str | None:
    low = label.lower()
    target_rgb = None
    for kw, rgb in _COLOR_HINTS.items():
        if kw in low:
            target_rgb = rgb
            break
    if target_rgb is None:
        return None
    for item in vector_summary.top_colors_hex:
        hx = item.get("hex", "")
        if len(hx) == 7 and hx.startswith("#"):
            r, g, b = int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)
            if abs(r - target_rgb[0]) + abs(g - target_rgb[1]) + abs(b - target_rgb[2]) < 130:
                return hx
    return None


def parse_legende(
    legend_spans: list[TextSpan],
    drawing_body_spans: list[TextSpan],
    vector_summary: VectorStyleSummary,
    *,
    page_number: int = 1,
) -> list[dict[str, Any]]:
    """Build a structured sheet legend dictionary from observed legend spans."""
    body_text = "\n".join(s.text for s in drawing_body_spans)
    entries: list[dict[str, Any]] = []

    for idx, span in enumerate(legend_spans, start=1):
        line = span.text.strip()
        if not line or _HEADER_ONLY_RE.match(line):
            continue
        m = _KV_SEP_RE.match(line)
        if m:
            symbol_key = m.group(1).strip()
            meaning = m.group(2).strip()
        else:
            symbol_key = f"item_{idx}"
            meaning = line

        color_hex = _match_vector_color(f"{symbol_key} {meaning}", vector_summary)
        # Count occurrences of explicit short codes (e.g. T30-RS) in the drawing body
        active_count = 0
        if len(symbol_key) <= 12 and re.search(r"[A-Z0-9]", symbol_key) and not symbol_key.startswith("item_"):
            active_count = len(re.findall(re.escape(symbol_key), body_text))

        entries.append(
            {
                "id": f"p{page_number}-leg-{len(entries) + 1}",
                "symbol_key": symbol_key,
                "meaning": meaning,
                "matched_vector_color_hex": color_hex,
                "active_body_occurrences": active_count,
                "bbox_norm": span.bbox_norm,
                "raw_line": line,
            }
        )

    return entries
