"""Saved jobs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_csrf
from app.api.serializers import job_payload
from app.core.db import get_session
from app.core.errors import NotFound
from app.models import Company, Job, JobSource, Match, SavedJob, User
from app.schemas.job import SavedJobIn, SavedJobOut

router = APIRouter(prefix="/saved", tags=["saved"])


@router.get("", response_model=list[SavedJobOut])
async def list_saved(user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session),
                     limit: int = Query(default=100, ge=1, le=300)) -> list[SavedJobOut]:
    rows = (await session.execute(
        select(SavedJob, Job, Company, JobSource)
        .join(Job, Job.id == SavedJob.job_id)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(SavedJob.user_id == user.id)
        .order_by(SavedJob.created_at.desc())
        .limit(limit)
    )).all()
    if not rows:
        return []

    job_ids = [job.id for _, job, _, _ in rows]
    matches = (await session.scalars(
        select(Match).where(Match.user_id == user.id, Match.job_id.in_(job_ids))
        .order_by(Match.created_at.desc())
    )).all()
    latest: dict[uuid.UUID, Match] = {}
    for match in matches:
        latest.setdefault(match.job_id, match)

    return [
        SavedJobOut(
            id=saved.id,
            created_at=saved.created_at,
            note=saved.note,
            job=job_payload(job, company, source, match=latest.get(job.id), saved=True),
        )
        for saved, job, company, source in rows
    ]


@router.patch("/{job_id}", response_model=SavedJobOut)
async def update_note(job_id: uuid.UUID, payload: SavedJobIn,
                      user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session),
                      _: None = Depends(require_csrf)) -> SavedJobOut:
    saved = await session.scalar(
        select(SavedJob).where(SavedJob.user_id == user.id, SavedJob.job_id == job_id)
    )
    if saved is None:
        raise NotFound("This job is not saved.", code="saved_job_not_found")
    saved.note = payload.note
    await session.commit()

    row = (await session.execute(
        select(Job, Company, JobSource)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(Job.id == job_id)
    )).first()
    job, company, source = row  # type: ignore[misc]
    return SavedJobOut(
        id=saved.id, created_at=saved.created_at, note=saved.note,
        job=job_payload(job, company, source, saved=True),
    )
