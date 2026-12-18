# SPDX-License-Identifier: Apache-2.0
"""Native `haparchida.card/1` writer for haparchida-vectorpdf-json.

Writes `<slug>.card.json` next to `<slug>.json` using the bundled contract kit
(`vectorpdf_json.contract.card_check`). Zero imports from any other haparchida repository.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from vectorpdf_json.contract import card_check

SCHEMA = "vectorpdf.drawing/1"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_LEVEL_RE = re.compile(card_check.vocab()["level_code"]["pattern"])
_EMAIL_RE = card_check.EMAIL_RE
_METHOD_SAFE = re.compile(r"[^A-Za-z0-9_.:()*+/ -]")


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _safe_raw(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return card_check.redact_local_paths(_EMAIL_RE.sub("[redacted-email]", value))


def _pointer(*parts: Any) -> str:
    escaped = [str(p).replace("~", "~0").replace("/", "~1") for p in parts]
    return "native:/" + "/".join(escaped)


def _claim(
    key: str,
    value: Any,
    raw: Any,
    *,
    method: str,
    evidence: str,
    confidence: str,
    origin: str = "observed",
    unit: str | None = None,
    qualifiers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "key": key,
        "value": value,
        "raw": _safe_raw(raw),
        "origin": origin,
        "method": _METHOD_SAFE.sub("_", method),
        "evidence": evidence,
        "confidence": confidence,
    }
    if unit is not None:
        out["unit"] = unit
    if qualifiers:
        out["qualifiers"] = qualifiers
    return out


def _status_value(raw: Any) -> str | None:
    if raw is None or str(raw).strip() == "":
        return None
    return card_check.lookup("status", raw) or card_check.status_from_suitability(card_check.suitability_code(raw))


def _title_block(page: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    for key in ("title_block", "plankopf"):
        block = page.get(key)
        if isinstance(block, dict) and isinstance(block.get("fields"), dict):
            return key, block["fields"]
    return "title_block", {}


def _iso_level(container_id: str) -> str | None:
    iso = card_check.parse_iso19650(container_id)
    level = (iso or {}).get("level", "")
    return level if level and _LEVEL_RE.fullmatch(level) and level not in {"XX", "ZZ"} else None


def _elevation_ffl(page: dict[str, Any]) -> tuple[float, str, tuple[Any, ...]] | None:
    for i, ev in enumerate(((page.get("entities") or {}).get("elevations")) or []):
        raw = ev.get("raw") or ev.get("text") if isinstance(ev, dict) else str(ev)
        parsed = card_check.parse_elevation(raw)
        if parsed and parsed.get("kind") == "ffl":
            return parsed["value_m"], parsed["raw"], ("entities", "elevations", i)
    for line in (page.get("title_block") or page.get("plankopf") or {}).get("raw_lines") or []:
        parsed = card_check.parse_elevation(line)
        if parsed and parsed.get("kind") == "ffl":
            return parsed["value_m"], parsed["raw"], ("title_block", "raw_lines")
    return None


def _doc_claims(d: dict[str, Any], page_index: int, block_key: str, fields: dict[str, Any], page: dict[str, Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    tb = ("pages", page_index, block_key, "fields")

    def add(key: str, value: Any, raw: Any, ev: tuple[Any, ...], confidence: str = "high", origin: str = "observed", unit: str | None = None, method: str | None = None) -> None:
        if value is None or value == "" or value == []:
            return
        if isinstance(value, str) and (_EMAIL_RE.search(value) or card_check.has_local_path(value)):
            return
        out.append(
            _claim(
                key,
                value,
                raw,
                method=method or f"vectorpdf:{'.'.join(str(p) for p in ev[2:] if not isinstance(p, int))}",
                evidence=_pointer(*ev),
                confidence=confidence,
                origin=origin,
                unit=unit,
            )
        )

    plan = _text(fields.get("plan_id"))
    if plan:
        cid = card_check.container_key(plan)
        add("container_id", cid, fields.get("plan_id"), (*tb, "plan_id"))
    else:
        cid = card_check.container_key(d.get("logical_plan_candidate"))
        add("container_id", cid, d.get("logical_plan_candidate"), ("logical_plan_candidate",), "medium", "derived",
            method="vectorpdf:logical_plan_candidate")

    iso = card_check.parse_iso19650(cid)
    if iso:
        add("iso19650.conformance", "7_field", cid, (*tb, "plan_id"), "exact", "derived", method="vectorpdf:iso19650")
        for field, value in iso.items():
            if f"iso19650.{field}" in card_check.vocab()["claim_keys"]:
                add(f"iso19650.{field}", value, cid, (*tb, "plan_id"), "exact", "derived", method="vectorpdf:iso19650")

    add("revision", _text(fields.get("revision")).upper(), fields.get("revision"), (*tb, "revision"))
    file_revs = ((d.get("observed_metadata") or {}).get("filename_candidates") or {}).get("revision_candidates") or []
    if len(file_revs) == 1 and _text(file_revs[0]) and not _text(fields.get("revision")):
        add("revision", _text(file_revs[0]).upper(), file_revs[0],
            ("observed_metadata", "filename_candidates", "revision_candidates", 0), "medium", "derived",
            method="vectorpdf:filename_revision")

    raw_status = fields.get("status")
    add("status", _status_value(raw_status), raw_status, (*tb, "status"))
    add("suitability", card_check.suitability_code(raw_status), raw_status, (*tb, "status"))
    issue = card_check.parse_date(fields.get("issue_date"))
    if issue:
        add("issue_date", issue, fields.get("issue_date"), (*tb, "issue_date"))

    scales = [card_check.parse_scale(s) for s in fields.get("scales") or [] if s]
    scales = sorted({s for s in scales if isinstance(s, int)})
    add("scale_denominators", scales, fields.get("scales"), (*tb, "scales"), unit="ratio")

    level = _iso_level(cid)
    if level:
        add("level_code", level, cid, (*tb, "plan_id"), "medium", "derived", method="vectorpdf:iso19650.level")

    if page is not None:
        ffl = _elevation_ffl(page)
        if ffl is not None:
            add("finished_floor_elevation_m", ffl[0], ffl[1], ("pages", page_index, *ffl[2]), "medium", "observed", unit="m",
                method="vectorpdf:elevation_ffl")

    return out


def _page_level(page: dict[str, Any], page_index: int, doc_level: str | None) -> tuple[str | None, tuple[Any, ...]]:
    """The storey of a page and where it was read."""
    key, fields = _title_block(page)
    plan = _text(fields.get("plan_id"))
    if plan:
        lvl = _iso_level(card_check.container_key(plan))
        if lvl:
            return lvl, ("pages", page_index, key, "fields", "plan_id")
    block = "title_block" if page.get("title_block") else "plankopf"
    for i, line in enumerate((page.get(block) or {}).get("raw_lines") or []):
        parsed = card_check.parse_level_label(line)
        if parsed.get("code") and not parsed.get("ambiguous") and parsed.get("confidence") == "high":
            return parsed["code"], ("pages", page_index, block, "raw_lines", i)
    return doc_level, ("logical_plan_candidate",)


def _rooms(
    d: dict[str, Any],
    doc_level: str | None,
    context_claims_by_ref: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    subjects: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    pages = [p for p in d.get("pages") or [] if isinstance(p, dict)]
    used_refs: set[str] = set()
    for p, page in enumerate(pages):
        page_level, level_evidence = _page_level(page, p, doc_level)
        seen_on_page: set[str] = set()
        for r, room in enumerate(((page.get("entities") or {}).get("rooms")) or []):
            number = _text((room or {}).get("room_id"))
            if not number or number in seen_on_page or _EMAIL_RE.search(number) or card_check.has_local_path(number):
                continue
            seen_on_page.add(number)
            ref = f"room:{number}"
            if ref in used_refs:
                ref = f"room:p{p + 1}:{number}"
                suffix = 2
                while ref in used_refs:
                    ref = f"room:p{p + 1}:{number}_{suffix}"
                    suffix += 1
            used_refs.add(ref)
            ev = ("pages", p, "entities", "rooms", r)
            claims = [_claim("space.number", number, room.get("room_id"), method="vectorpdf:rooms.room_id",
                             evidence=_pointer(*ev, "room_id"), confidence="high")]
            rname = _text(room.get("name"))
            if rname and not _EMAIL_RE.search(rname) and not card_check.has_local_path(rname):
                claims.append(_claim("space.name", rname, room.get("name"), method="vectorpdf:rooms.name",
                                     evidence=_pointer(*ev, "name"), confidence="medium"))
            area = card_check.parse_number(room.get("area_value_m2", room.get("area_m2")))
            if area is not None:
                basis, _ = card_check.match_phrase("area_basis", room.get("raw_line") or "")
                claims.append(_claim("space.area_m2", card_check.round_si(area), room.get("area_m2"), unit="m2",
                                     method="vectorpdf:rooms.area_m2", evidence=_pointer(*ev, "area_m2"),
                                     confidence="high", qualifiers={"area_basis": basis} if basis else None))
            if page_level:
                claims.append(_claim("level_code", page_level, None, method="vectorpdf:iso19650.level",
                                     evidence=_pointer(*level_evidence), confidence="medium", origin="derived"))
            if context_claims_by_ref and ref in context_claims_by_ref:
                claims.extend(context_claims_by_ref[ref])
            subjects.append({"ref": ref, "type": "space", "claims": claims})
            relations.append({"from": ref, "rel": "shown_on", "to": "doc"})
    return subjects, relations


def build_vectorpdf_card(
    doc_dict: dict[str, Any],
    *,
    json_filename: str,
    version: str,
    size_bytes: int | None = None,
    generated_at: str | None = None,
    context_meta: dict[str, str] | None = None,
    context_claims_by_ref: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Build and validate a `haparchida.card/1` file card for a vector PDF drawing."""
    pages = [p for p in doc_dict.get("pages") or [] if isinstance(p, dict)]
    page_index, block_key, fields = 0, "title_block", {}
    for i, page in enumerate(pages):
        block_key, fields = _title_block(page)
        if fields:
            page_index = i
            break
    first_page = pages[page_index] if pages else None
    doc_claims = _doc_claims(doc_dict, page_index, block_key, fields, first_page)
    if context_claims_by_ref and "doc" in context_claims_by_ref:
        doc_claims.extend(context_claims_by_ref["doc"])

    doc_subj = {"ref": "doc", "type": "container", "claims": doc_claims}
    cid = next((c["value"] for c in doc_claims if c["key"] == "container_id"), "")
    room_subjects, relations = _rooms(doc_dict, _iso_level(cid), context_claims_by_ref=context_claims_by_ref)

    sha = _text(doc_dict.get("sha256")).lower()
    if not _SHA_RE.match(sha):
        raise ValueError("Drawing document is missing a valid 64-hex sha256")
    filename = Path(_text(doc_dict.get("source_filename")).replace("\\", "/")).name or "drawing.pdf"
    filename = _EMAIL_RE.sub("[redacted-email]", filename)
    ts = card_check.resolve_generated_at(generated_at or doc_dict.get("ingested_at"))

    safe_warnings = [
        _safe_raw(w) for w in ((doc_dict.get("quality_audit") or {}).get("warnings") or [])
        if isinstance(w, str) and w.strip()
    ]

    card: dict[str, Any] = {
        "schema": card_check.CARD_SCHEMA_ID,
        "card_id": "",
        "producer": {
            "tool": "haparchida-vectorpdf-json",
            "version": version,
            "schema": SCHEMA,
            "generated_at": ts,
        },
        "source": {
            "kind": "file",
            "doc_id": "",
            "sha256": sha,
            "filename": filename,
            "size_bytes": size_bytes,
            "media_type": "application/pdf",
            "inputs": [],
        },
        "outputs": [{"role": "native", "path": json_filename, "schema": SCHEMA}],
        "context": context_meta,
        "subjects": [s for s in ([doc_subj] + room_subjects) if s["claims"]],
        "relations": relations,
        "warnings": safe_warnings,
    }
    refs = {s["ref"] for s in card["subjects"]}
    card["relations"] = [r for r in card["relations"] if r["from"] in refs and r["to"] in refs]
    card_check.finalize_card(card)

    errors = card_check.validate_card(card)
    if errors:
        raise ValueError("Generated vectorpdf card failed contract validation: " + "; ".join(errors[:5]))
    return card


def write_vectorpdf_card(
    doc_dict: dict[str, Any],
    out_dir: str | Path,
    slug: str,
    *,
    json_filename: str,
    version: str,
    size_bytes: int | None = None,
    generated_at: str | None = None,
    context_meta: dict[str, str] | None = None,
    context_claims_by_ref: dict[str, list[dict[str, Any]]] | None = None,
) -> Path:
    """Write `<slug>.card.json` in `out_dir` and return its Path."""
    card = build_vectorpdf_card(
        doc_dict,
        json_filename=json_filename,
        version=version,
        size_bytes=size_bytes,
        generated_at=generated_at,
        context_meta=context_meta,
        context_claims_by_ref=context_claims_by_ref,
    )
    card_path = Path(out_dir) / f"{slug}.card.json"
    card_path.write_text(card_check.json_text(card), encoding="utf-8")
    return card_path
