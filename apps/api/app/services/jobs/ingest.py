"""Board ingestion: fetch, normalise, dedupe and persist real listings."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Company, Job, JobRequirement, JobSource, SourceCompany
from app.models.enums import JobStatus
from app.services.jobs.requirements import extract_requirements
from app.services.jobs.salary import parse_salary_text
from app.services.jobs.text import (
    collapse,
    dedupe_key,
    excerpt,
    normalize_company,
    normalize_title,
)
from app.sources import SOURCE_META, get_source
from app.sources.base import CompanyRef, RawJob
from app.sources.registry import seed_entries

ABSENCE_CLOSE_AFTER = timedelta(hours=12)


async def ensure_sources(session: AsyncSession) -> dict[str, JobSource]:
    """Create the source rows and seed the company registry (idempotent)."""
    existing = {row.key: row for row in (await session.scalars(select(JobSource))).all()}
    for key, meta in SOURCE_META.items():
        if key in existing:
            continue
        row = JobSource(
            key=key,
            display_name=meta["display_name"],
            kind=meta["kind"],
            base_url=meta["base_url"],
            attribution_text=meta["attribution"],
            config={"authoritative": meta["authoritative"]},
        )
        session.add(row)
        existing[key] = row
    await session.flush()

    known = {
        (row.source_id, row.board_token)
        for row in (await session.scalars(select(SourceCompany))).all()
    }
    for entry in seed_entries():
        source_row = existing.get(entry["source_key"])
        if source_row is None:
            continue
        key = (source_row.id, entry["board_token"])
        if key in known:
            continue
        session.add(SourceCompany(
            source_id=source_row.id,
            board_token=entry["board_token"],
            company_name=entry["company_name"],
            company_domain=entry["company_domain"],
            priority=entry["priority"],
        ))
    await session.flush()
    return existing


async def _company_for(session: AsyncSession, name: str, cache: dict[str, Company]) -> Company:
    normalized = normalize_company(name) or normalize_company("Unknown company")
    if normalized in cache:
        return cache[normalized]
    company = await session.scalar(select(Company).where(Company.normalized_name == normalized))
    if company is None:
        company = Company(name=collapse(name) or "Unknown company", normalized_name=normalized)
        try:
            # Boards sync concurrently, so two sessions can race to create the
            # same company. A savepoint keeps that collision from poisoning the
            # whole board transaction.
            async with session.begin_nested():
                session.add(company)
                await session.flush()
        except IntegrityError:
            company = await session.scalar(
                select(Company).where(Company.normalized_name == normalized)
            )
            if company is None:
                raise
    cache[normalized] = company
    return company


def _description_hash(raw: RawJob) -> str:
    return hashlib.sha256((raw.description_text or "").encode("utf-8")).hexdigest()[:32]


def _salary_from_description(raw: RawJob) -> dict:
    """Only fills pay the provider did not state. Never invents a figure."""
    if raw.salary_min is not None or raw.salary_max is not None:
        return {}
    parsed = parse_salary_text(raw.description_text)
    if parsed is None:
        return {}
    return {
        "salary_min": parsed.min,
        "salary_max": parsed.max,
        "salary_currency": parsed.currency,
        "salary_period": parsed.period,
    }


async def _upsert_requirements(session: AsyncSession, job: Job, raw: RawJob,
                               method: str = "heuristic") -> None:
    digest = _description_hash(raw)
    existing = await session.get(JobRequirement, job.id)
    if existing is not None and existing.source_hash == digest:
        return
    req = extract_requirements(raw.title, raw.description_text)
    if existing is None:
        existing = JobRequirement(job_id=job.id, source_hash=digest)
        session.add(existing)
    existing.skills_required = req.skills_required
    existing.skills_preferred = req.skills_preferred
    existing.min_years = req.min_years
    existing.max_years = req.max_years
    existing.degree_level = req.degree_level
    existing.graduation_years = req.graduation_years
    existing.seniority = req.seniority
    existing.extraction_method = method
    existing.source_hash = digest
    existing.extracted_at = datetime.now(timezone.utc)


async def sync_board(session: AsyncSession, source_row: JobSource,
                     sc: SourceCompany) -> dict:
    adapter = get_source(source_row.key)
    if adapter is None:
        sc.last_error = "adapter missing"
        return {"source": source_row.key, "company": sc.company_name, "error": "no adapter"}

    started = datetime.now(timezone.utc)
    try:
        page = await asyncio.wait_for(
            adapter.fetch_board(CompanyRef(sc.board_token, sc.company_name, sc.company_domain)),
            timeout=45,
        )
    except Exception as exc:  # noqa: BLE001 - one bad board must not stop the sync
        sc.last_error = f"{type(exc).__name__}: {exc}"[:300]
        source_row.health = {**(source_row.health or {}),
                             "status": "degraded", "last_error": sc.last_error}
        await session.flush()
        return {"source": source_row.key, "company": sc.company_name, "error": sc.last_error}

    existing_jobs = (await session.scalars(
        select(Job).where(Job.source_company_id == sc.id)
    )).all()
    by_external = {job.external_id: job for job in existing_jobs}
    company_cache: dict[str, Company] = {}

    inserted = updated = 0
    seen_external: set[str] = set()
    now = datetime.now(timezone.utc)
    # A live ATS board response is itself an authoritative "this role exists" signal.
    # Aggregator feeds only prove the aggregator still lists it, so they stay unverified.
    authoritative = bool((source_row.config or {}).get("authoritative"))

    for raw in page.jobs:
        if not raw.external_id or not raw.title or not raw.application_url:
            continue
        # Paginated feeds can repeat an item or two; the unique constraint on
        # (source_id, external_id) would otherwise abort the whole board.
        if raw.external_id in seen_external:
            continue
        seen_external.add(raw.external_id)
        company = await _company_for(session, raw.company_name, company_cache)
        job = by_external.get(raw.external_id)

        if job is None:
            parsed_salary = _salary_from_description(raw)
            job = Job(
                company_id=company.id,
                source_id=source_row.id,
                source_company_id=sc.id,
                external_id=raw.external_id,
                dedupe_key=dedupe_key(raw.company_name, raw.title, raw.location_raw),
                title=raw.title,
                title_normalized=normalize_title(raw.title) or raw.title.lower(),
                description_html=raw.description_html,
                description_text=raw.description_text,
                description_excerpt=excerpt(raw.description_text),
                location_raw=raw.location_raw,
                locations=raw.locations,
                workplace_type=raw.workplace_type,
                employment_type=raw.employment_type,
                experience_min_months=int(raw.__dict__.get("experience_min_months") or 0) or None,
                salary_min=raw.salary_min or parsed_salary.get("salary_min"),
                salary_max=raw.salary_max or parsed_salary.get("salary_max"),
                salary_currency=raw.salary_currency or parsed_salary.get("salary_currency"),
                salary_period=raw.salary_period or parsed_salary.get("salary_period"),
                posted_at=raw.posted_at,
                posted_at_field=raw.posted_at_field,
                source_updated_at=raw.source_updated_at,
                first_seen_at=now,
                last_seen_at=now,
                application_url=raw.application_url,
                source_url=raw.source_url,
                status=(JobStatus.open.value if authoritative else JobStatus.unverified.value),
                status_method="board_api_present" if authoritative else None,
                status_detail=(
                    "Present on the employer's board when last synced" if authoritative else None
                ),
                status_verified_at=now if authoritative else None,
                raw_payload=raw.raw,
            )
            session.add(job)
            await session.flush()
            await _upsert_requirements(session, job, raw)
            inserted += 1
            continue

        # Existing listing: refresh mutable fields, keep our verification state.
        job.title = raw.title
        job.title_normalized = normalize_title(raw.title) or raw.title.lower()
        job.description_html = raw.description_html
        job.description_text = raw.description_text
        job.description_excerpt = excerpt(raw.description_text)
        job.location_raw = raw.location_raw
        job.locations = raw.locations
        job.workplace_type = raw.workplace_type
        job.employment_type = raw.employment_type
        job.salary_min = raw.salary_min
        job.salary_max = raw.salary_max
        job.salary_currency = raw.salary_currency
        job.salary_period = raw.salary_period
        if job.salary_min is None and job.salary_max is None:
            parsed_salary = _salary_from_description(raw)
            if parsed_salary:
                job.salary_min = parsed_salary.get("salary_min")
                job.salary_max = parsed_salary.get("salary_max")
                job.salary_currency = parsed_salary.get("salary_currency")
                job.salary_period = parsed_salary.get("salary_period")
        job.posted_at = raw.posted_at or job.posted_at
        job.posted_at_field = raw.posted_at_field or job.posted_at_field
        job.source_updated_at = raw.source_updated_at
        job.last_seen_at = now
        job.application_url = raw.application_url
        job.raw_payload = raw.raw
        job.dedupe_key = dedupe_key(raw.company_name, raw.title, raw.location_raw)
        if authoritative:
            # Still listed by the employer's own board: open, and fresh enough to skip
            # re-verification until the TTL expires.
            job.status = JobStatus.open.value
            job.status_method = "board_api_present"
            job.status_detail = "Present on the employer's board when last synced"
            job.status_verified_at = now
            job.is_indexed = True
        elif job.status == JobStatus.closed.value:
            # Reappeared in an aggregator feed: it is listed again, but not yet verified.
            job.status = JobStatus.unverified.value
            job.is_indexed = True
        await _upsert_requirements(session, job, raw)
        updated += 1

    # Listings that vanished from the board. A single miss can be pagination
    # noise, so only close after they have been absent for a whole cycle.
    closed = 0
    for external_id, job in by_external.items():
        if external_id in seen_external:
            continue
        last_seen = job.last_seen_at
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        if now - last_seen > ABSENCE_CLOSE_AFTER:
            job.status = JobStatus.closed.value
            job.is_indexed = False
            job.status_method = "board_api_absent"
            job.status_detail = "No longer present on the employer board"
            job.status_verified_at = now
            closed += 1

    sc.last_synced_at = now
    sc.jobs_seen = len(page.jobs)
    sc.last_error = None
    source_row.last_sync_at = now
    source_row.health = {
        "status": "ok",
        "last_error": None,
        "last_duration_ms": int((now - started).total_seconds() * 1000),
        "last_jobs": len(page.jobs),
    }
    await session.flush()
    return {
        "source": source_row.key,
        "company": sc.company_name,
        "fetched": len(page.jobs),
        "inserted": inserted,
        "updated": updated,
        "closed": closed,
    }


async def sync_all(session: AsyncSession, source_keys: list[str] | None = None,
                   company_limit: int | None = None,
                   company_tokens: list[str] | None = None) -> dict:
    sources = await ensure_sources(session)
    # Commit the registry first so each board worker can own its own session.
    await session.commit()

    keys = source_keys or settings.source_keys
    query = select(SourceCompany).where(
        SourceCompany.enabled.is_(True),
        SourceCompany.source_id.in_([sources[k].id for k in keys if k in sources]),
    )
    if company_tokens:
        # Targeted retry: boards are addressed by token so a single failing
        # company can be re-synced without a full registry run.
        query = query.where(SourceCompany.board_token.in_(company_tokens))
    rows = (await session.scalars(
        query.order_by(SourceCompany.priority, SourceCompany.company_name)
    )).all()
    targets = [(row.id, row.company_name) for row in rows]
    if company_limit:
        targets = targets[:company_limit]

    semaphore = asyncio.Semaphore(settings.ingest_concurrency)

    async def _run(source_company_id: uuid.UUID, company_name: str) -> dict:
        async with semaphore:
            # One session per board: AsyncSession is not safe to share between
            # concurrent tasks, and a failure here must not poison the others.
            source_key = "unknown"
            async with SessionLocal() as own:
                try:
                    # Lookups are inside the try so any database error is reported
                    # against the board that caused it instead of anonymously.
                    sc = await own.get(SourceCompany, source_company_id)
                    if sc is None:
                        return {"source": source_key, "company": company_name,
                                "error": "registry row disappeared"}
                    source_row = await own.get(JobSource, sc.source_id)
                    if source_row is None:
                        return {"source": source_key, "company": company_name,
                                "error": "source row disappeared"}
                    source_key = source_row.key
                    result = await sync_board(own, source_row, sc)
                    await own.commit()
                    return result
                except Exception as exc:  # noqa: BLE001
                    await own.rollback()
                    return {"source": source_key, "company": company_name,
                            "error": f"{type(exc).__name__}: {exc}"[:300]}

    results = await asyncio.gather(
        *(_run(company_id, name) for company_id, name in targets), return_exceptions=True
    )

    summary = {
        "boards": len(targets),
        "inserted": 0,
        "updated": 0,
        "closed": 0,
        "errors": [],
        "by_source": {},
    }
    for result in results:
        if isinstance(result, Exception):
            summary["errors"].append(str(result))
            continue
        if "error" in result:
            summary["errors"].append(f"{result['source']}/{result['company']}: {result['error']}")
            continue
        summary["inserted"] += result.get("inserted", 0)
        summary["updated"] += result.get("updated", 0)
        summary["closed"] += result.get("closed", 0)
        bucket = summary["by_source"].setdefault(
            result["source"], {"boards": 0, "fetched": 0, "inserted": 0}
        )
        bucket["boards"] += 1
        bucket["fetched"] += result.get("fetched", 0)
        bucket["inserted"] += result.get("inserted", 0)
    return summary


async def canonicalize_duplicates(session: AsyncSession) -> int:
    """Collapse cross-board duplicates, preferring the official ATS listing."""
    rows = (await session.scalars(
        select(Job).where(Job.canonical_job_id.is_(None), Job.is_indexed.is_(True))
    )).all()
    groups: dict[str, list[Job]] = {}
    for job in rows:
        groups.setdefault(job.dedupe_key, []).append(job)

    collapsed = 0
    source_kind: dict[uuid.UUID, str] = {}
    for job in rows:
        if job.source_id not in source_kind:
            source_row = await session.get(JobSource, job.source_id)
            source_kind[job.source_id] = source_row.kind if source_row else "unknown"

    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda j: (
            0 if source_kind.get(j.source_id) == "ats_board" else 1,
            j.posted_at or datetime(2100, 1, 1, tzinfo=timezone.utc),
            -len(j.description_text or ""),
        ))
        canonical = group[0]
        for duplicate in group[1:]:
            duplicate.canonical_job_id = canonical.id
            duplicate.is_indexed = False
            collapsed += 1
    await session.flush()
    return collapsed


async def backfill_requirements(session: AsyncSession, limit: int | None = None) -> int:
    query = select(Job).outerjoin(JobRequirement, JobRequirement.job_id == Job.id).where(
        JobRequirement.job_id.is_(None)
    )
    if limit:
        query = query.limit(limit)
    jobs = (await session.scalars(query)).all()
    for job in jobs:
        raw = RawJob(
            source_key="backfill",
            external_id=job.external_id,
            title=job.title,
            company_name="",
            application_url=job.application_url,
            description_text=job.description_text,
        )
        await _upsert_requirements(session, job, raw)
    await session.flush()
    return len(jobs)
