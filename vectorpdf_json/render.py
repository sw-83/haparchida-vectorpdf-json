# SPDX-License-Identifier: Apache-2.0
"""Render AI-readable outputs: Canonical JSON, English Markdown Briefing, and RAG chunks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import DrawingDocument


def render_markdown(doc: DrawingDocument) -> str:
    """Render an English-default AI Quick-Read Markdown briefing."""
    obs = doc.observed_metadata
    qa = doc.quality_audit
    hist = doc.chronological_comparison
    p0 = doc.pages[0] if doc.pages else None

    lines: list[str] = [
        "---",
        f"schema: {doc.schema}",
        f"doc_id: {doc.doc_id}",
        f"logical_plan_candidate: {doc.logical_plan_candidate}",
        f"source_filename: {doc.source_filename}",
        f"ingested_at: {doc.ingested_at}",
        f"backends_used: [{', '.join(qa.backends_used)}]",
        f"sheet_format: {p0.geometry.detected_format if p0 else 'unknown'}",
        f"pages: {len(doc.pages)}",
        f"discrepancies_count: {len(obs.discrepancies)}",
        f"open_cde_linked: {str(bool(doc.open_cde.get('document_id'))).lower()}",
        "---",
        "",
        f"# Architectural Vector Drawing — `{doc.logical_plan_candidate}` (`{doc.doc_id}`)",
        "",
        "## AI Quick-Read Summary",
    ]

    if p0:
        g = p0.geometry
        lines.append(
            f"- **Sheet Geometry (Page 1):** `{g.detected_format}` ({g.width_mm} × {g.height_mm} mm, {g.orientation}, rotation `{g.rotation_deg}°`) — vector drawing: `{g.is_vector_drawing}` ({g.drawing_classification_reason})."
        )
    lines.append(
        f"- **Observed Scales (as-is):** {', '.join(obs.sheet_text_candidates.get('scale_candidates', [])) or 'none detected'}."
    )
    lines.append(
        f"- **Observed Revision Labels (as-is):** filename=`{obs.filename_candidates.get('revision_candidates', [])}`, sheet_text=`{obs.sheet_text_candidates.get('revision_candidates', [])}`."
    )
    lines.append(
        f"- **Detected Sheet Sections:** {', '.join(obs.detected_sheet_sections) or 'none detected deterministically'}."
    )
    lines.append(
        f"- **Standards Referenced:** {', '.join(obs.standards_referenced) or 'none detected'}."
    )
    lines.append(
        f"- **CAD Layers (OCG):** {qa.visible_ocg_layers} visible, {qa.hidden_ocg_layers} switched off (quarantined)."
    )
    lines.append(
        f"- **Extraction Backends:** `{', '.join(qa.backends_used)}` | audit status: `{qa.audit_status}` | confidence: `{qa.confidence_scores}` | text coverage: `{qa.text_coverage_ratio if qa.text_coverage_ratio is not None else 'n/a (pypdf-only)'}` | outlined text suspected: `{qa.outlined_text_suspected}`."
    )

    if obs.discrepancies:
        lines.append("")
        lines.append("> [!WARNING] Observed Metadata Discrepancies (Human Error Check)")
        for d in obs.discrepancies:
            lines.append(
                f"> - **{d['field']}**: filename={d.get('filename_observed')} vs. sheet_text={d.get('sheet_text_observed')} — {d['note']}"
            )

    lines.extend(
        [
            "",
            "## Observed Metadata (Recorded As-Is, Never Overwritten) {#p1-meta}",
            "",
            "| Source | Observed Values |",
            "| :--- | :--- |",
            f"| Filename (`raw`) | `{obs.filename_raw}` |",
            f"| Filename (`candidates`) | `plan_ids={obs.filename_candidates.get('plan_id_candidates', [])}`, `revs={obs.filename_candidates.get('revision_candidates', [])}`, `dates={obs.filename_candidates.get('date_candidates', [])}` |",
            f"| Sheet Text (`candidates`) | `plan_ids={obs.sheet_text_candidates.get('plan_id_candidates', [])}`, `revs={obs.sheet_text_candidates.get('revision_candidates', [])}`, `scales={obs.sheet_text_candidates.get('scale_candidates', [])}`, `status={obs.sheet_text_candidates.get('status_candidates', [])}` |",
            f"| PDF `/Info` (`raw`) | `{json.dumps(obs.pdf_info_raw, ensure_ascii=False)}` |",
            f"| buildingSMART openCDE Slot | `{json.dumps(doc.open_cde, ensure_ascii=False)}` |",
            "",
        ]
    )

    lines.append("## Chronological History Comparison {#p1-history}")
    if not hist.history_enabled:
        lines.append("- History tracking was disabled for this run (`--no-history`).")
    elif hist.previous_doc_id is None:
        lines.append(f"- Prior snapshots for `{doc.logical_plan_candidate}`: `{hist.prior_snapshot_count}`.")
        for note in hist.notes:
            lines.append(f"- {note}")
    else:
        lines.append(
            f"- **Compared Against Previous Snapshot:** `{hist.previous_doc_id}` (`{hist.previous_filename}`, ingested `{hist.previous_ingested_at}`)."
        )
        if hist.metadata_drift:
            lines.append(f"- **Metadata Drift:** `{json.dumps(hist.metadata_drift, ensure_ascii=False)}`")
        if hist.room_changes:
            lines.append(f"- **Room Schedule Changes ({len(hist.room_changes)}):**")
            for rc in hist.room_changes[:15]:
                lines.append(f"  - `{json.dumps(rc, ensure_ascii=False)}`")
        if hist.legend_changes:
            lines.append(f"- **Legend Changes ({len(hist.legend_changes)}):**")
            for lc in hist.legend_changes[:15]:
                lines.append(f"  - `{json.dumps(lc, ensure_ascii=False)}`")
        if hist.dimension_changes:
            lines.append(f"- **Dimension Changes ({len(hist.dimension_changes)}):** `{hist.dimension_changes[:12]}`")
        if hist.undocumented_changes:
            lines.append("- **Plankopf-vs-Reality Consistency Audit (Potential Undocumented Changes):**")
            for uc in hist.undocumented_changes[:10]:
                lines.append(f"  - `{uc['kind']}` `{uc['value']}` — {uc['note']}")
        if hist.ocg_layers_added or hist.ocg_layers_removed:
            lines.append(
                f"- **OCG Layer Changes:** added={hist.ocg_layers_added}, removed={hist.ocg_layers_removed}"
            )
        if hist.added_text_lines:
            lines.append("- **Added Visible Text Lines:**")
            for item in hist.added_text_lines[:20]:
                lines.append(f"  - `+ {item}`")
        if hist.removed_text_lines:
            lines.append("- **Removed Visible Text Lines:**")
            for item in hist.removed_text_lines[:20]:
                lines.append(f"  - `- {item}`")
        for note in hist.notes:
            lines.append(f"- {note}")

    for page in doc.pages:
        g = page.geometry
        v = page.vector_summary
        lines.extend(
            [
                "",
                f"## Page {g.page_number} — {g.detected_format} ({g.orientation}) {{#p{g.page_number}}}",
                "",
                "### Vector Geometry Summary",
                f"- **Primitives:** `{v.total_primitives}` total (`{v.lines}` lines, `{v.curves}` curves, `{v.rectangles}` rects; `{v.stroked_paths}` stroked, `{v.filled_paths}` filled, `{v.dash_pattern_paths}` dashed).",
                f"- **Top Stroke Widths (pt):** `{v.top_stroke_widths_pt}`",
                f"- **Top Colors (Hex):** `{v.top_colors_hex}`",
                "",
            ]
        )

        if page.ocg_layers:
            lines.extend(
                [
                    "### CAD OCG Layers (3-Level Taxonomy)",
                    "",
                    "| Layer Name | Visible | Domain | Functional Group | Primitive Class | Primitives | Text | Backend |",
                    "| :--- | :---: | :--- | :--- | :--- | ---: | ---: | :--- |",
                ]
            )
            for layer in page.ocg_layers:
                lines.append(
                    f"| `{layer.name}` | {'yes' if layer.visible else 'NO (hidden)'} | `{layer.operational_domain}` | `{layer.functional_group}` | `{layer.primitive_class}` | {layer.primitive_count} | {layer.text_count} | `{layer.source_backend}` |"
                )
            lines.append("")

        if page.plankopf and page.plankopf.get("fields"):
            lines.extend(
                [
                    f"### Plankopf / Title Block (DIN EN ISO 7200) {{#p{g.page_number}-pk}}",
                    "",
                    "| Field | Observed Value | Provenance |",
                    "| :--- | :--- | :--- |",
                ]
            )
            prov = page.plankopf.get("provenance", {})
            for k, val in page.plankopf["fields"].items():
                lines.append(f"| `{k}` | `{val}` | `{prov.get(k, 'observed')}` |")
            lines.append("")

        if page.legende:
            lines.extend(
                [
                    f"### Legend / Symbol Dictionary {{#p{g.page_number}-leg}}",
                    "",
                    "| ID | Symbol / Key | Meaning | Matched Color | Active Body Count |",
                    "| :--- | :--- | :--- | :---: | ---: |",
                ]
            )
            for item in page.legende[:25]:
                lines.append(
                    f"| `{item['id']}` | `{item['symbol_key']}` | {item['meaning']} | `{item['matched_vector_color_hex'] or '-'}` | {item['active_body_occurrences']} |"
                )
            lines.append("")

        if page.revision_history or page.revision_clouds:
            lines.append(f"### Revision History & Clouds {{#p{g.page_number}-rev}}")
            if page.revision_history:
                lines.extend(
                    [
                        "",
                        "| Index | Date | Author | Description |",
                        "| :--- | :--- | :--- | :--- |",
                    ]
                )
                for r in page.revision_history:
                    lines.append(f"| `{r['index']}` | `{r['date']}` | `{r['author']}` | {r['description']} |")
            if page.revision_clouds:
                lines.append("")
                lines.append(f"- **Detected Revision Clouds / Markers ({len(page.revision_clouds)}):**")
                for c in page.revision_clouds[:10]:
                    lines.append(f"  - `{c['id']}`: `{c['label']}` (source=`{c['source']}`, bbox=`{c['bbox_norm']}`)")
            lines.append("")

        ent = page.entities or {}
        if ent and (ent.get("rooms") or ent.get("dimensions_count") or ent.get("grid_axes") or ent.get("general_notes") or ent.get("cross_references")):
            lines.append(f"### Drawing Body Semantic Summary {{#p{g.page_number}-entities}}")
            if ent.get("rooms"):
                room_str = ", ".join(
                    f"{r['room_id'] + ' ' if r.get('room_id') else ''}{r['name']}"
                    + (f" ({r['area_m2']} m²)" if r.get("area_m2") else "")
                    for r in ent["rooms"][:15]
                )
                lines.append(f"- **Rooms ({len(ent['rooms'])}):** {room_str}")
            if ent.get("dimensions_count"):
                dim_sample = ", ".join(d["value"] for d in ent.get("dimensions_sample", [])[:12])
                lines.append(f"- **Dimensions ({ent['dimensions_count']} detected):** {dim_sample}")
            if ent.get("elevations"):
                lines.append(f"- **Elevations:** {', '.join(ent['elevations'][:10])}")
            if ent.get("grid_axes"):
                lines.append(f"- **Grid Axes:** {', '.join(ent['grid_axes'])}")
            if ent.get("cross_references"):
                lines.append(f"- **Cross-References:** {', '.join(ent['cross_references'][:15])}")
            if ent.get("general_notes"):
                lines.append("- **General Notes:**")
                for n in ent["general_notes"][:10]:
                    lines.append(f"  - {n}")
            lines.append("")

        if page.all_visible_text_lines:
            lines.append("### Visible Text Lines (Deterministic Extract)")
            for tline in page.all_visible_text_lines[:60]:
                lines.append(f"- {tline}")
            if len(page.all_visible_text_lines) > 60:
                lines.append(f"- *(... {len(page.all_visible_text_lines) - 60} more lines in JSON)*")
            lines.append("")

        if page.hidden_content:
            lines.append("> [!CAUTION] Hidden / Switched-Off Content (Quarantined)")
            for h in page.hidden_content[:20]:
                lines.append(f"> - `{json.dumps(h, ensure_ascii=False)}`")
            lines.append("")

    if qa.llm_assistance_hints or obs.uncertainty_notes:
        lines.extend(["## LLM-Readability & Uncertainty Guidance {#p1-llm}", ""])
        for note in obs.uncertainty_notes:
            lines.append(f"- **Uncertainty:** {note}")
        for hint in qa.llm_assistance_hints:
            lines.append(
                f"- **LLM Assist (`{hint['topic']}`):** {hint['reason']} → *{hint['recommended_action']}*"
            )
        lines.append("")

    if doc.llm_review:
        lines.extend(
            [
                "## Opt-In LLM-Assisted Review {#p1-llm-review}",
                "",
                f"- **Model / Endpoint:** `{doc.llm_review.get('model')}` (`{doc.llm_review.get('base_url')}`)",
                f"- **Anti-Hallucination Guard:** `{json.dumps(doc.llm_review.get('hallucination_guard', {}), ensure_ascii=False)}`",
                "",
                str(doc.llm_review.get("summary", "")).strip(),
                "",
            ]
        )

    return "\n".join(lines)


def build_chunks(doc: DrawingDocument) -> list[dict[str, Any]]:
    """Build compact zone/section chunks for agentic RAG retrieval."""
    chunks: list[dict[str, Any]] = []
    obs = doc.observed_metadata
    hist = doc.chronological_comparison

    chunks.append(
        {
            "chunk_id": f"{doc.doc_id}:summary",
            "doc_id": doc.doc_id,
            "logical_plan_candidate": doc.logical_plan_candidate,
            "section": "observed_metadata",
            "anchor": "#p1-meta",
            "text": json.dumps(
                {
                    "filename_raw": obs.filename_raw,
                    "filename_candidates": obs.filename_candidates,
                    "sheet_text_candidates": obs.sheet_text_candidates,
                    "detected_sheet_sections": obs.detected_sheet_sections,
                    "standards_referenced": obs.standards_referenced,
                    "discrepancies": obs.discrepancies,
                },
                ensure_ascii=False,
            ),
        }
    )

    if hist.history_enabled:
        chunks.append(
            {
                "chunk_id": f"{doc.doc_id}:history",
                "doc_id": doc.doc_id,
                "logical_plan_candidate": doc.logical_plan_candidate,
                "section": "chronological_comparison",
                "anchor": "#p1-history",
                "text": json.dumps(
                    {
                        "previous_doc_id": hist.previous_doc_id,
                        "added_text_lines": hist.added_text_lines,
                        "removed_text_lines": hist.removed_text_lines,
                        "ocg_layers_added": hist.ocg_layers_added,
                        "ocg_layers_removed": hist.ocg_layers_removed,
                        "metadata_drift": hist.metadata_drift,
                    },
                    ensure_ascii=False,
                ),
            }
        )

    for page in doc.pages:
        pno = page.geometry.page_number
        if page.plankopf and page.plankopf.get("fields"):
            chunks.append(
                {
                    "chunk_id": f"{doc.doc_id}:p{pno}:plankopf",
                    "doc_id": doc.doc_id,
                    "logical_plan_candidate": doc.logical_plan_candidate,
                    "section": f"page_{pno}_plankopf",
                    "anchor": f"#p{pno}-pk",
                    "text": json.dumps(page.plankopf, ensure_ascii=False),
                }
            )
        if page.legende:
            chunks.append(
                {
                    "chunk_id": f"{doc.doc_id}:p{pno}:legende",
                    "doc_id": doc.doc_id,
                    "logical_plan_candidate": doc.logical_plan_candidate,
                    "section": f"page_{pno}_legende",
                    "anchor": f"#p{pno}-leg",
                    "text": json.dumps(page.legende, ensure_ascii=False),
                }
            )
        if page.entities:
            chunks.append(
                {
                    "chunk_id": f"{doc.doc_id}:p{pno}:entities",
                    "doc_id": doc.doc_id,
                    "logical_plan_candidate": doc.logical_plan_candidate,
                    "section": f"page_{pno}_entities",
                    "anchor": f"#p{pno}-entities",
                    "text": json.dumps(page.entities, ensure_ascii=False),
                }
            )
        chunks.append(
            {
                "chunk_id": f"{doc.doc_id}:p{pno}:text",
                "doc_id": doc.doc_id,
                "logical_plan_candidate": doc.logical_plan_candidate,
                "section": f"page_{pno}_visible_text",
                "anchor": f"#p{pno}",
                "text": "\n".join(page.all_visible_text_lines),
            }
        )
    return chunks


def write_outputs(doc: DrawingDocument, out_dir: Path, slug: str) -> dict[str, Path]:
    """Write `<slug>.json`, `<slug>.md`, and `<slug>.chunks.jsonl` into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{slug}.json"
    md_path = out_dir / f"{slug}.md"
    chunks_path = out_dir / f"{slug}.chunks.jsonl"

    json_path.write_text(json.dumps(doc.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(doc), encoding="utf-8")

    with chunks_path.open("w", encoding="utf-8") as fh:
        for chunk in build_chunks(doc):
            fh.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    return {"json": json_path, "markdown": md_path, "chunks": chunks_path}
