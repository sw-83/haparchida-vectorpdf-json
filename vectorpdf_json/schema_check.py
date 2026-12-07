# SPDX-License-Identifier: Apache-2.0
"""Zero-dependency validator for `vectorpdf.drawing/1` canonical JSON documents."""

from __future__ import annotations

from typing import Any


REQUIRED_TOP_KEYS = (
    "schema",
    "doc_id",
    "sha256",
    "ingested_at",
    "source_filename",
    "logical_plan_candidate",
    "open_cde",
    "observed_metadata",
    "quality_audit",
    "chronological_comparison",
    "pages",
)

REQUIRED_PAGE_KEYS = (
    "geometry",
    "ocg_layers",
    "vector_summary",
    "zones",
    "plankopf",
    "legende",
    "revision_history",
    "revision_clouds",
    "entities",
)


def validate_drawing_dict(data: dict[str, Any]) -> list[str]:
    """Return a list of schema validation errors (empty list == valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Root document must be a JSON object."]

    for key in REQUIRED_TOP_KEYS:
        if key not in data:
            errors.append(f"Missing required top-level key: {key}")

    if data.get("schema") != "vectorpdf.drawing/1":
        errors.append(f"Expected schema 'vectorpdf.drawing/1', got {data.get('schema')!r}")

    if len(str(data.get("doc_id", ""))) != 12:
        errors.append("doc_id must be a 12-character hex digest prefix.")
    if len(str(data.get("sha256", ""))) != 64:
        errors.append("sha256 must be a 64-character hex digest.")

    pages = data.get("pages")
    if not isinstance(pages, list) or len(pages) == 0:
        errors.append("pages must be a non-empty list.")
    else:
        for idx, page in enumerate(pages, start=1):
            if not isinstance(page, dict):
                errors.append(f"Page {idx} must be an object.")
                continue
            for pkey in REQUIRED_PAGE_KEYS:
                if pkey not in page:
                    errors.append(f"Page {idx} missing required key: {pkey}")
            zones = page.get("zones", {})
            if isinstance(zones, dict):
                for zname, bbox in zones.items():
                    if not (isinstance(bbox, list) and len(bbox) == 4 and all(0.0 <= float(c) <= 1.0 for c in bbox)):
                        errors.append(f"Page {idx} zone {zname!r} has invalid normalized bbox: {bbox!r}")

    return errors
