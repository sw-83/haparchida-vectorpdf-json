# SPDX-License-Identifier: Apache-2.0
"""Revision History (`Änderungsindex`) & Revision Cloud (`Revisionswolken`) analyzer."""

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
_CELL_DATE_RE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4}|\d{2}/\d{2}/\d{4})$")
_CELL_INDEX_RE = re.compile(r"^(?:(?:rev\.?|ind\.?)\s*)?([A-Z]\d{0,2}|[PC]\d{2}(?:\.\d{1,2})?|\d{1,2})$", re.I)
_HEADER_WORDS_RE = re.compile(r"\b(index|rev(?:ision)?|date|datum|author|ersteller|bearbeiter|description|beschreibung|änderungsindex)\b", re.I)


def _group_spans_into_rows(spans: list[TextSpan], y_tol: float = 0.012) -> list[list[TextSpan]]:
    """Cluster separate CAD table-cell spans on the same horizontal row by Y-center."""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: ((s.bbox_norm[1] + s.bbox_norm[3]) * 0.5, s.bbox_norm[0]))
    clusters: list[list[TextSpan]] = []
    cluster_ys: list[float] = []
    for sp in ordered:
        yc = (sp.bbox_norm[1] + sp.bbox_norm[3]) * 0.5
        if clusters and abs(yc - cluster_ys[-1]) <= y_tol:
            clusters[-1].append(sp)
            cluster_ys[-1] = sum((x.bbox_norm[1] + x.bbox_norm[3]) * 0.5 for x in clusters[-1]) / len(clusters[-1])
        else:
            clusters.append([sp])
            cluster_ys.append(yc)
    return [sorted(row, key=lambda s: s.bbox_norm[0]) for row in clusters]


def parse_revisions(
    revision_table_spans: list[TextSpan],
    all_visible_spans: list[TextSpan],
    ocg_layers: list[OCGLayer],
    *,
    page_number: int = 1,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (revision_history_rows, revision_clouds)."""
    rows: list[dict[str, Any]] = []
    seen_raw: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()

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
            idx_val = m_pipe.group(1).upper()
            date_val = m_pipe.group(2).strip()
            seen_pairs.add((idx_val, date_val))
            rows.append(
                {
                    "index": idx_val,
                    "date": date_val,
                    "author": m_pipe.group(3).strip(),
                    "description": m_pipe.group(4).strip(),
                    "raw_line": line,
                }
            )
            continue
        m_in = _REV_ROW_INLINE_RE.match(line)
        if m_in:
            seen_raw.add(line)
            idx_val = m_in.group(1).upper()
            date_val = m_in.group(2).strip()
            seen_pairs.add((idx_val, date_val))
            rows.append(
                {
                    "index": idx_val,
                    "date": date_val,
                    "author": "",
                    "description": m_in.group(3).strip(),
                    "raw_line": line,
                }
            )

    # Columnar / multi-span revision tables (separate CAD text spans aligned on one Y row)
    for row_spans in _group_spans_into_rows(revision_table_spans):
        if len(row_spans) < 2:
            continue
        cells = [sp.text.strip() for sp in row_spans if sp.text.strip()]
        if len(cells) < 2:
            continue
        # Skip table header rows
        if sum(1 for c in cells if _HEADER_WORDS_RE.search(c)) >= 2 and not any(_CELL_DATE_RE.match(c) for c in cells):
            continue
        date_idx = next((i for i, c in enumerate(cells) if _CELL_DATE_RE.match(c)), None)
        if date_idx is None:
            continue
        rev_idx = None
        rev_val = ""
        for i, c in enumerate(cells):
            if i == date_idx:
                continue
            m_idx = _CELL_INDEX_RE.match(c)
            if m_idx:
                rev_idx = i
                rev_val = m_idx.group(1).upper()
                break
        if rev_idx is None:
            continue
        date_val = cells[date_idx]
        if (rev_val, date_val) in seen_pairs:
            continue
        rest = [c for i, c in enumerate(cells) if i not in (date_idx, rev_idx)]
        author = ""
        desc = ""
        if len(rest) >= 2:
            author = rest[0]
            desc = " ".join(rest[1:])
        elif len(rest) == 1:
            desc = rest[0]
        seen_pairs.add((rev_val, date_val))
        rows.append(
            {
                "index": rev_val,
                "date": date_val,
                "author": author,
                "description": desc,
                "raw_line": " | ".join(cells),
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
                    "id": f"p{page_number}-rc-{len(clouds) + 1}",
                    "label": span.text.strip(),
                    "ocg_layer": span.ocg_layer,
                    "bbox_norm": span.bbox_norm,
                    "source": "ocg_revision_layer" if is_rev_layer else "text_marker",
                }
            )

    return rows, clouds
