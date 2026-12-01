"""Verification: only authoritative signals may mark a job open or closed."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Job, JobSource, SourceCompany
from app.models.enums import JobStatus
from app.sources import get_source
from app.sources.base import CompanyRef, VerificationResult

# Re-verification budget: don't hammer a board for a job we checked recently.
FRESH_VERIFICATION_SECONDS = 6 * 3600
# Aggregator links can never become "open"; re-checking them on every search only
# burns latency, so a recent failed check is trusted for an hour.
FRESH_UNVERIFIED_SECONDS = 3600


def _age_seconds(value: datetime) -> float:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - value).total_seconds()


def _needs_verification(job: Job) -> bool:
    if job.status in (JobStatus.closed.value, JobStatus.stale.value):
        return False
    if job.status_verified_at is None:
        return True
    age = _age_seconds(job.status_verified_at)
    if job.status == JobStatus.unverified.value:
        return age > FRESH_UNVERIFIED_SECONDS
    if job.status == JobStatus.open.value:
        return age > FRESH_VERIFICATION_SECONDS
    return True


async def _check(job: Job, adapter, ref: CompanyRef | None):  # noqa: ANN001
    """Network-only verification. Never touches the DB, so it is safe to fan out."""
    try:
        return await asyncio.wait_for(
            adapter.verify(ref, job.external_id, job.application_url),
            timeout=settings.verify_timeout_seconds + 4,
        )
    except TimeoutError:
        return VerificationResult("unverified", "timeout", "Verification timed out")
    except Exception as exc:  # noqa: BLE001 - a provider failure must not break search
        return VerificationResult("unverified", "request_failed", type(exc).__name__)


def _apply(job: Job, result: VerificationResult) -> None:
    job.status = result.status
    job.status_method = result.method
    job.status_detail = result.detail
    job.status_verified_at = result.checked_at
    job.is_indexed = result.status != JobStatus.closed.value


async def verify_job(session: AsyncSession, job: Job, *, force: bool = False,
                     source_row: JobSource | None = None,
                     source_company: SourceCompany | None = None) -> VerificationResult | None:
    if not force and not _needs_verification(job):
        return None

    if source_row is None:
        source_row = await session.get(JobSource, job.source_id)
    if source_company is None and job.source_company_id:
        source_company = await session.get(SourceCompany, job.source_company_id)
    if source_row is None:
        return VerificationResult("unverified", "none", "Unknown source")

    adapter = get_source(source_row.key)
    if adapter is None:
        return VerificationResult("unverified", "none", "Source adapter unavailable")

    ref = None
    if source_company is not None:
        ref = CompanyRef(source_company.board_token, source_company.company_name,
                         source_company.company_domain)

    result = await _check(job, adapter, ref)
    _apply(job, result)
    return result


async def verify_many(session: AsyncSession, jobs: list[Job],
                      concurrency: int | None = None) -> dict[str, int]:
    """Verify a bounded set of jobs. Returns counts by resulting status.

    HTTP calls run concurrently, but every DB write happens afterwards on the
    caller's session - an AsyncSession must never be used from two tasks.
    """
    counts = {"open": 0, "closed": 0, "unverified": 0, "skipped": 0}
    targets: list[tuple[Job, object, CompanyRef | None]] = []

    source_ids = {job.source_id for job in jobs}
    company_ids = {job.source_company_id for job in jobs if job.source_company_id}
    sources = {
        row.id: row for row in (await session.scalars(
            select(JobSource).where(JobSource.id.in_(source_ids))
        )).all()
    } if source_ids else {}
    source_companies = {
        row.id: row for row in (await session.scalars(
            select(SourceCompany).where(SourceCompany.id.in_(company_ids))
        )).all()
    } if company_ids else {}

    for job in jobs:
        if not _needs_verification(job):
            counts["skipped"] += 1
            continue
        source_row = sources.get(job.source_id)
        adapter = get_source(source_row.key) if source_row is not None else None
        if adapter is None:
            counts["unverified"] += 1
            continue
        source_company = source_companies.get(job.source_company_id) if job.source_company_id else None
        ref = CompanyRef(
            source_company.board_token, source_company.company_name,
            source_company.company_domain,
        ) if source_company is not None else None
        targets.append((job, adapter, ref))

    if not targets:
        return counts

    semaphore = asyncio.Semaphore(concurrency or settings.verify_concurrency)

    async def _run(job: Job, adapter, ref: CompanyRef | None):  # noqa: ANN001
        async with semaphore:
            return job, await _check(job, adapter, ref)

    results = await asyncio.gather(
        *(_run(job, adapter, ref) for job, adapter, ref in targets)
    )
    for job, result in results:
        _apply(job, result)
        counts[result.status] = counts.get(result.status, 0) + 1

    await session.flush()
    return counts


async def mark_stale_jobs(session: AsyncSession, *, days: int = 45) -> int:
    """Retire listings we have not seen or been able to verify for a long time."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (await session.scalars(
        select(Job).where(
            Job.is_indexed.is_(True),
            Job.status != JobStatus.closed.value,
            Job.last_seen_at < cutoff,
        )
    )).all()
    for job in rows:
        job.status = JobStatus.stale.value
        job.is_indexed = False
        job.status_method = "stale_ttl"
        job.status_detail = f"Not seen or verified in {days} days"
    await session.flush()
    return len(rows)


async def verification_summary(session: AsyncSession, job_ids: list[uuid.UUID]) -> dict:
    if not job_ids:
        return {"open": 0, "unverified": 0, "closed": 0}
    rows = (await session.scalars(
        select(Job.status).where(Job.id.in_(job_ids))
    )).all()
    summary = {"open": 0, "unverified": 0, "closed": 0, "stale": 0}
    for status in rows:
        summary[status] = summary.get(status, 0) + 1
    return summary
