"""Tailored resume versions and individual proposed edits."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.enums import EditStatus, TailoringStatus


class TailoredResume(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "tailored_resumes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(24), default=TailoringStatus.draft.value, nullable=False
    )
    strategy: Mapped[str] = mapped_column(String(24), default="docx_surgical", nullable=False)
    edit_plan: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    accuracy_report: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    fidelity_report: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    changes_summary: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    output_docx_key: Mapped[str | None] = mapped_column(String(300))
    output_pdf_key: Mapped[str | None] = mapped_column(String(300))
    page_count_delta: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model_meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class TailoringEdit(UUIDPrimaryKey, Base):
    __tablename__ = "tailoring_edits"

    tailored_resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tailored_resumes.id", ondelete="CASCADE"), index=True,
        nullable=False,
    )
    block_ref: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    edit_type: Mapped[str] = mapped_column(String(24), nullable=False)
    before_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    after_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=EditStatus.proposed.value, nullable=False)
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    applied: Mapped[bool] = mapped_column(default=False, nullable=False)
