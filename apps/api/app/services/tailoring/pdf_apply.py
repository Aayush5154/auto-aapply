"""PDF in-place patcher: redact the edited rectangle, re-insert the new text.

Only the rectangles of accepted edits are touched. Fonts are re-inserted with a
metric-compatible base font; every substitution is reported, never hidden.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

try:  # PyMuPDF renamed its import module in 1.24+
    import pymupdf as fitz
except ImportError:  # pragma: no cover - older wheels
    import fitz  # type: ignore[no-redef]

from app.services.tailoring.ledger import normalize_space

_BASE_FONTS = ("helv", "tiro")
_SERIF_MARKERS = ("times", "serif", "garamond", "georgia", "cambria", "book")


def _hex_to_rgb(value: str) -> tuple[float, float, float]:
    value = (value or "#000000").lstrip("#")
    if len(value) != 6:
        value = "000000"
    try:
        return tuple(int(value[index:index + 2], 16) / 255 for index in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return (0.0, 0.0, 0.0)


def _base_font(font_name: str) -> str:
    lowered = (font_name or "").lower()
    return "tiro" if any(marker in lowered for marker in _SERIF_MARKERS) else "helv"


def _fit_writer(
    page, rect, text: str, fontname: str, size: float  # noqa: ANN001
) -> tuple[float, Any] | None:
    """Find the largest scale whose wrapped text fits, and the writer holding it.

    ``insert_textbox`` disagrees with its own text metrics about vertical space, so
    the wrapping is done through ``TextWriter``, whose overflow list is reliable.
    """
    font = fitz.Font(fontname)
    for scale in (1.0, 0.97, 0.95, 0.93, 0.92):
        writer = fitz.TextWriter(page.rect)
        overflow = writer.fill_textbox(
            rect, text, font=font, fontsize=size * scale, align=0,
        )
        if not overflow:
            return size * scale, writer
    return None


def _background_color(page, rect) -> tuple[float, float, float]:  # noqa: ANN001
    try:
        pixmap = page.get_pixmap(clip=rect, dpi=72, alpha=False)
        if pixmap.width < 2 or pixmap.height < 2:
            return (1.0, 1.0, 1.0)
        samples: Counter[tuple[int, int, int]] = Counter()
        corners = (
            pixmap.pixel(0, 0),
            pixmap.pixel(pixmap.width - 1, 0),
            pixmap.pixel(0, pixmap.height - 1),
            pixmap.pixel(pixmap.width - 1, pixmap.height - 1),
        )
        for corner in corners:
            samples[(int(corner[0]), int(corner[1]), int(corner[2]))] += 1
        red, green, blue = samples.most_common(1)[0][0]
        return (red / 255, green / 255, blue / 255)
    except Exception:  # sampling is cosmetic; white is the safe fallback
        return (1.0, 1.0, 1.0)


def apply_pdf_edits(
    original: bytes, edits: list[dict[str, Any]], blocks_by_id: dict[str, dict]
) -> tuple[bytes, dict]:
    document = fitz.open(stream=original, filetype="pdf")
    page_count_before = len(document)
    applied: list[str] = []
    failed: list[dict] = []
    substitutions: dict[str, str] = {}

    for edit in edits:
        block_id = str(edit.get("block_id"))
        block = blocks_by_id.get(block_id)
        if block is None:
            failed.append({"block_id": block_id, "reason": "This section could not be located."})
            continue
        page_index = int(block.get("page") or 1) - 1
        if page_index < 0 or page_index >= len(document):
            failed.append({"block_id": block_id, "reason": "This page is missing from the file."})
            continue
        bbox = block.get("bbox") or []
        if len(bbox) != 4:
            failed.append({"block_id": block_id, "reason": "This section has no position."})
            continue

        text = normalize_space(str(edit.get("after") or ""))
        rect = fitz.Rect(float(bbox[0]), float(bbox[1]),
                         float(bbox[2]), float(bbox[3]))
        if rect.width <= 2 or rect.height <= 2:
            failed.append({"block_id": block_id, "reason": "This section is too small to edit."})
            continue

        page = document[page_index]
        page_area = page.rect.width * page.rect.height
        if page_area > 0 and (rect.width * rect.height) / page_area > 0.45:
            failed.append({
                "block_id": block_id,
                "reason": (
                    "This text region covers too much of the page to rewrite in place without "
                    "risking the layout, so it was left untouched."
                ),
            })
            continue

        size = float(block.get("font_size") or 10)
        fontname = _base_font(str(block.get("font_name") or ""))
        fit = _fit_writer(page, rect, text, fontname, size)
        if fit is None:
            failed.append({
                "block_id": block_id,
                "reason": (
                    "The rewritten text could not fit the original box without changing the "
                    "layout, so it was not applied."
                ),
            })
            continue

        _fitted, writer = fit
        color = _hex_to_rgb(str(block.get("color") or "#000000"))
        fill = _background_color(page, rect)
        page.add_redact_annot(rect, fill=fill)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
        writer.write_text(page, color=color)
        applied.append(block_id)
        original_font = str(block.get("font_name") or "unknown")
        substitutions[original_font] = f"PDF base font {fontname}"

    patched = document.tobytes(garbage=3, deflate=True)
    page_count_after = len(fitz.open(stream=patched, filetype="pdf"))
    document.close()

    report = {
        "strategy": "pdf_patch",
        "applied": applied,
        "failed": failed,
        "font_substitutions": substitutions,
        "page_count_before": page_count_before,
        "page_count_after": page_count_after,
        "note": (
            "Only the edited text boxes changed. Reflow inside a rewritten paragraph can "
            "shift its own line breaks; everything outside those boxes is untouched."
        ),
    }
    return patched, report
