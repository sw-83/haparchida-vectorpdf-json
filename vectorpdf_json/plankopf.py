# SPDX-License-Identifier: Apache-2.0
"""Plankopf / Title Block semantic parser (DIN EN ISO 7200 + ISO 19650).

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
    r"\b(WIP(?:\s+S\d)?|Shared(?:\s+S\d)?|Published(?:\s+A\d)?|Archived|Preliminary|For\s+Construction|"
    r"Vorabzug|Freigegeben|Ausführung|En\s+cours|Partagé|Publié|Bon\s+pour\s+exécution|Definitief|Pubblicato)\b",
    re.I,
)
_PLAN_TYPE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(grundriss|floor\s*plan|general\s+arrangement|ground\s+floor|plan\s+de\s+niveau|plattegrond|pianta|planta|\bGA\b)", re.I), "Floor Plan / General Arrangement"),
    (re.compile(r"\b(schnitt|section|coupe|doorsnede|sezione|sección)\b", re.I), "Section"),
    (re.compile(r"\b(ansicht|elevation|façade|facade|gevel|prospetto|alzado)\b", re.I), "Elevation"),
    (re.compile(r"\b(detail|détail|dettaglio|detalle|window\s+sill|wall\s+section)\b", re.I), "Detail"),
    (re.compile(r"\b(lageplan|site\s*plan|plan\s+de\s+masse|situatie|planimetria)\b", re.I), "Site Plan"),
    (re.compile(r"\b(brandschutz|fire\s*safety|sécurité\s+incendie|brandveiligheid)\b", re.I), "Fire Safety Plan"),
    (re.compile(r"\b(rebar|bewehrung|structural|tragwerk|ferraillage|wapening)\b", re.I), "Structural / Reinforcement"),
]


_STANDARD_ID_PREFIXES = {
    "DIN", "ISO", "EN", "VOB", "VDI", "BS", "NF", "SIA",
    "OENORM", "ONORM", "ASTM", "ANSI", "IEC", "IEEE", "ASCE", "ASHRAE", "EC", "EUROCODE",
}


def _date_sort_key(raw: str) -> tuple[int, int, int] | None:
    s = raw.strip()
    m_iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return (y, mo, d)
        return None
    m_eu = re.fullmatch(r"(\d{2})[./](\d{2})[./](\d{4})", s)
    if m_eu:
        a, b, y = int(m_eu.group(1)), int(m_eu.group(2)), int(m_eu.group(3))
        if 1 <= b <= 12 and 1 <= a <= 31:
            return (y, b, a)
        if 1 <= a <= 12 and 1 <= b <= 31:
            return (y, a, b)
    return None


def _rev_sort_key(raw: str) -> tuple[int, int, int, str]:
    s = raw.strip().upper()
    m_iso = re.fullmatch(r"([PC])0*(\d+)(?:\.(\d+))?", s)
    if m_iso:
        stage = 1 if m_iso.group(1) == "P" else 2
        return (stage, int(m_iso.group(2)), int(m_iso.group(3) or 0), s)
    m_num = re.fullmatch(r"(\d+)(?:\.(\d+))?", s)
    if m_num:
        return (0, int(m_num.group(1)), int(m_num.group(2) or 0), s)
    m_alpha = re.fullmatch(r"([A-Z]{1,3})(?:\.?(\d+))?", s)
    if m_alpha:
        val = 0
        for ch in m_alpha.group(1):
            val = val * 26 + (ord(ch) - ord("A") + 1)
        return (0, val, int(m_alpha.group(2) or 0), s)
    return (0, 0, 0, s)


def is_plan_id(value: str) -> bool:
    """False for the number of a standard, such as DIN-EN-ISO-7200."""
    return value.split("-", 1)[0].upper() not in _STANDARD_ID_PREFIXES


def is_revision(value: str) -> bool:
    """`C`, `b`, `AB`, `03`, `P02.01`; not a word such as `by`, `der` or `Datum` that follows `Revision` or `Index`."""
    return bool(re.fullmatch(r"[A-Za-z]|[A-Z]{2}|[A-Za-z]{0,3}\d{1,4}(?:\.\d{1,2})?", value)) and value not in {"BY", "NO", "NR", "OF"}


def _pick_status(text: str) -> str | None:
    """The first status that is not negated: `nicht freigegeben` does not say `freigegeben`."""
    for m in _STATUS_RE.finditer(text):
        if not re.search(r"\b(?:not(?:\s+yet)?|nicht|noch\s+nicht|non|pas|niet)\s+$", text[:m.start()], re.I):
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def _pick_plan_id(text: str) -> str | None:
    for m in _PLAN_ID_RE.finditer(text):
        cand = re.sub(r"\s+", " ", m.group(1)).strip()
        if not is_plan_id(cand):
            continue
        return cand
    return None


def _pick_latest_revision(text: str) -> str | None:
    cands = [re.sub(r"\s+", " ", m.group(1)).strip() for m in _REV_RE.finditer(text)]
    cands = [c for c in cands if is_revision(c)]
    if not cands:
        return None
    best_idx, best_val = 0, cands[0]
    best_key = _rev_sort_key(best_val)
    for idx, cand in enumerate(cands[1:], start=1):
        key = _rev_sort_key(cand)
        if key >= best_key:
            best_key = key
            best_val = cand
            best_idx = idx
    _ = best_idx
    return best_val


def _pick_latest_date(text: str) -> str | None:
    best_val: str | None = None
    best_key: tuple[int, int, int] | None = None
    for m in _DATE_RE.finditer(text):
        cand = m.group(1).strip()
        key = _date_sort_key(cand)
        if key is None:
            continue
        if best_key is None or key >= best_key:
            best_key = key
            best_val = cand
    return best_val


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

    def _search_picker(key: str, picker: Any) -> None:
        val_tb = picker(tb_text)
        if val_tb:
            fields[key] = val_tb
            provenance[key] = "title_block_zone"
            return
        val_all = picker(full_text)
        if val_all:
            fields[key] = val_all
            provenance[key] = "sheet_body_fallback"

    _search_picker("plan_id", _pick_plan_id)
    if "plan_id" not in fields:
        _search_field("sheet_number", _SHEET_NO_RE)
    _search_picker("revision", _pick_latest_revision)
    _search_picker("issue_date", _pick_latest_date)
    _search_picker("status", _pick_status)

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

    confidence = {
        k: ("high" if src == "title_block_zone" else "low")
        for k, src in provenance.items()
    }

    return {
        "fields": fields,
        "provenance": provenance,
        "confidence": confidence,
        "raw_lines": raw_tb_lines[:40],
        "zone_detected": bool(raw_tb_lines),
    }
