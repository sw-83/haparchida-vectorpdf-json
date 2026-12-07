# SPDX-License-Identifier: Apache-2.0
"""Phase 2 Plankopf / Title Block semantic parser (DIN EN ISO 7200 + ISO 19650).

Extracts structured key-value fields from the segmented title block zone (with
fallback inspection of full-page spans clearly tagged as fallback). Always retains
raw title-block lines so LLMs and humans can verify unusual studio templates.
"""

from __future__ import annotations

import re
from typing import Any

from .models import TextSpan


_PLAN_ID_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z0-9]{2,8}(?:-[A-Z0-9]{1,6}){3,6})(?![A-Za-z0-9-])")
_SHEET_NO_RE = re.compile(r"\b(?:sheet|plan[\s-]?nr\.?|drawing\s*no\.?)\s*[:#]?\s*([A-Z]{1,3}[\s-]?\d{1,4}(?:-[A-Z0-9]+)*)\b", re.I)
_REV_RE = re.compile(r"\b(?:revision|rev\.?|änderungsindex|index)(?:\s*[:#\-_]\s*|\s+)([A-Z0-9]{1,6}(?:\.[0-9]{1,2})?)\b", re.I)
_METRIC_SCALE_RE = re.compile(r"\b(1\s*:\s*(?:1|2|5|10|20|25|50|75|100|125|200|250|500|1000|2000|5000))\b")
_IMPERIAL_SCALE_RE = re.compile(r"\b(\d+/\d+\"\s*=\s*\d+'-\d+\"|\d+\"\s*=\s*\d+'-\d+\")\b")
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4}|\d{2}/\d{2}/\d{4})\b")
_STATUS_RE = re.compile(
    r"\b(WIP(?:\s+S\d)?|Shared(?:\s+S\d)?|Published(?:\s+A\d)?|Archived|Preliminary|For\s+Construction|Vorabzug|Freigegeben|Ausführung)\b",
    re.I,
)
_PLAN_TYPE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(grundriss|floor\s*plan|general\s+arrangement|ground\s+floor|\bGA\b)", re.I), "Floor Plan / General Arrangement"),
    (re.compile(r"\b(schnitt|section)\b", re.I), "Section"),
    (re.compile(r"\b(ansicht|elevation)\b", re.I), "Elevation"),
    (re.compile(r"\b(detail|window\s+sill|wall\s+section)\b", re.I), "Detail"),
    (re.compile(r"\b(lageplan|site\s*plan)\b", re.I), "Site Plan"),
    (re.compile(r"\b(brandschutz|fire\s*safety)\b", re.I), "Fire Safety Plan"),
    (re.compile(r"\b(rebar|bewehrung|structural|tragwerk)\b", re.I), "Structural / Reinforcement"),
]


def parse_plankopf(
    title_block_spans: list[TextSpan],
    all_visible_spans: list[TextSpan],
) -> dict[str, Any]:
    """Parse DIN EN ISO 7200 / ISO 19650 title block fields with explicit provenance."""
    raw_tb_lines = [s.text.strip() for s in title_block_spans if s.text.strip()]
    tb_text = "\n".join(raw_tb_lines)
    full_text = "\n".join(s.text.strip() for s in all_visible_spans if s.text.strip())

    fields: dict[str, Any] = {}
    provenance: dict[str, str] = {}

    def _search_field(key: str, pattern: re.Pattern[str], multi: bool = False) -> None:
        m_tb = pattern.findall(tb_text) if multi else pattern.search(tb_text)
        if m_tb:
            val = sorted(set(re.sub(r"\s+", " ", x).strip() for x in m_tb)) if multi else re.sub(r"\s+", " ", m_tb.group(1)).strip()
            fields[key] = val
            provenance[key] = "title_block_zone"
            return
        m_all = pattern.findall(full_text) if multi else pattern.search(full_text)
        if m_all:
            val = sorted(set(re.sub(r"\s+", " ", x).strip() for x in m_all)) if multi else re.sub(r"\s+", " ", m_all.group(1)).strip()
            fields[key] = val
            provenance[key] = "sheet_body_fallback"

    _search_field("plan_id", _PLAN_ID_RE)
    if "plan_id" not in fields:
        _search_field("sheet_number", _SHEET_NO_RE)
    _search_field("revision", _REV_RE)
    _search_field("issue_date", _DATE_RE)
    _search_field("status", _STATUS_RE)

    # Scales (metric + imperial)
    scales: list[str] = []
    scale_src = "title_block_zone"
    for pat in (_METRIC_SCALE_RE, _IMPERIAL_SCALE_RE):
        found = pat.findall(tb_text)
        if found:
            scales.extend(re.sub(r"\s+", " ", x).strip() for x in found)
    if not scales:
        scale_src = "sheet_body_fallback"
        for pat in (_METRIC_SCALE_RE, _IMPERIAL_SCALE_RE):
            found = pat.findall(full_text)
            if found:
                scales.extend(re.sub(r"\s+", " ", x).strip() for x in found)
    if scales:
        fields["scales"] = list(dict.fromkeys(scales))
        provenance["scales"] = scale_src

    # Plan type heuristic
    for pat, label in _PLAN_TYPE_RULES:
        if pat.search(tb_text):
            fields["plan_type"] = label
            provenance["plan_type"] = "title_block_zone"
            break
    if "plan_type" not in fields:
        for pat, label in _PLAN_TYPE_RULES:
            if pat.search(full_text):
                fields["plan_type"] = label
                provenance["plan_type"] = "sheet_body_fallback"
                break

    return {
        "fields": fields,
        "provenance": provenance,
        "raw_lines": raw_tb_lines[:40],
        "zone_detected": bool(raw_tb_lines),
    }
