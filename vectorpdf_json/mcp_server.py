# SPDX-License-Identifier: Apache-2.0
"""Read-only MCP server.

Exposes strictly read-only agentic discovery and querying tools over converted
`vectorpdf.drawing/1` JSON records and `_history/drawing_history.db`:
  - `list_plans`
  - `get_plan_summary`
  - `query_legend`
  - `query_rooms`
  - `get_revision_timeline`
  - `diff_revisions`

The pure-Python tool handler functions work with zero extra dependencies.
Running the stdio MCP server requires the optional `mcp` Python SDK (`pip install mcp`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .diff_engine import compute_snapshot_diff
from .history import list_history


def _load_converted_docs(output_dir: Path) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    if not output_dir.exists():
        return docs
    for jp in sorted(output_dir.glob("*.json")):
        try:
            d = json.loads(jp.read_text(encoding="utf-8"))
            if isinstance(d, dict) and str(d.get("schema", "")).startswith("vectorpdf.drawing/"):
                docs.append(d)
        except Exception:
            continue
    return docs


def tool_list_plans(output_dir: Path) -> list[dict[str, Any]]:
    """List all converted architectural drawings in `output_dir`."""
    return [
        {
            "doc_id": d["doc_id"],
            "logical_plan_candidate": d.get("logical_plan_candidate"),
            "source_filename": d.get("source_filename"),
            "audit_status": d.get("quality_audit", {}).get("audit_status"),
            "pages": len(d.get("pages", [])),
        }
        for d in _load_converted_docs(output_dir)
    ]


def tool_get_plan_summary(output_dir: Path, doc_id: str) -> dict[str, Any]:
    """Return high-signal metadata, Plankopf, audit, and chronological summary for `doc_id`."""
    for d in _load_converted_docs(output_dir):
        if d.get("doc_id") == doc_id:
            p0 = (d.get("pages") or [{}])[0]
            return {
                "doc_id": d["doc_id"],
                "logical_plan_candidate": d.get("logical_plan_candidate"),
                "source_filename": d.get("source_filename"),
                "geometry_page1": p0.get("geometry"),
                "plankopf_page1": p0.get("plankopf"),
                "observed_metadata": d.get("observed_metadata"),
                "quality_audit": d.get("quality_audit"),
                "chronological_comparison": d.get("chronological_comparison"),
            }
    return {"error": f"doc_id {doc_id!r} not found in {output_dir}"}


def tool_query_legend(output_dir: Path, doc_id: str, query: str = "") -> list[dict[str, Any]]:
    """Search extracted legend/symbol entries for `doc_id`."""
    q = query.strip().lower()
    for d in _load_converted_docs(output_dir):
        if d.get("doc_id") == doc_id:
            items = [item for p in d.get("pages", []) for item in p.get("legende", [])]
            if not q:
                return items
            return [
                it for it in items
                if q in str(it.get("symbol_key", "")).lower() or q in str(it.get("meaning", "")).lower()
            ]
    return []


def tool_query_rooms(output_dir: Path, doc_id: str, query: str = "") -> list[dict[str, Any]]:
    """Search extracted room stamps/labels for `doc_id`."""
    q = query.strip().lower()
    for d in _load_converted_docs(output_dir):
        if d.get("doc_id") == doc_id:
            rooms = [r for p in d.get("pages", []) for r in p.get("entities", {}).get("rooms", [])]
            if not q:
                return rooms
            return [
                r for r in rooms
                if q in str(r.get("room_id", "")).lower() or q in str(r.get("name", "")).lower()
            ]
    return []


def tool_get_revision_timeline(history_dir: Path, logical_plan: str | None = None) -> list[dict[str, Any]]:
    """Return chronological revision snapshots from `_history/drawing_history.db`."""
    return list_history(history_dir, logical_plan=logical_plan)


def tool_diff_revisions(output_dir: Path, from_doc_id: str, to_doc_id: str) -> dict[str, Any]:
    """Compute entity-level diff between two already-converted `doc_id` records."""
    docs = {d["doc_id"]: d for d in _load_converted_docs(output_dir)}
    if from_doc_id not in docs or to_doc_id not in docs:
        return {"error": f"Both doc_ids must exist in {output_dir}"}

    def _to_snap(d: dict[str, Any]) -> dict[str, Any]:
        p0 = (d.get("pages") or [{}])[0]
        return {
            "doc_id": d["doc_id"],
            "source_filename": d.get("source_filename"),
            "ingested_at": d.get("ingested_at"),
            "plankopf_fields": p0.get("plankopf", {}).get("fields", {}),
            "observed_revisions": d.get("observed_metadata", {}).get("sheet_text_candidates", {}).get("revision_candidates", []),
            "observed_scales": d.get("observed_metadata", {}).get("sheet_text_candidates", {}).get("scale_candidates", []),
            "ocg_layers": [l["name"] for p in d.get("pages", []) for l in p.get("ocg_layers", []) if l.get("visible")],
            "visible_text_lines": [t for p in d.get("pages", []) for t in p.get("all_visible_text_lines", [])],
            "legende": [it for p in d.get("pages", []) for it in p.get("legende", [])],
            "revision_history": [r for p in d.get("pages", []) for r in p.get("revision_history", [])],
            "revision_clouds": [c for p in d.get("pages", []) for c in p.get("revision_clouds", [])],
            "rooms": [r for p in d.get("pages", []) for r in p.get("entities", {}).get("rooms", [])],
            "dimensions": [dm["value"] for p in d.get("pages", []) for dm in p.get("entities", {}).get("dimensions_sample", [])],
        }

    from dataclasses import asdict

    comp = compute_snapshot_diff(_to_snap(docs[from_doc_id]), _to_snap(docs[to_doc_id]))
    return asdict(comp)


class McpUnavailableError(RuntimeError):
    """The optional `mcp` SDK is missing or is a version without `mcp.server.fastmcp`."""


def run_mcp_stdio(output_dir: Path, history_dir: Path) -> None:
    """Launch read-only stdio MCP server (requires optional `mcp` package, 1.x)."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        # mcp 2.x removed mcp.server.fastmcp, so a 2.x install lands here too.
        raise McpUnavailableError(
            "the stdio MCP server needs the optional 'mcp' SDK 1.x "
            "(mcp.server.fastmcp not found); install it with: "
            "pip install \"haparchida-vectorpdf-json[mcp]\"  (or: pip install \"mcp>=1.20.0,<2\")"
        ) from exc

    mcp = FastMCP("haparchida-vectorpdf-json")

    @mcp.tool()
    def list_plans() -> list[dict[str, Any]]:
        return tool_list_plans(output_dir)

    @mcp.tool()
    def get_plan_summary(doc_id: str) -> dict[str, Any]:
        return tool_get_plan_summary(output_dir, doc_id)

    @mcp.tool()
    def query_legend(doc_id: str, query: str = "") -> list[dict[str, Any]]:
        return tool_query_legend(output_dir, doc_id, query)

    @mcp.tool()
    def query_rooms(doc_id: str, query: str = "") -> list[dict[str, Any]]:
        return tool_query_rooms(output_dir, doc_id, query)

    @mcp.tool()
    def get_revision_timeline(logical_plan: str | None = None) -> list[dict[str, Any]]:
        return tool_get_revision_timeline(history_dir, logical_plan)

    @mcp.tool()
    def diff_revisions(from_doc_id: str, to_doc_id: str) -> dict[str, Any]:
        return tool_diff_revisions(output_dir, from_doc_id, to_doc_id)

    mcp.run()
