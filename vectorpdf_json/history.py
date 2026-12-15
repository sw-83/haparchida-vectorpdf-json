# SPDX-License-Identifier: Apache-2.0
"""Zero-infrastructure cumulative chronological drawing history store.

Stores every converted drawing snapshot in:
  - `<history_dir>/revisions.jsonl` (append-only, human-auditable source of truth)
  - `<history_dir>/drawing_history.db` (local SQLite index for fast timeline & entity diffs)
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .diff_engine import build_semantic_snapshot, compute_snapshot_diff
from .models import ChronologicalComparison, DrawingDocument


def _init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            logical_plan_candidate TEXT NOT NULL,
            source_filename TEXT NOT NULL,
            ingested_at TEXT NOT NULL,
            observed_revisions_json TEXT NOT NULL,
            observed_scales_json TEXT NOT NULL,
            ocg_layers_json TEXT NOT NULL,
            visible_text_lines_json TEXT NOT NULL,
            open_cde_json TEXT NOT NULL,
            semantic_snapshot_json TEXT DEFAULT '{}'
        )
        """
    )
    # Migrate older databases cleanly if semantic_snapshot_json column is missing
    cols = {row[1] for row in conn.execute("PRAGMA table_info(snapshots)").fetchall()}
    if "semantic_snapshot_json" not in cols:
        conn.execute("ALTER TABLE snapshots ADD COLUMN semantic_snapshot_json TEXT DEFAULT '{}'")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_snapshots_plan ON snapshots(logical_plan_candidate, id)"
    )
    conn.commit()
    return conn


def compare_and_record_history(
    doc: DrawingDocument,
    history_dir: Path,
) -> ChronologicalComparison:
    """Compare `doc` against prior snapshots in `history_dir` and append it immutably."""
    history_dir.mkdir(parents=True, exist_ok=True)
    db_path = history_dir / "drawing_history.db"
    jsonl_path = history_dir / "revisions.jsonl"

    curr_snap = build_semantic_snapshot(doc)

    conn = _init_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT doc_id, sha256, source_filename, ingested_at,
                   observed_revisions_json, observed_scales_json,
                   ocg_layers_json, visible_text_lines_json, semantic_snapshot_json
            FROM snapshots
            WHERE logical_plan_candidate = ?
            ORDER BY id ASC
            """,
            (doc.logical_plan_candidate,),
        ).fetchall()

        # Only snapshots recorded before this sha256 was first recorded count as "prior".
        # A rerun of an older revision (e.g. RevB after RevC) must not be compared with a
        # newer one, and an identical rerun must report the same count as the first run.
        already_exists = any(r[1] == doc.sha256 for r in rows)
        first_idx = next((i for i, r in enumerate(rows) if r[1] == doc.sha256), len(rows))
        earlier_rows = rows[:first_idx]
        prior = earlier_rows[-1] if earlier_rows else None

        if prior is not None:
            p_doc_id, p_sha, p_fn, p_ts, p_revs_j, p_scales_j, p_ocgs_j, p_txt_j, p_sem_j = prior
            prev_snap = json.loads(p_sem_j) if (p_sem_j and p_sem_j != "{}") else {
                "doc_id": p_doc_id,
                "sha256": p_sha,
                "source_filename": p_fn,
                "ingested_at": p_ts,
                "observed_revisions": json.loads(p_revs_j),
                "observed_scales": json.loads(p_scales_j),
                "ocg_layers": json.loads(p_ocgs_j),
                "visible_text_lines": json.loads(p_txt_j),
            }
            comp = compute_snapshot_diff(
                prev_snap,
                curr_snap,
                prior_snapshot_count=len(earlier_rows),
                history_enabled=True,
            )
        elif already_exists:
            comp = ChronologicalComparison(
                history_enabled=True,
                prior_snapshot_count=0,
                notes=["Identical SHA-256 already recorded in history; no duplicate snapshot appended."],
            )
            return comp
        else:
            comp = ChronologicalComparison(
                history_enabled=True,
                prior_snapshot_count=0,
                notes=["First recorded snapshot for this logical plan candidate; future conversions will diff against this baseline."],
            )

        if not already_exists:
            record = {
                "doc_id": doc.doc_id,
                "sha256": doc.sha256,
                "logical_plan_candidate": doc.logical_plan_candidate,
                "source_filename": doc.source_filename,
                "ingested_at": doc.ingested_at,
                "observed_revisions": curr_snap["observed_revisions"],
                "observed_scales": curr_snap["observed_scales"],
                "ocg_layers": curr_snap["ocg_layers"],
                "visible_text_line_count": len(curr_snap["visible_text_lines"]),
                "room_count": len(curr_snap["rooms"]),
                "dimension_count": len(curr_snap["dimensions"]),
                "open_cde": doc.open_cde,
            }
            with jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")

            conn.execute(
                """
                INSERT INTO snapshots (
                    doc_id, sha256, logical_plan_candidate, source_filename,
                    ingested_at, observed_revisions_json, observed_scales_json,
                    ocg_layers_json, visible_text_lines_json, open_cde_json,
                    semantic_snapshot_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.doc_id,
                    doc.sha256,
                    doc.logical_plan_candidate,
                    doc.source_filename,
                    doc.ingested_at,
                    json.dumps(curr_snap["observed_revisions"], ensure_ascii=False),
                    json.dumps(curr_snap["observed_scales"], ensure_ascii=False),
                    json.dumps(curr_snap["ocg_layers"], ensure_ascii=False),
                    json.dumps(curr_snap["visible_text_lines"], ensure_ascii=False),
                    json.dumps(doc.open_cde, ensure_ascii=False),
                    json.dumps(curr_snap, ensure_ascii=False),
                ),
            )
            conn.commit()
        return comp
    finally:
        conn.close()


def list_history(history_dir: Path, logical_plan: str | None = None) -> list[dict[str, Any]]:
    """Query accumulated drawing timeline from local SQLite history DB."""
    db_path = history_dir / "drawing_history.db"
    if not db_path.exists():
        return []
    conn = _init_db(db_path)
    try:
        if logical_plan:
            rows = conn.execute(
                """
                SELECT doc_id, logical_plan_candidate, source_filename, ingested_at,
                       observed_revisions_json, observed_scales_json, open_cde_json
                FROM snapshots
                WHERE logical_plan_candidate = ?
                ORDER BY id ASC
                """,
                (logical_plan,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT doc_id, logical_plan_candidate, source_filename, ingested_at,
                       observed_revisions_json, observed_scales_json, open_cde_json
                FROM snapshots
                ORDER BY logical_plan_candidate ASC, id ASC
                """
            ).fetchall()
        return [
            {
                "doc_id": r[0],
                "logical_plan_candidate": r[1],
                "source_filename": r[2],
                "ingested_at": r[3],
                "observed_revisions": json.loads(r[4]),
                "observed_scales": json.loads(r[5]),
                "open_cde": json.loads(r[6]),
            }
            for r in rows
        ]
    finally:
        conn.close()
