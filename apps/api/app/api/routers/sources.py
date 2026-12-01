"""Job source health and honest coverage reporting."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.core.db import get_session
from app.models import Job, JobSource, SourceCompany, User
from app.models.enums import JobStatus
from app.schemas.job import SourceOut

router = APIRouter(prefix="/sources", tags=["sources"])

COVERAGE_NOTE = (
    "Greenhouse, Lever and Ashby do not offer a global job search. AutoApply tracks a "
    "curated registry of company boards, so coverage means 'every open role at the "
    "companies we track', not 'every job on the internet'. Aggregator sources widen "
    "recall but cannot confirm whether a listing is still open."
)


@router.get("", response_model=list[SourceOut])
async def list_sources(user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)) -> list[SourceOut]:
    rows = (await session.scalars(select(JobSource).order_by(JobSource.key))).all()
    result: list[SourceOut] = []
    for source_row in rows:
        jobs = await session.scalar(
            select(func.count()).select_from(Job).where(
                Job.source_id == source_row.id, Job.is_indexed.is_(True),
                Job.canonical_job_id.is_(None),
            )
        )
        open_jobs = await session.scalar(
            select(func.count()).select_from(Job).where(
                Job.source_id == source_row.id, Job.is_indexed.is_(True),
                Job.status == JobStatus.open.value, Job.canonical_job_id.is_(None),
            )
        )
        companies = await session.scalar(
            select(func.count()).select_from(SourceCompany).where(
                SourceCompany.source_id == source_row.id, SourceCompany.enabled.is_(True),
            )
        )
        health = dict(source_row.health or {})
        health["open_jobs"] = int(open_jobs or 0)
        result.append(SourceOut(
            key=source_row.key,
            display_name=source_row.display_name,
            kind=source_row.kind,
            base_url=source_row.base_url,
            attribution_text=source_row.attribution_text,
            enabled=source_row.enabled,
            last_sync_at=source_row.last_sync_at,
            health=health,
            authoritative=source_row.kind == "ats_board",
            companies=int(companies or 0),
            jobs=int(jobs or 0),
        ))
    return result


@router.get("/coverage")
async def coverage(user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session)) -> dict:
    total = await session.scalar(
        select(func.count()).select_from(Job).where(
            Job.is_indexed.is_(True), Job.canonical_job_id.is_(None),
        )
    )
    open_jobs = await session.scalar(
        select(func.count()).select_from(Job).where(
            Job.is_indexed.is_(True), Job.status == JobStatus.open.value,
            Job.canonical_job_id.is_(None),
        )
    )
    unverified = await session.scalar(
        select(func.count()).select_from(Job).where(
            Job.is_indexed.is_(True), Job.status == JobStatus.unverified.value,
            Job.canonical_job_id.is_(None),
        )
    )
    companies = await session.scalar(
        select(func.count()).select_from(SourceCompany).where(SourceCompany.enabled.is_(True))
    )
    return {
        "note": COVERAGE_NOTE,
        "tracked_companies": int(companies or 0),
        "indexed_jobs": int(total or 0),
        "verified_open": int(open_jobs or 0),
        "unverified": int(unverified or 0),
        "policy": (
            "A listing is shown as verified only when the authoritative provider confirms it "
            "is currently open. Unverified listings are labelled and shown after verified "
            "ones. Closed listings are never shown."
        ),
    }
