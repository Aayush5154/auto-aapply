"""PDF reading with PyMuPDF: preserve position, font and colour per block."""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Any

try:  # PyMuPDF renamed its import module in 1.24+
    import pymupdf as fitz
except ImportError:  # pragma: no cover - older wheels
    import fitz  # type: ignore[no-redef]

from app.services.resume.blocks import Block, DocumentLayout, PageGeometry, TextRun

_HEADER_BAND = 42.0
_FOOTER_BAND = 42.0


def _hex_color(value: Any) -> str:
    if isinstance(value, str):
        return value if value.startswith("#") else "#000000"
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return "#000000"
    return f"#{number:06x}"


def _span_bold(span: dict) -> bool:
    flags = int(span.get("flags") or 0)
    font = (span.get("font") or "").lower()
    return bool(flags & 16) or any(
        marker in font for marker in ("bold", "black", "heavy", "semibold", "demi")
    )


def _span_italic(span: dict) -> bool:
    flags = int(span.get("flags") or 0)
    font = (span.get("font") or "").lower()
    return bool(flags & 2) or "italic" in font or "oblique" in font


def _classify(text: str, size: float, body_size: float, bold: bool) -> tuple[str, int]:
    stripped = text.strip()
    if not stripped:
        return "paragraph", 0
    short = len(stripped) <= 70
    looks_like_heading = short and not stripped.endswith((".", ",", ";")) and (
        size >= body_size * 1.25 or (bold and size >= body_size * 1.1)
    )
    if looks_like_heading:
        level = 1 if size >= body_size * 1.6 else 2
        return "heading", level
    if stripped[0] in "•◦▪▫‣·-–*" and len(stripped) > 3:
        return "bullet", 0
    return "paragraph", 0


def _page_columns(blocks: list[Block]) -> int:
    if len(blocks) < 4:
        return 1
    starts = sorted(b.bbox[0] for b in blocks)
    widths = [b.bbox[2] - b.bbox[0] for b in blocks]
    median_width = statistics.median(widths) if widths else 0
    biggest_gap = 0.0
    for left, right in zip(starts, starts[1:], strict=False):
        biggest_gap = max(biggest_gap, right - left)
    # Two real columns have a gutter wider than a typical word gap.
    return 2 if biggest_gap > max(60.0, median_width * 0.45) else 1


def read_pdf(data: bytes) -> DocumentLayout:
    doc = fitz.open(stream=data, filetype="pdf")
    raw_pages: list[tuple[int, list[Block], float, float]] = []
    all_sizes: list[float] = []
    fonts: Counter[str] = Counter()
    colors: Counter[str] = Counter()
    scanned_pages: list[int] = []
    has_images = False

    for pno, page in enumerate(doc):
        width, height = float(page.rect.width), float(page.rect.height)
        images = page.get_images(full=True)
        has_images = has_images or bool(images)
        data_dict = page.get_text("dict")
        page_blocks: list[Block] = []
        page_chars = 0

        for raw in data_dict.get("blocks", []):
            if raw.get("type") != 0:
                continue
            lines = raw.get("lines") or []
            spans: list[dict] = []
            line_texts: list[str] = []
            for line in lines:
                line_spans = [s for s in line.get("spans", []) if (s.get("text") or "").strip()]
                if not line_spans:
                    continue
                line_texts.append("".join(s.get("text", "") for s in line_spans).strip())
                spans.extend(line_spans)
            if not spans:
                continue

            text = " ".join(part for part in line_texts if part).strip()
            if not text:
                continue

            sizes = [round(float(s.get("size") or 0), 2) for s in spans if s.get("size")]
            dominant_size = Counter(sizes).most_common(1)[0][0] if sizes else 0.0
            bold = sum(1 for s in spans if _span_bold(s)) * 2 >= len(spans)
            italic = sum(1 for s in spans if _span_italic(s)) * 2 >= len(spans)
            color = Counter(_hex_color(s.get("color")) for s in spans).most_common(1)[0][0]
            font = Counter((s.get("font") or "") for s in spans).most_common(1)[0][0]
            x0, y0, x1, y1 = (float(v) for v in raw.get("bbox", (0, 0, 0, 0)))

            runs = [
                TextRun(
                    text=s.get("text", ""),
                    font=s.get("font") or "",
                    size=round(float(s.get("size") or 0), 2),
                    bold=_span_bold(s),
                    italic=_span_italic(s),
                    color=_hex_color(s.get("color")),
                )
                for s in spans
            ]

            page_blocks.append(Block(
                id=f"p{pno + 1}b{len(page_blocks) + 1}",
                page=pno + 1,
                text=text,
                bbox=[round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                font_name=font,
                font_size=dominant_size,
                bold=bold,
                italic=italic,
                color=color,
                runs=runs,
            ))
            page_chars += len(text)
            all_sizes.extend(sizes)
            if font:
                fonts[font] += 1
            colors[color] += 1

        if page_chars < 40 and images:
            scanned_pages.append(pno + 1)

        raw_pages.append((pno, page_blocks, width, height))

    body_size = statistics.median(all_sizes) if all_sizes else 10.0
    blocks: list[Block] = []
    pages: list[PageGeometry] = []
    column_count = 1

    for pno, page_blocks, width, height in raw_pages:
        pages.append(PageGeometry(width=width, height=height, index=pno))
        columns = _page_columns(page_blocks)
        column_count = max(column_count, columns)
        split_x = (min(b.bbox[0] for b in page_blocks) + width) / 2 if page_blocks else width / 2

        for block in page_blocks:
            kind, level = _classify(block.text, block.font_size, body_size, block.bold)
            block.kind, block.level = kind, level
            if block.bbox[1] <= _HEADER_BAND and block.font_size < body_size:
                block.kind = "header"
            elif block.bbox[3] >= height - _FOOTER_BAND and block.font_size < body_size:
                block.kind = "footer"
            elif kind == "paragraph" and block.bbox[2] - block.bbox[0] > width * 0.7:
                block.kind = "paragraph"
            block.column = 1 if columns > 1 and block.bbox[0] >= split_x else 0
            blocks.append(block)

    warnings: list[str] = []
    if scanned_pages:
        warnings.append(
            "Pages with no selectable text look scanned: "
            + ", ".join(str(p) for p in scanned_pages)
            + ". Layout-preserving edits are not possible there; a rebuilt version will be "
              "offered instead."
        )
    if column_count > 1:
        warnings.append(
            "This resume uses a multi-column layout. Edits are applied in place, but longer "
            "sentences may wrap differently."
        )
    if has_images:
        warnings.append(
            "The document contains images. Image content is preserved untouched and is never "
            "regenerated."
        )

    layout = DocumentLayout(
        blocks=blocks,
        pages=pages,
        font_family=fonts.most_common(1)[0][0] if fonts else "",
        body_size=float(body_size),
        colors=[color for color, _ in colors.most_common(8)],
        columns=column_count,
        has_images=has_images,
        text_chars=sum(len(b.text) for b in blocks),
        scanned_pages=scanned_pages,
        warnings=warnings,
    )
    doc.close()
    return layout


def render_previews(data: bytes, *, dpi: int = 110, max_pages: int = 3) -> list[bytes]:
    """Render page previews for the review UI. PDF only (DOCX has no free renderer)."""
    doc = fitz.open(stream=data, filetype="pdf")
    images: list[bytes] = []
    for index in range(min(len(doc), max_pages)):
        pixmap = doc[index].get_pixmap(dpi=dpi)
        images.append(pixmap.tobytes("png"))
    doc.close()
    return images


def page_count(data: bytes) -> int:
    doc = fitz.open(stream=data, filetype="pdf")
    count = len(doc)
    doc.close()
    return count
