# SPDX-License-Identifier: Apache-2.0
"""Phase 2 Revision History (`Änderungsindex`) & Revision Cloud (`Revisionswolken`) analyzer."""

from __future__ import annotations

import re
from typing import Any

from .models import OCGLayer, TextSpan


_REV_ROW_PIPE_RE = re.compile(
    r"^\s*(?:rev(?:ision)?\.?|ind(?:ex)?\.?)?\s*([A-Z0-9]{1,5})\s*\|\s*([0-9.\-/]{6,12})\s*\|\s*([^|]{1,30})\s*\|\s*(.+)$",
    re.I,
)
_REV_ROW_INLINE_RE = re.compile(
    r"^\s*(?:rev(?:ision)?\.?|index)\s*[:#]?\s*([A-Z0-9]{1,5})\s+([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}\.[0-9]{2}\.[0-9]{4})\s+(.+)$",
    re.I,
)
_REV_CLOUD_TEXT_RE = re.compile(r"\b(rev(?:ision)?\.?\s*[A-Z0-9]{1,4}\s*cloud|revisionswolke|Δ[A-Z0-9]{1,3})\b", re.I)


def parse_revisions(
    revision_table_spans: list[TextSpan],
    all_visible_spans: list[TextSpan],
    ocg_layers: list[OCGLayer],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (revision_history_rows, revision_clouds)."""
    rows: list[dict[str, Any]] = []
    seen_raw: set[str] = set()

    # Check both dedicated revision_table zone and any pipe-formatted revision rows on the sheet
    candidates = list(revision_table_spans) + [
        s for s in all_visible_spans if "|" in s.text and re.search(r"\b(rev|index)\b", s.text, re.I)
    ]

    for span in candidates:
        line = span.text.strip()
        if not line or line in seen_raw:
            continue
        m_pipe = _REV_ROW_PIPE_RE.match(line)
        if m_pipe:
            seen_raw.add(line)
            rows.append(
                {
                    "index": m_pipe.group(1).upper(),
                    "date": m_pipe.group(2).strip(),
                    "author": m_pipe.group(3).strip(),
                    "description": m_pipe.group(4).strip(),
                    "raw_line": line,
                }
            )
            continue
        m_in = _REV_ROW_INLINE_RE.match(line)
        if m_in:
            seen_raw.add(line)
            rows.append(
                {
                    "index": m_in.group(1).upper(),
                    "date": m_in.group(2).strip(),
                    "author": "",
                    "description": m_in.group(3).strip(),
                    "raw_line": line,
                }
            )

    # Detect revision clouds from OCG revision layers or explicit cloud text markers
    clouds: list[dict[str, Any]] = []
    rev_layers = {l.name for l in ocg_layers if l.visible and l.functional_group == "revisions"}
    for span in all_visible_spans:
        is_rev_layer = span.ocg_layer in rev_layers
        is_cloud_label = bool(_REV_CLOUD_TEXT_RE.search(span.text))
        if is_rev_layer or is_cloud_label:
            clouds.append(
                {
                    "id": f"rc-{len(clouds) + 1}",
                    "label": span.text.strip(),
                    "ocg_layer": span.ocg_layer,
                    "bbox_norm": span.bbox_norm,
                    "source": "ocg_revision_layer" if is_rev_layer else "text_marker",
                }
            )

    return rows, clouds
