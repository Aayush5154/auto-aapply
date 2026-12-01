"""Health, capabilities and account data export."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.core.config import settings
from app.core.db import get_session
from app.models import (
    CandidateProfile,
    Conversation,
    Match,
    Message,
    ProfileItem,
    Resume,
    ResumeSkill,
    SavedJob,
    TailoredResume,
    User,
)
from app.schemas.profile import CandidateProfileOut
from app.schemas.resume import ResumeOut
from app.services.llm import available_providers, build_chain

router = APIRouter(tags=["meta"])


@router.get("/health")
async def health(session: AsyncSession = Depends(get_session)) -> dict:
    database = "ok"
    try:
        await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        database = "unavailable"
    chain = build_chain()
    return {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "llm": {
            "provider": chain[0].name if chain else "none",
            "fallbacks": [provider.name for provider in chain[1:]],
            "configured": bool(chain),
            "available": available_providers(),
        },
        "time": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/meta/capabilities")
async def capabilities() -> dict:
    return {
        "product": settings.app_name,
        "phase": 1,
        "features": {
            "resume_upload": True,
            "resume_parsing": True,
            "job_discovery": True,
            "resume_tailoring": True,
        },
        "scope": {
            "automatic_applications": False,
            "email_sending": False,
            "form_submission": False,
            "portal_account_creation": False,
            "captcha_bypass": False,
        },
        "job_states": ["open", "unverified", "closed"],
        "disclaimer": (
            "Listings come from public provider APIs. Verification means the provider "
            "currently reports the role as open; it is not a guarantee about the employer."
        ),
    }


@router.get("/me/export")
async def export_account(user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> dict:
    profile = await session.get(CandidateProfile, user.id)
    resumes = (await session.scalars(
        select(Resume).where(Resume.user_id == user.id, Resume.deleted_at.is_(None))
    )).all()
    items = (await session.scalars(
        select(ProfileItem).where(ProfileItem.user_id == user.id)
    )).all()
    skills = (await session.scalars(
        select(ResumeSkill).where(ResumeSkill.user_id == user.id)
    )).all()
    conversations = (await session.scalars(
        select(Conversation).where(Conversation.user_id == user.id)
    )).all()
    messages = (await session.scalars(
        select(Message).where(Message.user_id == user.id).order_by(Message.created_at)
    )).all()
    saved = (await session.scalars(
        select(SavedJob).where(SavedJob.user_id == user.id)
    )).all()
    matches = (await session.scalars(
        select(Match).where(Match.user_id == user.id)
    )).all()
    tailorings = (await session.scalars(
        select(TailoredResume).where(TailoredResume.user_id == user.id)
        .order_by(TailoredResume.created_at)
    )).all()

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "account": {"id": str(user.id), "email": user.email, "full_name": user.full_name,
                    "created_at": user.created_at.isoformat() if user.created_at else None},
        "profile": CandidateProfileOut.model_validate(profile).model_dump(mode="json")
        if profile else None,
        "resumes": [ResumeOut.model_validate(resume).model_dump(mode="json")
                    for resume in resumes],
        "profile_items": [
            {
                "kind": item.kind, "title": item.title, "organization": item.organization,
                "start_date": item.start_date.isoformat() if item.start_date else None,
                "end_date": item.end_date.isoformat() if item.end_date else None,
                "bullets": item.bullets, "technologies": item.technologies,
            }
            for item in items
        ],
        "skills": [{"name": skill.canonical_name, "category": skill.category}
                   for skill in skills],
        "conversations": [
            {"id": str(conversation.id), "title": conversation.title,
             "created_at": conversation.created_at.isoformat()}
            for conversation in conversations
        ],
        "messages": [
            {"role": message.role, "content": message.content,
             "created_at": message.created_at.isoformat()}
            for message in messages
        ],
        "saved_jobs": [
            {"job_id": str(row.job_id), "note": row.note,
             "created_at": row.created_at.isoformat()}
            for row in saved
        ],
        "matches": [
            {"job_id": str(row.job_id), "score": row.score, "eligibility": row.eligibility}
            for row in matches
        ],
        "tailorings": [
            {
                "id": str(row.id),
                "resume_id": str(row.resume_id),
                "job_id": str(row.job_id),
                "status": row.status,
                "strategy": row.strategy,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "generated_at": row.generated_at.isoformat() if row.generated_at else None,
            }
            for row in tailorings
        ],
    }
