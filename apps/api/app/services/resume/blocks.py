"""Layout blocks shared by the PDF and DOCX readers.

A block is the smallest unit a tailoring edit may touch. It carries enough
formatting to re-render text in place: font, size, weight, colour and position.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class TextRun:
    text: str
    font: str = ""
    size: float = 0.0
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: str = "#000000"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Block:
    id: str
    page: int
    text: str
    bbox: list[float]
    kind: str = "paragraph"  # heading | paragraph | bullet | contact | table_cell | header | footer
    level: int = 0
    font_name: str = ""
    font_size: float = 0.0
    bold: bool = False
    italic: bool = False
    color: str = "#000000"
    align: str = "left"
    column: int = 0
    runs: list[TextRun] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def editable(self) -> bool:
        return self.kind not in ("header", "footer") and bool(self.text.strip())

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["runs"] = [run.as_dict() for run in self.runs]
        return data


@dataclass
class PageGeometry:
    width: float
    height: float
    index: int


@dataclass
class DocumentLayout:
    blocks: list[Block]
    pages: list[PageGeometry]
    font_family: str = ""
    body_size: float = 0.0
    colors: list[str] = field(default_factory=list)
    columns: int = 1
    has_tables: bool = False
    has_images: bool = False
    text_chars: int = 0
    scanned_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(block.text for block in self.blocks if block.text)

    def style_tokens(self) -> dict[str, Any]:
        headings = [b for b in self.blocks if b.kind == "heading"]
        return {
            "font_family": self.font_family,
            "body_size": self.body_size,
            "colors": self.colors[:8],
            "heading_sizes": sorted({round(b.font_size, 1) for b in headings}),
            "columns": self.columns,
            "has_tables": self.has_tables,
            "page_size": [self.pages[0].width, self.pages[0].height] if self.pages else [],
        }
