# SPDX-License-Identifier: Apache-2.0
"""Cross-Sheet Data Linkage (`_library/`) compatible with `haparchida-pdf-markdown`.

Scans a folder of converted `*.json` (`vectorpdf.drawing/1`) records and emits:
  - `_library/catalog.jsonl`
  - `_library/nodes.csv`
  - `_library/edges.csv` (deterministic, explainable links: `version_of`,
    `references_plan`, `shared_standard`, `same_opencde_container`)
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any


_SEE_SHEET_RE = re.compile(r"^(?:SIEHE\s+PLAN|SEE\s+SHEET)\s+")


def _names_plan(callout: str, plan: str) -> bool:
    """`SEE SHEET A102` names plan `A102` and `PRJ-A102`. Two signs or fewer ("SEE SHEET 1") must be the whole plan number."""
    wanted = _SEE_SHEET_RE.sub("", callout)
    if wanted == plan:
        return True
    if wanted != callout and len(wanted) <= 2:
        return False
    return bool(re.search(rf"(?<![A-Z0-9]){re.escape(wanted)}(?![A-Z0-9])", plan))


def build_library(output_dir: Path) -> dict[str, Any]:
    """Build `_library/` catalog, nodes, and deterministic edges for `output_dir`."""
    output_dir = Path(output_dir)
    lib_dir = output_dir / "_library"
    lib_dir.mkdir(parents=True, exist_ok=True)

    docs: list[dict[str, Any]] = []
    for jp in sorted(output_dir.glob("*.json")):
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and str(data.get("schema", "")).startswith("vectorpdf.drawing/"):
            docs.append(data)

    # Index by doc_id, logical_plan_candidate, sheet_number/plan_id, standards, openCDE doc_id
    by_id: dict[str, dict[str, Any]] = {d["doc_id"]: d for d in docs}
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(src: str, dst: str, etype: str, reason: str) -> None:
        if src == dst or (src, dst, etype) in seen_edges:
            return
        seen_edges.add((src, dst, etype))
        edges.append({"source": src, "target": dst, "type": etype, "reason": reason})

    plan_token_to_doc_ids: dict[str, list[str]] = {}
    std_to_doc_ids: dict[str, list[str]] = {}
    cde_to_doc_ids: dict[str, list[str]] = {}

    for d in docs:
        doc_id = d["doc_id"]
        p0 = (d.get("pages") or [{}])[0]
        fmt = p0.get("geometry", {}).get("detected_format", "unknown")
        obs = d.get("observed_metadata", {})
        qa = d.get("quality_audit", {})
        cde_id = (d.get("open_cde") or {}).get("document_id") or ""

        nodes.append(
            {
                "doc_id": doc_id,
                "logical_plan_candidate": d.get("logical_plan_candidate", ""),
                "source_filename": d.get("source_filename", ""),
                "detected_format": fmt,
                "revision_candidates": ";".join(obs.get("sheet_text_candidates", {}).get("revision_candidates", [])),
                "audit_status": qa.get("audit_status", ""),
                "open_cde_document_id": cde_id,
            }
        )

        # Collect identifiers for cross-reference resolution
        tokens = {d.get("logical_plan_candidate", "").upper()}
        for p in d.get("pages", []):
            pk = p.get("plankopf", {}).get("fields", {})
            for k in ("plan_id", "sheet_number"):
                if pk.get(k):
                    tokens.add(str(pk[k]).upper())
        for tok in tokens:
            if tok:
                plan_token_to_doc_ids.setdefault(tok, []).append(doc_id)

        for std in obs.get("standards_referenced", []):
            std_to_doc_ids.setdefault(std.upper(), []).append(doc_id)

        if cde_id:
            cde_to_doc_ids.setdefault(cde_id, []).append(doc_id)

    # 1. Explicit version_of edges from chronological_comparison
    for d in docs:
        doc_id = d["doc_id"]
        prev_id = (d.get("chronological_comparison") or {}).get("previous_doc_id")
        if prev_id and prev_id in by_id:
            _add_edge(doc_id, prev_id, "version_of", f"chronological successor of {prev_id}")

    # 2. references_plan edges from drawing body cross_references (delimiter-bounded token match)
    for d in docs:
        doc_id = d["doc_id"]
        for p in d.get("pages", []):
            for xref in p.get("entities", {}).get("cross_references", []):
                xr_up = xref.upper().strip()
                if not xr_up:
                    continue
                for tok, target_ids in plan_token_to_doc_ids.items():
                    if tok and _names_plan(xr_up, tok):
                        for tid in target_ids:
                            _add_edge(doc_id, tid, "references_plan", f"callout '{xref}'")

    # 3. shared_standard edges
    for std, dids in std_to_doc_ids.items():
        if len(dids) >= 2:
            for i in range(len(dids)):
                for j in range(i + 1, len(dids)):
                    _add_edge(dids[i], dids[j], "shared_standard", f"both reference {std}")

    # 4. same_opencde_container edges
    for cde_id, dids in cde_to_doc_ids.items():
        if len(dids) >= 2:
            for i in range(len(dids)):
                for j in range(i + 1, len(dids)):
                    _add_edge(dids[i], dids[j], "same_opencde_container", f"openCDE document_id {cde_id}")

    # Write _library/catalog.jsonl, nodes.csv, edges.csv
    catalog_path = lib_dir / "catalog.jsonl"
    with catalog_path.open("w", encoding="utf-8") as fh:
        for n in nodes:
            fh.write(json.dumps(n, ensure_ascii=False) + "\n")

    nodes_path = lib_dir / "nodes.csv"
    with nodes_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "doc_id",
                "logical_plan_candidate",
                "source_filename",
                "detected_format",
                "revision_candidates",
                "audit_status",
                "open_cde_document_id",
            ],
        )
        writer.writeheader()
        writer.writerows(nodes)

    edges_path = lib_dir / "edges.csv"
    with edges_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["source", "target", "type", "reason"])
        writer.writeheader()
        writer.writerows(edges)

    return {
        "library_dir": str(lib_dir),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "edges": edges,
    }
