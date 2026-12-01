"""Search pipeline: recall -> score -> verify -> rank -> persist."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CandidateProfile,
    Company,
    Job,
    JobRequirement,
    JobSource,
    Match,
    ProfileItem,
    Resume,
    ResumeSkill,
    SearchRun,
)
from app.models.enums import JobStatus
from app.services.jobs.families import ROLE_FAMILIES
from app.services.jobs.locations import location_label
from app.services.jobs.query import apply_hard_filters
from app.services.jobs.rank import (
    CandidateContext,
    ScoreResult,
    score_job,
    sort_key,
)
from app.services.jobs.rank import Requirements as _RankRequirements  # noqa: F401
from app.services.jobs.requirements import Requirements
from app.services.jobs.verify import verify_many
from app.services.skills import extract_skills

MAX_POOL = 600


@dataclass
class SearchOutcome:
    run: SearchRun
    items: list[dict] = field(default_factory=list)
    relaxed: list[str] = field(default_factory=list)
    verification: dict[str, int] = field(default_factory=dict)
    returned_verified: int = 0
    unverified_available: int = 0


def _candidate_context(profile: CandidateProfile | None, skills: list[str],
                       items: list[ProfileItem], filters: dict) -> CandidateContext:
    locations: list[str] = []
    work_modes: list[str] = []
    job_types: list[str] = []
    families: list[str] = []
    experience_months = 0
    graduation_year = None
    degree_level = "unknown"

    if profile is not None:
        locations = list(profile.preferred_locations or [])
        if profile.current_location:
            locations.insert(0, profile.current_location)
        work_modes = list(profile.work_modes or [])
        job_types = list(profile.job_types or [])
        experience_months = profile.total_experience_months or 0
        graduation_year = profile.graduation_year
        degree_level = profile.degree_level or "unknown"

    for loc in filters.get("locations") or []:
        if isinstance(loc, dict):
            label = location_label(loc)
            if label:
                locations.append(label)
    work_modes = list(dict.fromkeys(work_modes + list(filters.get("work_modes") or [])))
    job_types = list(dict.fromkeys(job_types + list(filters.get("job_types") or [])))
    if filters.get("graduation_years"):
        graduation_year = filters["graduation_years"][0]

    families.extend(f for f in filters.get("role_families") or [] if f)
    for role in filters.get("roles") or []:
        haystack = f" {role.lower()} "
        for family, keywords in ROLE_FAMILIES.items():
            if any(keyword in haystack for keyword in keywords):
                families.append(family)
    families = list(dict.fromkeys(families))

    evidence: list[dict] = []
    for item in items:
        if item.kind not in ("experience", "internship", "project"):
            continue
        text = " ".join(
            [item.title or "", item.organization or "", item.description or ""]
            + [str(b.get("text", "")) if isinstance(b, dict) else str(b) for b in (item.bullets or [])]
            + [str(t) for t in (item.technologies or [])]
        )
        item_skills = [hit.canonical for hit in extract_skills(text, limit=20)]
        evidence.append({
            "title": item.title,
            "organization": item.organization,
            "kind": item.kind,
            "skills": item_skills,
        })

    return CandidateContext(
        skills={s for s in skills if s},
        experience_months=experience_months,
        graduation_year=graduation_year,
        degree_level=degree_level,
        locations=locations,
        work_modes=work_modes,
        job_types=job_types,
        role_families=families,
        evidence=evidence,
    )


def _base_query():
    return (
        select(Job, Company, JobSource)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(
            Job.is_indexed.is_(True),
            Job.status != JobStatus.closed.value,
            Job.canonical_job_id.is_(None),
        )
    )


def _apply_soft_recall(query, filters: dict, candidate_skills: set[str]):
    roles = [r for r in (filters.get("roles") or []) if r]
    skills = [s for s in (filters.get("skills_required") or []) +
              (filters.get("skills_preferred") or []) if s]

    clauses = []
    for role in roles:
        for word in role.split():
            if len(word) < 4:
                continue
            clauses.append(Job.title.ilike(f"%{word}%"))
            clauses.append(Job.description_text.ilike(f"%{word}%"))
    for skill in skills:
        clauses.append(Job.description_text.ilike(f"%{skill}%"))

    if clauses:
        query = query.where(or_(*clauses))
    return query


async def _load_candidate(session: AsyncSession, user_id: uuid.UUID, filters: dict):
    profile = await session.get(CandidateProfile, user_id)
    resume = await session.scalar(
        select(Resume).where(
            Resume.user_id == user_id, Resume.deleted_at.is_(None),
            Resume.parse_status == "parsed",
        ).order_by(Resume.is_primary.desc(), Resume.created_at.desc())
    )
    skills: list[str] = []
    items: list[ProfileItem] = []
    if resume is not None:
        skill_rows = (await session.scalars(
            select(ResumeSkill).where(ResumeSkill.resume_id == resume.id)
        )).all()
        skills = [row.canonical_name for row in skill_rows]
        items = list((await session.scalars(
            select(ProfileItem).where(ProfileItem.resume_id == resume.id)
            .order_by(ProfileItem.sort_order)
        )).all())
    return resume, _candidate_context(profile, skills, items, filters)


async def _requirements_map(session: AsyncSession, job_ids: list[uuid.UUID]) -> dict:
    if not job_ids:
        return {}
    rows = (await session.scalars(
        select(JobRequirement).where(JobRequirement.job_id.in_(job_ids))
    )).all()
    result: dict[uuid.UUID, Requirements] = {}
    for row in rows:
        result[row.job_id] = Requirements(
            skills_required=list(row.skills_required or []),
            skills_preferred=list(row.skills_preferred or []),
            min_years=row.min_years,
            max_years=row.max_years,
            degree_level=row.degree_level or "unknown",
            graduation_years=list(row.graduation_years or []),
            seniority=row.seniority,
            extraction_method=row.extraction_method,
        )
    return result


async def search_jobs(session: AsyncSession, user_id: uuid.UUID, filters: dict,
                      *, conversation_id: uuid.UUID | None = None,
                      limit: int = 20, verify_top: int = 24) -> SearchOutcome:
    started = time.perf_counter()
    resume, candidate = await _load_candidate(session, user_id, filters)

    strict = apply_hard_filters(_base_query(), filters)
    strict = _apply_soft_recall(strict, filters, candidate.skills)
    rows = list((await session.execute(strict.limit(MAX_POOL))).all())

    relaxed: list[str] = []
    # Recall in stages, but only to rescue an *empty* result set. A small honest
    # result (three real Bengaluru internships, say) is better than a broadened
    # list that ignores what the candidate asked for. A city is widened to its
    # country - never to the whole world - and every widening step is reported.
    relaxed_filters = dict(filters)
    city_locations = [
        loc for loc in (filters.get("locations") or [])
        if isinstance(loc, dict) and loc.get("city")
    ]
    country_fallback = [
        {"country": loc["country"]}
        for loc in city_locations
        if loc.get("country")
    ]
    attempts = [
        # Only a city can be widened; a country-only filter has nothing narrower
        # to relax, and reporting it would be a lie.
        ("city", country_fallback
         if country_fallback and len(country_fallback) == len(city_locations)
         else None),
        ("role_keywords", filters.get("roles") or filters.get("skills_required")),
    ]
    for name, replacement in attempts:
        if rows or not replacement:
            continue
        relaxed.append(name)
        if name == "role_keywords":
            relaxed_filters["roles"] = []
            relaxed_filters["skills_required"] = []
            relaxed_filters["skills_preferred"] = []
        else:
            relaxed_filters["locations"] = replacement
        broad = apply_hard_filters(_base_query(), relaxed_filters)
        broad = _apply_soft_recall(broad, relaxed_filters, candidate.skills)
        rows = list((await session.execute(broad.limit(MAX_POOL))).all())

    # Group by job id (a job appears once, but be defensive).
    seen_ids: set[uuid.UUID] = set()
    unique_rows = []
    for job, company, source in rows:
        if job.id in seen_ids:
            continue
        seen_ids.add(job.id)
        unique_rows.append((job, company, source))

    reqs = await _requirements_map(session, [job.id for job, _, _ in unique_rows])

    scored: list[tuple[Job, Company, JobSource, ScoreResult]] = []
    best_by_dedupe: dict[str, tuple[Job, Company, JobSource, ScoreResult]] = {}
    for job, company, source in unique_rows:
        req = reqs.get(job.id) or Requirements()
        result = score_job(
            title=job.title,
            location=job.location_raw or "",
            workplace_type=job.workplace_type,
            employment_type=job.employment_type,
            description=job.description_text,
            requirements=req,
            candidate=candidate,
            is_verified=job.status == JobStatus.open.value,
            posted_at=job.posted_at,
        )
        candidate_tuple = (job, company, source, result)
        key = job.dedupe_key or str(job.id)
        current = best_by_dedupe.get(key)
        if current is None or result.score > current[3].score:
            best_by_dedupe[key] = candidate_tuple

    scored = list(best_by_dedupe.values())
    scored.sort(key=lambda item: sort_key(item[3].score, item[0].status, item[0].posted_at))

    # Verify the most promising candidates (bounded concurrency, cheap for
    # board-level adapters, authoritative for Greenhouse detail checks).
    to_verify = [item[0] for item in scored[: max(verify_top, limit)]]
    verification_counts: dict[str, int] = {"open": 0, "closed": 0, "unverified": 0, "skipped": 0}
    if to_verify:
        verification_counts = await verify_many(session, to_verify)

    verified: list[tuple] = []
    unverified: list[tuple] = []
    for item in scored:
        job = item[0]
        if job.status == JobStatus.closed.value:
            continue
        if job.status == JobStatus.open.value:
            verified.append(item)
        else:
            unverified.append(item)

    selected = (verified + unverified)[:limit]
    returned_verified = sum(1 for item in selected if item[0].status == JobStatus.open.value)
    unverified_available = len(unverified)

    shortfall = None
    # A message about "0 confirmed open" is noise when there is nothing at all to
    # show; the reply layer explains an empty result directly instead.
    if len(verified) < limit and selected:
        shortfall = (
            f"Only {len(verified)} matching role(s) could be confirmed open. "
            f"{unverified_available} additional listing(s) could not be verified and are "
            f"shown separately below."
            if unverified_available
            else f"Only {len(verified)} matching role(s) passed verification."
        )

    source_status = []
    for source_row in (await session.scalars(select(JobSource))).all():
        count = await session.scalar(
            select(func.count()).select_from(Job).where(
                Job.source_id == source_row.id, Job.is_indexed.is_(True)
            )
        )
        source_status.append({
            "key": source_row.key,
            "name": source_row.display_name,
            "status": (source_row.health or {}).get("status", "unknown"),
            "jobs": int(count or 0),
            "last_sync_at": source_row.last_sync_at.isoformat() if source_row.last_sync_at else None,
        })

    duration_ms = int((time.perf_counter() - started) * 1000)
    run = SearchRun(
        user_id=user_id,
        conversation_id=conversation_id,
        filters_snapshot=filters,
        candidate_count=len(unique_rows),
        verified_count=len(verified),
        unverified_count=unverified_available,
        returned_count=len(selected),
        source_status=source_status,
        shortfall_reason=shortfall,
        duration_ms=duration_ms,
    )
    session.add(run)
    await session.flush()

    items: list[dict] = []
    for rank, (job, company, source, result) in enumerate(selected, start=1):
        session.add(Match(
            search_run_id=run.id,
            user_id=user_id,
            job_id=job.id,
            score=result.score,
            subscores=result.subscores,
            eligibility=result.eligibility,
            score_cap_applied=result.cap_applied,
            cap_reason=result.cap_reason,
            matching_skills=result.matching_skills,
            missing_skills=result.missing_skills,
            relevant_experience=result.relevant_experience,
            concerns=result.concerns,
            explanation=result.explanation,
            rank=rank,
        ))
        items.append({
            "job": job,
            "company": company,
            "source": source,
            "match": result,
        })

    await session.commit()

    outcome = SearchOutcome(
        run=run,
        items=items,
        relaxed=relaxed,
        verification=verification_counts,
        returned_verified=returned_verified,
        unverified_available=unverified_available,
    )
    return outcome


async def jobs_for_ids(session: AsyncSession, job_ids: list[uuid.UUID]) -> list[tuple]:
    if not job_ids:
        return []
    return list((await session.execute(
        select(Job, Company, JobSource)
        .join(Company, Company.id == Job.company_id)
        .join(JobSource, JobSource.id == Job.source_id)
        .where(Job.id.in_(job_ids))
    )).all())


async def latest_match(session: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID):
    return await session.scalar(
        select(Match).where(Match.user_id == user_id, Match.job_id == job_id)
        .order_by(Match.created_at.desc()).limit(1)
    )
