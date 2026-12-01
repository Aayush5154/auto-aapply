"""Resume tailoring API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class TailoringCreateIn(BaseModel):
    resume_id: uuid.UUID
    job_id: uuid.UUID
    approved: bool = False
    force: bool = False
    """Re-plan a pair that already has a pending or ready tailoring."""


class TailoringApprovalIn(BaseModel):
    approved: Literal[True]


class TailoringEditStatusIn(BaseModel):
    status: Literal["accepted", "rejected"]


class TailoringEditOut(BaseModel):
    id: uuid.UUID
    block_id: str | None = None
    kind: str | None = None
    edit_type: str
    before_text: str
    after_text: str
    rationale: str | None = None
    job_keyword: str | None = None
    source: str = "deterministic"
    status: str
    blocked_reason: str | None = None
    applied: bool = False


class TailoringOut(BaseModel):
    id: uuid.UUID
    status: str
    strategy: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    approved_at: datetime | None = None
    generated_at: datetime | None = None
    parent_id: uuid.UUID | None = None
    resume: dict[str, Any] = Field(default_factory=dict)
    job: dict[str, Any] = Field(default_factory=dict)
    edit_plan: dict[str, Any] = Field(default_factory=dict)
    accuracy_report: dict[str, Any] = Field(default_factory=dict)
    fidelity_report: dict[str, Any] = Field(default_factory=dict)
    changes_summary: dict[str, Any] = Field(default_factory=dict)
    model_meta: dict[str, Any] = Field(default_factory=dict)
    dirty: bool = False
    preview_urls: list[str] = Field(default_factory=list)
    downloads: dict[str, bool] = Field(default_factory=dict)
    edits: list[TailoringEditOut] = Field(default_factory=list)
