"""Low-fidelity rebuild for PDFs without an editable text layer.

The promise is explicit: this path is not the original design. It produces an
editable DOCX (and a PDF when a renderer is available) and reports everything
that was approximated.
"""

from __future__ import annotations

import html as html_lib
import io
import os
import tempfile
from typing import Any

from docx import Document
from docx.shared import Pt, RGBColor

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover - older wheels
    import fitz  # type: ignore[no-redef]


def _ordered(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(block: dict) -> tuple:
        bbox = block.get("bbox") or [0, 0, 0, 0]
        return (int(block.get("page") or 1), float(bbox[1]), float(bbox[0]))

    return sorted(blocks, key=key)


def _rgb(value: str) -> RGBColor | None:
    value = (value or "").lstrip("#")
    if len(value) != 6:
        return None
    try:
        return RGBColor(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    except ValueError:
        return None


def rebuild_docx(
    blocks: list[dict[str, Any]], style_tokens: dict[str, Any]
) -> tuple[bytes, dict]:
    document = Document()
    normal = document.styles["Normal"]
    family = str(style_tokens.get("font_family") or "Calibri")
    body_size = float(style_tokens.get("body_size") or 10.5)
    normal.font.name = family
    normal.font.size = Pt(body_size)

    page_size = style_tokens.get("page_size") or []
    section = document.sections[0]
    if len(page_size) == 2:
        section.page_width = Pt(float(page_size[0]))
        section.page_height = Pt(float(page_size[1]))

    for block in _ordered(blocks):
        text = str(block.get("text") or "").strip()
        if not text:
            continue
        kind = str(block.get("kind") or "paragraph")
        level = int(block.get("level") or 0)
        if kind == "heading":
            paragraph = document.add_heading(text, level=min(max(level, 1), 3))
        elif kind == "bullet":
            paragraph = document.add_paragraph(text, style="List Bullet")
        else:
            paragraph = document.add_paragraph(text)
        for run in paragraph.runs:
            if block.get("font_size"):
                run.font.size = Pt(float(block["font_size"]))
            run.font.bold = bool(block.get("bold"))
            run.font.italic = bool(block.get("italic"))
            color = _rgb(str(block.get("color") or ""))
            if color is not None:
                run.font.color.rgb = color

    buffer = io.BytesIO()
    document.save(buffer)
    report = {
        "strategy": "pdf_rebuild",
        "note": (
            "This PDF had no reliable text layer, so the resume was rebuilt from its "
            "extracted layout settings. The design is close, not identical. The DOCX "
            "download is fully editable."
        ),
        "approximated": [
            "Column geometry is rebuilt as a single flow.",
            "Exact line breaks and spacing may differ.",
            "Decorative elements and images are not reproduced.",
        ],
    }
    return buffer.getvalue(), report


def _blocks_html(blocks: list[dict[str, Any]], style_tokens: dict[str, Any]) -> tuple[str, str]:
    family = html_lib.escape(str(style_tokens.get("font_family") or "Helvetica"))
    body_size = float(style_tokens.get("body_size") or 10.5)
    parts: list[str] = []
    for block in _ordered(blocks):
        text = html_lib.escape(str(block.get("text") or "").strip())
        if not text:
            continue
        kind = str(block.get("kind") or "paragraph")
        if kind == "heading":
            level = min(max(int(block.get("level") or 1), 1), 3)
            parts.append(f"<h{level}>{text}</h{level}>")
        elif kind == "bullet":
            parts.append(f"<p class=\"bullet\">• {text}</p>")
        else:
            parts.append(f"<p>{text}</p>")
    body = "\n".join(parts)
    css = (
        f"body {{ font-family: {family}, Helvetica, Arial, sans-serif; "
        f"font-size: {body_size}pt; color: #111; margin: 0; }}"
        "h1 { font-size: 1.6em; margin: 0 0 6pt 0; }"
        "h2 { font-size: 1.2em; margin: 10pt 0 4pt 0; }"
        "h3 { font-size: 1.05em; margin: 8pt 0 3pt 0; }"
        "p { margin: 0 0 3pt 0; line-height: 1.35; }"
        ".bullet { padding-left: 10pt; }"
    )
    return f"<html><body>{body}</body></html>", css


def rebuild_pdf(
    blocks: list[dict[str, Any]], style_tokens: dict[str, Any]
) -> bytes | None:
    """Render the rebuilt HTML to PDF with PyMuPDF Story, if the API is available."""
    html, css = _blocks_html(blocks, style_tokens)
    page_size = style_tokens.get("page_size") or [612, 792]
    width, height = float(page_size[0]), float(page_size[1])
    handle, path = tempfile.mkstemp(suffix=".pdf")
    os.close(handle)
    try:
        story = fitz.Story(html=html, user_css=css)
        writer = fitz.DocumentWriter(path)
        more = True
        guard = 0
        while more and guard < 20:
            device = writer.begin_page(fitz.Rect(0, 0, width, height))
            more, _ = story.place(fitz.Rect(36, 36, width - 36, height - 36))
            story.draw(device)
            writer.end_page()
            guard += 1
        writer.close()
        with open(path, "rb") as file:
            return file.read()
    except Exception:  # an optional renderer must never fail the tailoring run
        return None
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
