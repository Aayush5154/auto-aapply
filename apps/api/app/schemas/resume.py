"""Resume upload and document-model schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ResumeOut(ORMModel):
    id: uuid.UUID
    display_name: str
    original_filename: str
    mime_type: str
    size_bytes: int
    source_format: str
    page_count: int
    parse_status: str
    parse_error: str | None = None
    fidelity_class: str
    is_primary: bool
    created_at: datetime | None = None


class ResumeDetail(ResumeOut):
    fidelity_report: dict[str, Any] = Field(default_factory=dict)
    style_tokens: dict[str, Any] = Field(default_factory=dict)
    page_geometry: dict[str, Any] = Field(default_factory=dict)
    block_count: int = 0
    preview_urls: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BlockOut(BaseModel):
    id: str
    page: int
    text: str
    bbox: list[float]
    kind: str
    level: int = 0
    font_name: str = ""
    font_size: float = 0.0
    bold: bool = False
    italic: bool = False
    color: str = "#000000"
    column: int = 0
    meta: dict[str, Any] = Field(default_factory=dict)


class DocumentOut(BaseModel):
    resume_id: uuid.UUID
    blueprint_version: int = 1
    page_geometry: dict[str, Any] = Field(default_factory=dict)
    style_tokens: dict[str, Any] = Field(default_factory=dict)
    fidelity_report: dict[str, Any] = Field(default_factory=dict)
    blocks: list[BlockOut] = Field(default_factory=list)


class ParsePreviewOut(BaseModel):
    resume: ResumeOut
    duplicate: bool = False
    items_extracted: int = 0
    skills_extracted: int = 0
    warnings: list[str] = Field(default_factory=list)
    fidelity_class: str


class ResumeRenameIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
