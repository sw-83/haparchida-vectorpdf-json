# SPDX-License-Identifier: Apache-2.0
"""Phase 4 Deterministic Entity-Level Revision Diff Engine & Consistency Auditor.

Compares two architectural drawing snapshots (`Rev N-1 -> Rev N`) across:
  - Plankopf / metadata fields
  - Legende / symbol dictionary
  - Room schedules (including numeric area deltas in m²)
  - Dimension strings & elevations
  - Visible CAD OCG layers
  - Revision clouds & Plankopf-vs-Reality consistency audit (flags potential
    undocumented changes without overclaiming).
"""

from __future__ import annotations

from typing import Any

from .models import ChronologicalComparison, DrawingDocument


def _to_float(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return float(str(val).replace(",", "."))
    except ValueError:
        return None


def build_semantic_snapshot(doc: DrawingDocument) -> dict[str, Any]:
    """Extract a compact, JSON-serializable semantic snapshot from a DrawingDocument."""
    all_text: list[str] = []
    all_ocgs: list[str] = []
    all_rooms: list[dict[str, Any]] = []
    all_dims: list[str] = []
    all_legende: list[dict[str, Any]] = []
    all_rev_rows: list[dict[str, Any]] = []
    all_clouds: list[dict[str, Any]] = []
    plankopf_fields: dict[str, Any] = {}

    for p in doc.pages:
        all_text.extend(p.all_visible_text_lines)
        all_ocgs.extend(l.name for l in p.ocg_layers if l.visible)
        if not plankopf_fields and p.plankopf.get("fields"):
            plankopf_fields = dict(p.plankopf["fields"])
        all_legende.extend(p.legende)
        all_rev_rows.extend(p.revision_history)
        all_clouds.extend(p.revision_clouds)
        ent = p.entities or {}
        all_rooms.extend(ent.get("rooms", []))
        for d in ent.get("dimensions_sample", []):
            all_dims.append(d["value"])

    return {
        "doc_id": doc.doc_id,
        "sha256": doc.sha256,
        "source_filename": doc.source_filename,
        "ingested_at": doc.ingested_at,
        "plankopf_fields": plankopf_fields,
        "observed_revisions": doc.observed_metadata.sheet_text_candidates.get("revision_candidates", []),
        "observed_scales": doc.observed_metadata.sheet_text_candidates.get("scale_candidates", []),
        "ocg_layers": sorted(set(all_ocgs)),
        "visible_text_lines": sorted(set(all_text)),
        "legende": all_legende,
        "revision_history": all_rev_rows,
        "revision_clouds": all_clouds,
        "rooms": all_rooms,
        "dimensions": sorted(set(all_dims)),
    }


def compute_snapshot_diff(
    prev: dict[str, Any],
    curr: dict[str, Any],
    *,
    prior_snapshot_count: int = 1,
    history_enabled: bool = True,
) -> ChronologicalComparison:
    """Compute a deterministic entity-level diff between `prev` and `curr` snapshots."""
    comp = ChronologicalComparison(
        history_enabled=history_enabled,
        prior_snapshot_count=prior_snapshot_count,
        previous_doc_id=prev.get("doc_id"),
        previous_filename=prev.get("source_filename"),
        previous_ingested_at=prev.get("ingested_at"),
    )

    prev_txt = set(prev.get("visible_text_lines", []))
    curr_txt = set(curr.get("visible_text_lines", []))
    comp.added_text_lines = sorted(curr_txt - prev_txt)[:80]
    comp.removed_text_lines = sorted(prev_txt - curr_txt)[:80]

    prev_ocg = set(prev.get("ocg_layers", []))
    curr_ocg = set(curr.get("ocg_layers", []))
    comp.ocg_layers_added = sorted(curr_ocg - prev_ocg)
    comp.ocg_layers_removed = sorted(prev_ocg - curr_ocg)

    # 1. Plankopf / metadata drift
    prev_pk = prev.get("plankopf_fields", {})
    curr_pk = curr.get("plankopf_fields", {})
    for key in sorted(set(prev_pk.keys()) | set(curr_pk.keys())):
        if prev_pk.get(key) != curr_pk.get(key):
            comp.metadata_drift.append(
                {"field": f"plankopf.{key}", "previous": prev_pk.get(key), "current": curr_pk.get(key)}
            )
    if prev.get("observed_revisions") != curr.get("observed_revisions"):
        comp.metadata_drift.append(
            {
                "field": "sheet_revision_candidates",
                "previous": prev.get("observed_revisions"),
                "current": curr.get("observed_revisions"),
            }
        )

    # 2. Legend diff
    prev_leg = {item["symbol_key"]: item.get("meaning", "") for item in prev.get("legende", []) if "symbol_key" in item}
    curr_leg = {item["symbol_key"]: item.get("meaning", "") for item in curr.get("legende", []) if "symbol_key" in item}
    for k in sorted(set(curr_leg) - set(prev_leg)):
        comp.legend_changes.append({"change": "added", "symbol_key": k, "meaning": curr_leg[k]})
    for k in sorted(set(prev_leg) - set(curr_leg)):
        comp.legend_changes.append({"change": "removed", "symbol_key": k, "meaning": prev_leg[k]})
    for k in sorted(set(prev_leg) & set(curr_leg)):
        if prev_leg[k] != curr_leg[k]:
            comp.legend_changes.append(
                {"change": "modified", "symbol_key": k, "previous": prev_leg[k], "current": curr_leg[k]}
            )

    # 3. Room schedule diff (match by room_id, fallback to name)
    def _room_key(r: dict[str, Any]) -> str:
        return str(r.get("room_id") or r.get("name") or "").strip().upper()

    prev_rooms = {_room_key(r): r for r in prev.get("rooms", []) if _room_key(r)}
    curr_rooms = {_room_key(r): r for r in curr.get("rooms", []) if _room_key(r)}
    for rk in sorted(set(curr_rooms) - set(prev_rooms)):
        comp.room_changes.append({"change": "added", "room": curr_rooms[rk]})
    for rk in sorted(set(prev_rooms) - set(curr_rooms)):
        comp.room_changes.append({"change": "removed", "room": prev_rooms[rk]})
    for rk in sorted(set(prev_rooms) & set(curr_rooms)):
        pr, cr = prev_rooms[rk], curr_rooms[rk]
        if pr.get("area_m2") != cr.get("area_m2") or pr.get("name") != cr.get("name"):
            pf, cf = _to_float(pr.get("area_m2")), _to_float(cr.get("area_m2"))
            delta = round(cf - pf, 2) if (pf is not None and cf is not None) else None
            comp.room_changes.append(
                {
                    "change": "modified",
                    "room_key": rk,
                    "previous_name": pr.get("name"),
                    "current_name": cr.get("name"),
                    "previous_area_m2": pr.get("area_m2"),
                    "current_area_m2": cr.get("area_m2"),
                    "area_delta_m2": delta,
                }
            )

    # 4. Dimension diff
    prev_dims = set(prev.get("dimensions", []))
    curr_dims = set(curr.get("dimensions", []))
    for d in sorted(curr_dims - prev_dims):
        comp.dimension_changes.append({"change": "added", "value": d})
    for d in sorted(prev_dims - curr_dims):
        comp.dimension_changes.append({"change": "removed", "value": d})

    # 5. Plankopf-vs-Reality Consistency Audit (flag potential undocumented changes)
    rev_desc_text = " ".join(
        str(r.get("description", "")) for r in curr.get("revision_history", [])
    ).lower()
    cloud_labels = " ".join(str(c.get("label", "")) for c in curr.get("revision_clouds", [])).lower()
    declared_context = f"{rev_desc_text} {cloud_labels}"

    for dc in comp.dimension_changes:
        if dc["change"] == "added" and dc["value"].lower() not in declared_context:
            comp.undocumented_changes.append(
                {
                    "kind": "dimension_change",
                    "value": dc["value"],
                    "note": "New/changed dimension value not explicitly referenced in revision table descriptions (verify whether covered by a revision cloud).",
                }
            )

    if (
        not comp.added_text_lines
        and not comp.removed_text_lines
        and not comp.ocg_layers_added
        and not comp.ocg_layers_removed
    ):
        comp.notes.append(
            "No visible text or OCG layer changes detected vs. previous snapshot (binary/vector-only change possible)."
        )

    return comp
