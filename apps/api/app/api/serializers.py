"""ORM -> API payload helpers, kept in one place so every endpoint agrees."""

from __future__ import annotations

import uuid
from typing import Any

from app.models import Company, Job, JobRequirement, JobSource, Match, Resume, ResumeDocument
from app.schemas.job import JobOut, MatchOut
from app.schemas.resume import ResumeDetail, ResumeOut

API_PREFIX = "/api/v1"


def source_brief(source: JobSource) -> dict[str, Any]:
    return {
        "key": source.key,
        "name": source.display_name,
        "attribution": source.attribution_text,
        "authoritative": source.kind == "ats_board",
    }


def salary_payload(job: Job) -> dict[str, Any] | None:
    if job.salary_min is None and job.salary_max is None:
        return None
    return {
        "min": float(job.salary_min) if job.salary_min is not None else None,
        "max": float(job.salary_max) if job.salary_max is not None else None,
        "currency": job.salary_currency,
        "period": job.salary_period,
        "source": "provider_payload",
    }


def requirements_payload(requirement: JobRequirement | None) -> dict[str, Any] | None:
    if requirement is None:
        return None
    return {
        "skills_required": list(requirement.skills_required or []),
        "skills_preferred": list(requirement.skills_preferred or []),
        "min_years": requirement.min_years,
        "max_years": requirement.max_years,
        "degree_level": requirement.degree_level,
        "graduation_years": list(requirement.graduation_years or []),
        "seniority": requirement.seniority,
        "extraction_method": requirement.extraction_method,
    }


def match_payload(result: Any) -> MatchOut:  # noqa: ANN401 - ScoreResult
    return MatchOut(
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
        rank=0,
    )


def job_payload(
    job: Job,
    company: Company,
    source: JobSource,
    *,
    match: Match | None = None,
    saved: bool = False,
    detail: bool = False,
    requirement: JobRequirement | None = None,
) -> JobOut:
    return JobOut(
        id=job.id,
        title=job.title,
        company={"id": company.id, "name": company.name, "domain": company.domain,
                 "logo_url": company.logo_url},
        source=source_brief(source),
        location=job.location_raw,
        workplace_type=job.workplace_type,
        employment_type=job.employment_type,
        status=job.status,
        posted_at=job.posted_at,
        first_seen_at=job.first_seen_at,
        last_verified_at=job.status_verified_at,
        verification_method=job.status_method,
        salary=salary_payload(job),
        apply_url=job.application_url,
        source_url=job.source_url,
        description_excerpt=job.description_excerpt or "",
        description_html=job.description_html if detail else None,
        description_text=job.description_text if detail else None,
        requirements=requirements_payload(requirement) if detail else None,
        match=MatchOut.model_validate(match) if match is not None else None,
        saved=saved,
    )


def resume_payload(resume: Resume) -> ResumeOut:
    return ResumeOut.model_validate(resume)


def resume_detail(resume: Resume, document: ResumeDocument | None) -> ResumeDetail:
    report = (document.fidelity_report if document else None) or {}
    previews = list(report.get("previews") or [])
    return ResumeDetail(
        **ResumeOut.model_validate(resume).model_dump(),
        fidelity_report=report,
        style_tokens=(document.style_tokens if document else None) or {},
        page_geometry=(document.page_geometry if document else None) or {},
        block_count=len(document.blocks or []) if document else 0,
        preview_urls=[f"{API_PREFIX}/resumes/{resume.id}/preview/{index}"
                      for index, _ in enumerate(previews, start=1)],
        warnings=list(report.get("warnings") or []),
    )


def preview_key(document: ResumeDocument, page: int) -> str | None:
    report = (document.fidelity_report if document else None) or {}
    previews = list(report.get("previews") or [])
    if 1 <= page <= len(previews):
        return previews[page - 1]
    return None


def as_uuid(value: str | uuid.UUID) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
