"""Candidate profile editing."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_csrf
from app.core.db import get_session
from app.models import CandidateProfile, ProfileItem, Resume, ResumeSkill, User
from app.schemas.profile import (
    CandidateProfileOut,
    CandidateProfileUpdate,
    ProfileItemOut,
    SkillOut,
)

router = APIRouter(prefix="/profile", tags=["profile"])


async def _profile_for(session: AsyncSession, user_id: uuid.UUID) -> CandidateProfile:
    profile = await session.get(CandidateProfile, user_id)
    if profile is None:
        profile = CandidateProfile(user_id=user_id)
        session.add(profile)
        await session.commit()
        await session.refresh(profile)
    return profile


@router.get("", response_model=CandidateProfileOut)
async def get_profile(user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> CandidateProfileOut:
    return CandidateProfileOut.model_validate(await _profile_for(session, user.id))


@router.patch("", response_model=CandidateProfileOut)
async def update_profile(payload: CandidateProfileUpdate,
                         user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session),
                         _: None = Depends(require_csrf)) -> CandidateProfileOut:
    profile = await _profile_for(session, user.id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, key, value)
    await session.commit()
    return CandidateProfileOut.model_validate(profile)


@router.get("/overview")
async def profile_overview(user: User = Depends(current_user),
                           session: AsyncSession = Depends(get_session)) -> dict:
    profile = await _profile_for(session, user.id)
    resume = await session.scalar(
        select(Resume).where(Resume.user_id == user.id, Resume.deleted_at.is_(None))
        .order_by(Resume.is_primary.desc(), Resume.created_at.desc())
    )
    items: list[ProfileItemOut] = []
    skills: list[SkillOut] = []
    warnings: list[str] = []
    if resume is not None:
        rows = (await session.scalars(
            select(ProfileItem).where(ProfileItem.resume_id == resume.id)
            .order_by(ProfileItem.sort_order)
        )).all()
        items = [ProfileItemOut.model_validate(row) for row in rows]
        skill_rows = (await session.scalars(
            select(ResumeSkill).where(ResumeSkill.resume_id == resume.id)
            .order_by(ResumeSkill.sort_order)
        )).all()
        skills = [
            SkillOut(id=row.id, raw_name=row.raw_name, canonical_name=row.canonical_name,
                     category=row.category, source=row.source)
            for row in skill_rows
        ]

    completeness = 0
    checks = [
        bool(profile.headline), bool(profile.graduation_year), bool(profile.degree_level
                                                                   and profile.degree_level != "unknown"),
        bool(items), bool(skills), bool(profile.current_location), bool(profile.job_types),
    ]
    completeness = int(sum(checks) / len(checks) * 100)

    return {
        "profile": CandidateProfileOut.model_validate(profile),
        "resume": {
            "id": str(resume.id), "display_name": resume.display_name,
            "fidelity_class": resume.fidelity_class, "source_format": resume.source_format,
        } if resume is not None else None,
        "items": [item.model_dump(mode="json") for item in items],
        "skills": [skill.model_dump(mode="json") for skill in skills],
        "warnings": warnings,
        "completeness": completeness,
    }
