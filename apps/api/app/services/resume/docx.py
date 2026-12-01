"""DOCX reading with python-docx, in document order, including tables."""

from __future__ import annotations

import io
import statistics
from collections import Counter

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.services.resume.blocks import Block, DocumentLayout, PageGeometry, TextRun

# DOCX has no fixed page geometry without a layout engine; these are nominal.
_NOMINAL_WIDTH = 612.0
_NOMINAL_HEIGHT = 792.0
_LINE_HEIGHT = 15.0


def _run_color(run) -> str:  # noqa: ANN001
    color = getattr(run.font, "color", None)
    rgb = getattr(color, "rgb", None)
    return f"#{str(rgb).lower()}" if rgb else "#000000"


def _paragraph_bulleted(paragraph) -> bool:  # noqa: ANN001
    style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    if "list" in style or "bullet" in style:
        return True
    ppr = paragraph._p.pPr
    return ppr is not None and ppr.find(qn("w:numPr")) is not None


def _heading_level(paragraph) -> int:  # noqa: ANN001
    style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    if style in ("title", "subtitle"):
        return 1
    if style.startswith("heading"):
        digits = "".join(ch for ch in style if ch.isdigit())
        return min(int(digits), 3) if digits else 1
    return 0


def _runs(paragraph) -> tuple[list[TextRun], str, float, bool, bool]:  # noqa: ANN001
    runs: list[TextRun] = []
    sizes: list[float] = []
    bold_votes = italic_votes = total = 0
    for run in paragraph.runs:
        text = run.text or ""
        if not text:
            continue
        size = float(run.font.size.pt) if run.font.size is not None else 0.0
        bold = bool(run.bold)
        italic = bool(run.italic)
        runs.append(TextRun(
            text=text,
            font=(run.font.name or ""),
            size=round(size, 2),
            bold=bold,
            italic=italic,
            underline=bool(run.underline),
            color=_run_color(run),
        ))
        if size:
            sizes.append(size)
        total += 1
        bold_votes += int(bold)
        italic_votes += int(italic)
    dominant = Counter(sizes).most_common(1)[0][0] if sizes else 0.0
    return (
        runs, (runs[0].font if runs else ""), dominant,
        bool(total and bold_votes * 2 >= total),
        bool(total and italic_votes * 2 >= total),
    )


def iter_paragraphs(document) -> list[tuple[str, Paragraph, int, dict | None]]:  # noqa: ANN001
    """Walk the document body in order, yielding (block_id, paragraph, para_index, table_meta).

    Block ids match ``read_docx`` exactly, which is what lets the tailoring patcher
    find the same paragraph later without storing object references.
    """
    items: list[tuple[str, Paragraph, int, dict | None]] = []
    paragraph_index = 0
    text_blocks = 0

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, document)
            items.append((f"p{paragraph_index}", paragraph, paragraph_index, None))
            if (paragraph.text or "").strip():
                text_blocks += 1
            paragraph_index += 1
        elif tag == "tbl":
            table = Table(child, document)
            for r_index, row in enumerate(table.rows):
                for c_index, cell in enumerate(row.cells):
                    for p_index, paragraph in enumerate(cell.paragraphs):
                        items.append((
                            f"t{text_blocks}r{r_index}c{c_index}p{p_index}",
                            paragraph,
                            paragraph_index,
                            {"row": r_index, "col": c_index},
                        ))
                        if (paragraph.text or "").strip():
                            text_blocks += 1
    return items


def read_docx(data: bytes) -> DocumentLayout:
    document = Document(io.BytesIO(data))
    blocks: list[Block] = []
    fonts: Counter[str] = Counter()
    colors: Counter[str] = Counter()
    sizes: list[float] = []
    has_tables = False
    y_cursor = 54.0

    def add_paragraph(paragraph: Paragraph, block_id: str, para_index: int, *,  # noqa: ANN001
                      table_meta: dict | None = None) -> None:
        nonlocal y_cursor
        text = (paragraph.text or "").strip()
        if not text:
            y_cursor += _LINE_HEIGHT * 0.5
            return
        runs, font, size, bold, italic = _runs(paragraph)
        level = _heading_level(paragraph)
        kind = "heading" if level else ("bullet" if _paragraph_bulleted(paragraph) else "paragraph")
        if table_meta is not None:
            kind = "table_cell"
        height = max(_LINE_HEIGHT, _LINE_HEIGHT * max(1, text.count("\n") + 1))
        block = Block(
            id=block_id,
            page=1,
            text=text,
            bbox=[54.0, round(y_cursor, 2), _NOMINAL_WIDTH - 54.0, round(y_cursor + height, 2)],
            kind=kind,
            level=level,
            font_name=font,
            font_size=size,
            bold=bold,
            italic=italic,
            color=runs[0].color if runs else "#000000",
            align=str(paragraph.alignment) if paragraph.alignment is not None else "left",
            runs=runs,
            meta={
                "para_index": para_index,
                "style": paragraph.style.name if paragraph.style is not None else "",
                **(table_meta or {}),
                # DOCX has no page coordinates; bbox is an ordered approximation.
                "position_approx": True,
            },
        )
        blocks.append(block)
        y_cursor += height + 4
        if font:
            fonts[font] += 1
        if runs:
            colors[runs[0].color] += 1
        if size:
            sizes.append(size)

    for block_id, paragraph, para_index, table_meta in iter_paragraphs(document):
        if table_meta is not None:
            has_tables = True
        add_paragraph(paragraph, block_id, para_index, table_meta=table_meta)

    body_size = statistics.median(sizes) if sizes else 11.0
    warnings: list[str] = []
    if has_tables:
        warnings.append(
            "This resume uses tables. Text inside table cells is edited in place; the table "
            "structure is never rebuilt."
        )
    if getattr(document, "inline_shapes", None):
        warnings.append("Inline images are preserved untouched and never regenerated.")
    warnings.append(
        "DOCX preview is generated from the document structure rather than a pixel render, "
        "so pagination in the preview may differ slightly from Word."
    )

    inline_shapes = len(getattr(document, "inline_shapes", []) or [])
    layout = DocumentLayout(
        blocks=blocks,
        pages=[PageGeometry(width=_NOMINAL_WIDTH, height=max(_NOMINAL_HEIGHT, y_cursor),
                            index=0)],
        font_family=fonts.most_common(1)[0][0] if fonts else "",
        body_size=float(body_size),
        colors=[color for color, _ in colors.most_common(8)],
        columns=1,
        has_tables=has_tables,
        has_images=inline_shapes > 0,
        text_chars=sum(len(b.text) for b in blocks),
        warnings=warnings,
    )
    return layout


def render_previews(data: bytes, **_: object) -> list[bytes]:
    """No free DOCX rasteriser is bundled; the UI shows the text layout instead."""
    return []
