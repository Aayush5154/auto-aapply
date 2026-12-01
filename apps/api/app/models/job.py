"""Job sources, companies, listings, verification and match results."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.enums import JobStatus, RunStatus


class JobSource(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "job_sources"

    key: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(300))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    attribution_text: Mapped[str | None] = mapped_column(Text)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    health: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class Company(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("normalized_name", name="uq_company_normalized"),)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    domain: Mapped[str | None] = mapped_column(String(200))
    logo_url: Mapped[str | None] = mapped_column(String(400))


class SourceCompany(UUIDPrimaryKey, Base):
    __tablename__ = "source_companies"
    __table_args__ = (UniqueConstraint("source_id", "board_token", name="uq_source_board"),)

    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_sources.id", ondelete="CASCADE"), nullable=False
    )
    board_token: Mapped[str] = mapped_column(String(160), nullable=False)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    company_domain: Mapped[str | None] = mapped_column(String(200))
    logo_url: Mapped[str | None] = mapped_column(String(400))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    jobs_seen: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)


class Job(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_job_source_external"),
        Index("ix_jobs_status_posted", "status", "posted_at"),
        Index("ix_jobs_dedupe", "dedupe_key"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_sources.id", ondelete="CASCADE"), index=True
    )
    source_company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source_companies.id", ondelete="SET NULL")
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    canonical_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    title_normalized: Mapped[str] = mapped_column(String(300), nullable=False)
    description_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)

    location_raw: Mapped[str | None] = mapped_column(Text)
    locations: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    workplace_type: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)
    employment_type: Mapped[str] = mapped_column(String(16), default="unknown", nullable=False)

    experience_min_months: Mapped[int | None] = mapped_column(Integer)
    experience_max_months: Mapped[int | None] = mapped_column(Integer)
    salary_min: Mapped[float | None] = mapped_column(Numeric(12, 2))
    salary_max: Mapped[float | None] = mapped_column(Numeric(12, 2))
    salary_currency: Mapped[str | None] = mapped_column(String(8))
    salary_period: Mapped[str | None] = mapped_column(String(16))

    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    posted_at_field: Mapped[str | None] = mapped_column(String(60))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=datetime.utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=datetime.utcnow
    )

    application_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000))

    status: Mapped[str] = mapped_column(String(16), default=JobStatus.unverified.value, nullable=False)
    status_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_method: Mapped[str | None] = mapped_column(String(40))
    status_detail: Mapped[str | None] = mapped_column(Text)
    is_indexed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class JobRequirement(Base):
    __tablename__ = "job_requirements"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    skills_required: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    skills_preferred: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    min_years: Mapped[float | None] = mapped_column(Float)
    max_years: Mapped[float | None] = mapped_column(Float)
    degree_level: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    graduation_years: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    seniority: Mapped[str | None] = mapped_column(String(24))
    extraction_method: Mapped[str] = mapped_column(String(16), default="heuristic", nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )


class SearchRun(UUIDPrimaryKey, Base):
    __tablename__ = "search_runs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    filters_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    candidate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verified_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unverified_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    returned_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_status: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    shortfall_reason: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=RunStatus.done.value, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )


class Match(UUIDPrimaryKey, Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("search_run_id", "job_id", name="uq_match_run_job"),)

    search_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("search_runs.id", ondelete="CASCADE"), index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    subscores: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    eligibility: Mapped[str] = mapped_column(String(32), nullable=False)
    score_cap_applied: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    cap_reason: Mapped[str | None] = mapped_column(Text)
    matching_skills: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    missing_skills: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    relevant_experience: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    concerns: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rank: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )


class SavedJob(UUIDPrimaryKey, Base):
    __tablename__ = "saved_jobs"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_saved_user_job"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )


class BackgroundJob(UUIDPrimaryKey, Base):
    __tablename__ = "background_jobs"

    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )
