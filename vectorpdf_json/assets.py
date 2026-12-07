# SPDX-License-Identifier: Apache-2.0
"""Phase 3 high-DPI visual zone cropper (optional pymupdf backend).

Exports crisp cropped PNG anchors for `title_block`, `legend`, `revision_table`,
and `revision_clouds` so local/cloud VLMs or humans can inspect ambiguous zones
without rasterizing an entire DIN A0/A1 drawing sheet.
"""

from __future__ import annotations

from pathlib import Path

from .models import PageRecord


def export_zone_crops(
    pdf_path: Path,
    pages: list[PageRecord],
    assets_dir: Path,
    *,
    dpi: int = 160,
    pad_norm: float = 0.015,
) -> list[str]:
    """Export zone crops if optional `pymupdf` is installed; returns list of written filenames."""
    try:
        import fitz
    except Exception:
        return []

    assets_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    doc = fitz.open(str(pdf_path))
    try:
        for page_rec in pages:
            pno = page_rec.geometry.page_number
            if pno < 1 or pno > len(doc):
                continue
            page = doc[pno - 1]
            rect = page.rect
            w, h = float(rect.width), float(rect.height)

            targets: list[tuple[str, list[float]]] = []
            for zname in ("title_block", "legend", "revision_table"):
                if zname in page_rec.zones:
                    targets.append((zname, page_rec.zones[zname]))
            for cloud in page_rec.revision_clouds[:4]:
                if cloud.get("bbox_norm"):
                    targets.append((cloud["id"], cloud["bbox_norm"]))

            for label, bbox in targets:
                x0 = max(0.0, (bbox[0] - pad_norm) * w)
                y0 = max(0.0, (bbox[1] - pad_norm) * h)
                x1 = min(w, (bbox[2] + pad_norm) * w)
                y1 = min(h, (bbox[3] + pad_norm) * h)
                if x1 - x0 < 8 or y1 - y0 < 8:
                    continue
                clip = fitz.Rect(x0, y0, x1, y1)
                fname = f"{pdf_path.stem}_p{pno}_{label}.png"
                pix = page.get_pixmap(dpi=dpi, clip=clip)
                pix.save(str(assets_dir / fname))
                if fname not in page_rec.crop_assets:
                    page_rec.crop_assets.append(fname)
                written.append(fname)
    finally:
        doc.close()
    return written
