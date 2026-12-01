"""Search, browse, job detail, match breakdown, verification and saving."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_csrf
from app.api.serializers import job_payload, match_payload
from app.core.db import get_session
from app.core.errors import ApiError, Conflict, NotFound
from app.core.ratelimit import enforce
from app.models import (
    Company,
    Conversation,
    Job,
    JobRequirement,
    JobSource,
    Match,
    SavedJob,
    SearchRun,
    User,
)
from app.models.enums import JobStatus
from app.schemas.common import OkResponse
from app.schemas.job import (
    BrowseResponse,
    FacetsOut,
    FacetValue,
    JobOut,
    LocationOptionsOut,
    MatchOut,
    SavedJobIn,
    SearchItem,
    SearchRequest,
    SearchResponse,
)
from app.services.chat import agent
from app.services.jobs.families import ROLE_FAMILIES, role_family_for
from app.services.jobs.locations import count_locations
from app.services.jobs.query import apply_hard_filters
from app.services.jobs.search import search_jobs
from app.services.jobs.verify import verify_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _row_payload(job: Job, company: Company, source: JobSource, *,
                 match: Match | None = None, saved: bool = False,
                 detail: bool = False, requirement: JobRequirement | None = None) -> JobOut:
    return job_payload(
        job, company, source, match=match, saved=saved, detail=detail,
        requirement=requirement,
    )


async def _saved_ids(session: AsyncSession, user_id: uuid.UUID,
                     job_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not job_ids:
        return set()
    rows = (await session.scalars(
        select(SavedJob.job_id).where(
            SavedJob.user_id == user_id, SavedJob.job_id.in_(job_ids),
        )
    )).all()
    return set(rows)


async def _resolve_filters(session: AsyncSession, user: User,
                           payload: SearchRequest) -> dict[str, Any]:
    if payload.conversation_id is not None:
        conversation = await session.scalar(
            select(Conversation).where(
                Conversation.id == payload.conversation_id,
                Conversation.user_id == user.id,
            )
        )
        if conversation is None:
            raise NotFound("Conversation not found.", code="conversation_not_found")
        current, _, version, _ = await agent.load_state(session, conversation.id)
        if payload.filters_version is not None and payload.filters_version != version:
            raise Conflict(
                "The filters changed in another tab. Reload before searching.",
                code="filters_stale", details={"current_version": version},
            )
        filters = {**current, **(payload.filters or {})}
        return filters

    if payload.filters:
        from app.services.chat.filters import canonicalize_skill_filters, empty_filters
        return canonicalize_skill_filters({**empty_filters(), **payload.filters})
    raise ApiError(
        "Provide filters or a conversation_id to search.",
        code="filters_required", status_code=422,
    )


@router.post("/search", response_model=SearchResponse)
async def run_search(payload: SearchRequest, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session),
                     _: None = Depends(require_csrf)) -> SearchResponse:
    enforce(f"search:{user.id}", limit=30, window_seconds=60)
    filters = await _resolve_filters(session, user, payload)
    outcome = await search_jobs(
        session, user.id, filters, conversation_id=payload.conversation_id,
        limit=payload.limit, verify_top=payload.verify_top,
    )

    saved = await _saved_ids(session, user.id, [item["job"].id for item in outcome.items])
    items = [
        SearchItem(
            job=_row_payload(
                item["job"], item["company"], item["source"],
                saved=item["job"].id in saved,
            ),
            match=match_payload(item["match"]),
        )
        for item in outcome.items
    ]
    run = outcome.run
    return SearchResponse(
        run_id=run.id,
        requested=payload.limit,
        returned=run.returned_count,
        verified=outcome.returned_verified,
        unverified_available=run.unverified_count,
        shortfall_reason=run.shortfall_reason,
        relaxed=outcome.relaxed,
        duration_ms=run.duration_ms,
        source_status=run.source_status,
        items=items,
    )


@router.get("/search/{run_id}", response_model=SearchResponse)
async def get_run(run_id: uuid.UUID, user: User = Depends(current_user),
                  session: AsyncSession = Depends(get_session)) -> SearchResponse:
    run = await session.scalar(
        select(SearchRun).where(SearchRun.id == run_id, SearchRun.user_id == user.id)
    )
    if run is None:
        raise NotFound("Search run not found.", code="search_run_not_found")

    rows = (await session.execute(
        select(Match, Job, Company, JobSource)
        .join(Job, Job.id == Match.job_id)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(Match.search_run_id == run.id)
        .order_by(Match.rank)
    )).all()
    saved = await _saved_ids(session, user.id, [row[1].id for row in rows])
    items = [
        SearchItem(
            job=_row_payload(job, company, source, saved=job.id in saved),
            match=MatchOut.model_validate(match),
        )
        for match, job, company, source in rows
    ]
    return SearchResponse(
        run_id=run.id,
        requested=20,
        returned=run.returned_count,
        verified=sum(1 for item in items if item.job.status == JobStatus.open.value),
        unverified_available=run.unverified_count,
        shortfall_reason=run.shortfall_reason,
        relaxed=[],
        duration_ms=run.duration_ms,
        source_status=run.source_status,
        items=items,
    )


def _browse_query(*columns):  # noqa: ANN002
    return (
        select(*columns)
        .select_from(Job)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(Job.is_indexed.is_(True), Job.canonical_job_id.is_(None))
    )


@router.get("", response_model=BrowseResponse)
async def browse_jobs(
    q: str | None = Query(default=None, max_length=200),
    status: Literal["open", "unverified", "stale"] | None = Query(default=None),
    workplace: str | None = Query(default=None, max_length=20),
    employment: str | None = Query(default=None, max_length=20),
    country: str | None = Query(default=None, max_length=2),
    state: str | None = Query(default=None, max_length=80),
    city: str | None = Query(default=None, max_length=80),
    role_family: list[str] | None = Query(default=None),
    salary_min: float | None = Query(default=None, ge=0),
    salary_currency: str | None = Query(default=None, min_length=3, max_length=3),
    source: str | None = Query(default=None, max_length=40),
    posted_within_days: int | None = Query(default=None, ge=1, le=365),
    before: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=48),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> BrowseResponse:
    country = country.upper() if country else None
    families = [family for family in (role_family or []) if family in ROLE_FAMILIES]
    filters: dict[str, Any] = {
        "job_types": [employment] if employment else [],
        "work_modes": [workplace] if workplace else [],
        "locations": (
            [{"country": country, "state": state, "city": city}]
            if country or state or city else []
        ),
        "role_families": families,
        "salary_min": salary_min,
        "salary_currency": salary_currency,
        "posted_within_days": posted_within_days,
    }

    def filtered(selection):  # noqa: ANN001, ANN202
        query = apply_hard_filters(_browse_query(*selection), filters)
        if status:
            query = query.where(Job.status == status)
        else:
            query = query.where(Job.status != JobStatus.closed.value)
        if source:
            query = query.where(JobSource.key == source)
        if q:
            from app.services.jobs.text import normalize_title
            pattern = f"%{normalize_title(q)[:120]}%"
            query = query.where(or_(
                Job.title_normalized.ilike(pattern),
                Job.description_text.ilike(f"%{q[:120]}%"),
            ))
        if before is not None:
            query = query.where(Job.first_seen_at < before)
        return query

    total = int(await session.scalar(
        select(func.count()).select_from(filtered([Job.id]).order_by(None).subquery())
    ) or 0)
    rows = (await session.execute(
        filtered([Job, Company, JobSource])
        .order_by(Job.posted_at.desc().nullslast(), Job.first_seen_at.desc(), Job.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).all()
    saved = await _saved_ids(session, user.id, [row[0].id for row in rows])
    items = [_row_payload(job, company, source_row, saved=job.id in saved)
             for job, company, source_row in rows]
    pages = (total + page_size - 1) // page_size
    return BrowseResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
        has_more=page < pages,
        filters={
            "q": q, "status": status, "workplace": workplace, "employment": employment,
            "country": country, "state": state, "city": city,
            "role_families": families, "salary_min": salary_min,
            "salary_currency": salary_currency, "source": source,
            "posted_within_days": posted_within_days,
        },
    )


@router.get("/locations", response_model=LocationOptionsOut)
async def job_locations(user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session)) -> LocationOptionsOut:
    rows = (await session.execute(
        select(Job.location_raw, Job.locations, Job.workplace_type)
        .where(Job.is_indexed.is_(True), Job.status != JobStatus.closed.value,
               Job.canonical_job_id.is_(None))
        .limit(20000)
    )).all()
    return LocationOptionsOut(**count_locations([tuple(row) for row in rows]))


@router.get("/facets", response_model=FacetsOut)
async def facets(user: User = Depends(current_user),
                 session: AsyncSession = Depends(get_session)) -> FacetsOut:
    base = select(Job).where(Job.is_indexed.is_(True), Job.status != JobStatus.closed.value,
                             Job.canonical_job_id.is_(None))

    async def counts(column) -> list[FacetValue]:  # noqa: ANN001
        rows = (await session.execute(
            select(column, func.count()).select_from(Job)
            .where(Job.is_indexed.is_(True), Job.status != JobStatus.closed.value,
                   Job.canonical_job_id.is_(None))
            .group_by(column).order_by(func.count().desc()).limit(25)
        )).all()
        return [FacetValue(value=str(value or "unknown"), count=int(count))
                for value, count in rows]

    total = await session.scalar(
        select(func.count()).select_from(base.subquery())
    ) or 0

    titles = (await session.scalars(
        select(Job.title_normalized).where(
            Job.is_indexed.is_(True), Job.status != JobStatus.closed.value,
            Job.canonical_job_id.is_(None),
        ).limit(4000)
    )).all()
    family_counts: dict[str, int] = {}
    for title in titles:
        family = role_family_for(title)
        if family:
            family_counts[family] = family_counts.get(family, 0) + 1
    role_family = [
        FacetValue(value=value, count=count)
        for value, count in sorted(family_counts.items(), key=lambda item: -item[1])
    ]

    return FacetsOut(
        role_family=role_family,
        workplace_type=await counts(Job.workplace_type),
        employment_type=await counts(Job.employment_type),
        location=await counts(Job.location_raw),
        total=int(total),
    )


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: uuid.UUID, user: User = Depends(current_user),
                  session: AsyncSession = Depends(get_session)) -> JobOut:
    row = (await session.execute(
        select(Job, Company, JobSource)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(Job.id == job_id)
    )).first()
    if row is None:
        raise NotFound("Job not found.", code="job_not_found")
    job, company, source = row
    requirement = await session.get(JobRequirement, job.id)
    match = await session.scalar(
        select(Match).where(Match.user_id == user.id, Match.job_id == job.id)
        .order_by(Match.created_at.desc()).limit(1)
    )
    saved = await session.scalar(
        select(SavedJob.id).where(SavedJob.user_id == user.id, SavedJob.job_id == job.id)
    )
    return _row_payload(job, company, source, match=match, saved=saved is not None,
                        detail=True, requirement=requirement)


@router.get("/{job_id}/match", response_model=MatchOut)
async def get_match(job_id: uuid.UUID, run_id: uuid.UUID | None = Query(default=None),
                    user: User = Depends(current_user),
                    session: AsyncSession = Depends(get_session)) -> MatchOut:
    query = select(Match).where(Match.user_id == user.id, Match.job_id == job_id)
    if run_id is not None:
        query = query.where(Match.search_run_id == run_id)
    match = await session.scalar(query.order_by(Match.created_at.desc()).limit(1))
    if match is None:
        raise NotFound(
            "No match score for this job yet. Run a search first.",
            code="match_not_found",
        )
    return MatchOut.model_validate(match)


@router.post("/{job_id}/verify", response_model=JobOut)
async def verify_now(job_id: uuid.UUID, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session),
                     _: None = Depends(require_csrf)) -> JobOut:
    enforce(f"verify:{user.id}", limit=40, window_seconds=3600)
    row = (await session.execute(
        select(Job, Company, JobSource)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(Job.id == job_id)
    )).first()
    if row is None:
        raise NotFound("Job not found.", code="job_not_found")
    job, company, source = row
    await verify_job(session, job, force=True)
    await session.commit()
    requirement = await session.get(JobRequirement, job.id)
    return _row_payload(job, company, source, detail=True, requirement=requirement)


@router.post("/{job_id}/save", response_model=OkResponse, status_code=201)
async def save_job(job_id: uuid.UUID, payload: SavedJobIn | None = None,
                   user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session),
                   _: None = Depends(require_csrf)) -> OkResponse:
    job = await session.get(Job, job_id)
    if job is None:
        raise NotFound("Job not found.", code="job_not_found")
    existing = await session.scalar(
        select(SavedJob).where(SavedJob.user_id == user.id, SavedJob.job_id == job_id)
    )
    if existing is not None:
        if payload and payload.note is not None:
            existing.note = payload.note
            await session.commit()
        return OkResponse()
    session.add(SavedJob(user_id=user.id, job_id=job_id,
                         note=(payload.note if payload else None)))
    await session.commit()
    return OkResponse()


@router.delete("/{job_id}/save", response_model=OkResponse)
async def unsave_job(job_id: uuid.UUID, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session),
                     _: None = Depends(require_csrf)) -> OkResponse:
    saved = await session.scalar(
        select(SavedJob).where(SavedJob.user_id == user.id, SavedJob.job_id == job_id)
    )
    if saved is not None:
        await session.delete(saved)
        await session.commit()
    return OkResponse()
