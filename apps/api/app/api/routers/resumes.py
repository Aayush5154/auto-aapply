"""Resume upload, document model, profile items and skills."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete as sql_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_csrf
from app.api.serializers import preview_key, resume_detail, resume_payload
from app.core.config import settings
from app.core.db import get_session
from app.core.errors import ApiError, NotFound
from app.core.storage import blob_store
from app.models import ProfileItem, Resume, ResumeDocument, ResumeSkill, User
from app.models.enums import ProfileItemKind
from app.schemas.common import OkResponse
from app.schemas.profile import ProfileItemOut, ProfileItemUpdate, SkillCreate, SkillOut
from app.schemas.resume import (
    DocumentOut,
    ParsePreviewOut,
    ResumeDetail,
    ResumeOut,
    ResumeRenameIn,
)
from app.services.resume.parser import (
    ResumeError,
    UnreadableDocument,
    UnsupportedFormat,
    ingest_resume,
)
from app.services.skills import canonicalize, category_of

router = APIRouter(prefix="/resumes", tags=["resumes"])

CHUNK = 1024 * 1024


async def _owned_resume(session: AsyncSession, user: User, resume_id: uuid.UUID) -> Resume:
    resume = await session.scalar(
        select(Resume).where(
            Resume.id == resume_id, Resume.user_id == user.id, Resume.deleted_at.is_(None),
        )
    )
    if resume is None:
        raise NotFound("Resume not found.", code="resume_not_found")
    return resume


async def _owned_item(session: AsyncSession, user: User, item_id: uuid.UUID) -> ProfileItem:
    item = await session.scalar(
        select(ProfileItem).where(ProfileItem.id == item_id, ProfileItem.user_id == user.id)
    )
    if item is None:
        raise NotFound("Profile item not found.", code="profile_item_not_found")
    return item


def _normalize_bullets(bullets: Any) -> list[dict]:
    if not bullets:
        return []
    normalized: list[dict] = []
    for bullet in bullets:
        if isinstance(bullet, str):
            text = bullet.strip()
            if text:
                normalized.append({"text": text})
        elif isinstance(bullet, dict):
            text = str(bullet.get("text") or "").strip()
            if text:
                normalized.append({**bullet, "text": text})
        if len(normalized) >= 30:
            break
    return normalized


async def _read_upload(upload: UploadFile) -> bytes:
    limit = settings.max_upload_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ApiError(
                f"Files must be under {settings.max_upload_mb} MB.",
                code="resume_too_large", status_code=413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("", response_model=ParsePreviewOut, status_code=201)
async def upload_resume(
    file: UploadFile = File(...),
    display_name: str | None = Form(default=None),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    _: None = Depends(require_csrf),
) -> ParsePreviewOut:
    data = await _read_upload(file)
    try:
        outcome = await ingest_resume(
            session, user_id=user.id, filename=file.filename or "resume",
            data=data, mime_type=file.content_type or "",
        )
    except UnsupportedFormat as exc:
        raise ApiError(str(exc), code=exc.code, status_code=415) from exc
    except UnreadableDocument as exc:
        raise ApiError(str(exc), code=exc.code, status_code=422) from exc
    except ResumeError as exc:
        raise ApiError(str(exc), code=exc.code, status_code=400) from exc
    except Exception as exc:  # noqa: BLE001
        raise ApiError(
            "The document could not be read. It may be corrupted or password-protected.",
            code="resume_unreadable", status_code=422, details={"reason": type(exc).__name__},
        ) from exc

    if display_name and not outcome.duplicate:
        outcome.resume.display_name = display_name[:200]
        await session.commit()

    resume = outcome.resume
    detail = resume_detail(resume, outcome.document)
    return ParsePreviewOut(
        resume=resume_payload(resume),
        duplicate=outcome.duplicate,
        items_extracted=len(outcome.profile.items),
        skills_extracted=len(outcome.profile.skills),
        warnings=detail.warnings,
        fidelity_class=resume.fidelity_class,
    )


@router.get("", response_model=list[ResumeOut])
async def list_resumes(user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)) -> list[ResumeOut]:
    rows = (await session.scalars(
        select(Resume).where(Resume.user_id == user.id, Resume.deleted_at.is_(None))
        .order_by(Resume.is_primary.desc(), Resume.created_at.desc())
    )).all()
    return [resume_payload(row) for row in rows]


@router.get("/{resume_id}", response_model=ResumeDetail)
async def get_resume(resume_id: uuid.UUID, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session)) -> ResumeDetail:
    resume = await _owned_resume(session, user, resume_id)
    document = await session.get(ResumeDocument, resume.id)
    return resume_detail(resume, document)


@router.get("/{resume_id}/document", response_model=DocumentOut)
async def get_document(resume_id: uuid.UUID, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)) -> DocumentOut:
    resume = await _owned_resume(session, user, resume_id)
    document = await session.get(ResumeDocument, resume.id)
    if document is None:
        raise NotFound("This resume has no layout model yet.", code="document_not_found")
    return DocumentOut(
        resume_id=resume.id,
        blueprint_version=document.blueprint_version,
        page_geometry=document.page_geometry,
        style_tokens=document.style_tokens,
        fidelity_report=document.fidelity_report,
        blocks=document.blocks or [],
    )


@router.get("/{resume_id}/preview/{page}")
async def get_preview(resume_id: uuid.UUID, page: int, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> Response:
    resume = await _owned_resume(session, user, resume_id)
    document = await session.get(ResumeDocument, resume.id)
    if document is None:
        raise NotFound("No preview available.", code="preview_not_found")
    key = preview_key(document, page)
    if key is None or not blob_store.exists(key):
        raise NotFound("No preview available for that page.", code="preview_not_found")
    return Response(
        content=blob_store.read(key), media_type="image/png",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/{resume_id}/download")
async def download_original(resume_id: uuid.UUID, user: User = Depends(current_user),
                            session: AsyncSession = Depends(get_session)) -> FileResponse:
    resume = await _owned_resume(session, user, resume_id)
    if not blob_store.exists(resume.storage_key):
        raise NotFound("The original file is no longer stored.", code="file_missing")
    return FileResponse(
        blob_store.local_path(resume.storage_key),
        media_type=resume.mime_type,
        filename=resume.original_filename,
    )


@router.patch("/{resume_id}", response_model=ResumeOut)
async def rename_resume(resume_id: uuid.UUID, payload: ResumeRenameIn,
                        user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session),
                        _: None = Depends(require_csrf)) -> ResumeOut:
    resume = await _owned_resume(session, user, resume_id)
    resume.display_name = payload.display_name
    await session.commit()
    return resume_payload(resume)


@router.post("/{resume_id}/primary", response_model=ResumeOut)
async def set_primary(resume_id: uuid.UUID, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session),
                      _: None = Depends(require_csrf)) -> ResumeOut:
    resume = await _owned_resume(session, user, resume_id)
    others = (await session.scalars(
        select(Resume).where(Resume.user_id == user.id, Resume.id != resume.id)
    )).all()
    for other in others:
        other.is_primary = False
    resume.is_primary = True
    await session.commit()
    return resume_payload(resume)


@router.delete("/{resume_id}", response_model=OkResponse)
async def delete_resume(resume_id: uuid.UUID, user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session),
                        _: None = Depends(require_csrf)) -> OkResponse:
    resume = await _owned_resume(session, user, resume_id)
    resume.deleted_at = datetime.now(timezone.utc)
    resume.is_primary = False
    await session.commit()

    replacement = await session.scalar(
        select(Resume).where(
            Resume.user_id == user.id, Resume.deleted_at.is_(None), Resume.id != resume.id,
        ).order_by(Resume.created_at.desc())
    )
    if replacement is not None:
        replacement.is_primary = True
        await session.commit()
    return OkResponse()


@router.get("/{resume_id}/items", response_model=list[ProfileItemOut])
async def list_items(resume_id: uuid.UUID, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session)) -> list[ProfileItemOut]:
    resume = await _owned_resume(session, user, resume_id)
    rows = (await session.scalars(
        select(ProfileItem).where(ProfileItem.resume_id == resume.id)
        .order_by(ProfileItem.sort_order)
    )).all()
    return [ProfileItemOut.model_validate(row) for row in rows]


@router.post("/{resume_id}/items", response_model=ProfileItemOut, status_code=201)
async def create_item(resume_id: uuid.UUID, payload: dict[str, Any],
                      user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session),
                      _: None = Depends(require_csrf)) -> ProfileItemOut:
    resume = await _owned_resume(session, user, resume_id)
    kind = str(payload.get("kind") or "experience")
    if kind not in {k.value for k in ProfileItemKind}:
        raise ApiError("Unknown item kind.", code="invalid_item_kind", status_code=422)
    max_order = await session.scalar(
        select(ProfileItem.sort_order).where(ProfileItem.resume_id == resume.id)
        .order_by(ProfileItem.sort_order.desc()).limit(1)
    )
    item = ProfileItem(
        resume_id=resume.id, user_id=user.id, kind=kind,
        title=(payload.get("title") or None),
        organization=(payload.get("organization") or None),
        location=(payload.get("location") or None),
        bullets=_normalize_bullets(payload.get("bullets")),
        technologies=list(payload.get("technologies") or []),
        description=payload.get("description") or None,
        sort_order=(max_order or 0) + 1,
        is_user_edited=True,
        confidence=1.0,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return ProfileItemOut.model_validate(item)


@router.patch("/{resume_id}/items/{item_id}", response_model=ProfileItemOut)
async def update_item(resume_id: uuid.UUID, item_id: uuid.UUID, payload: ProfileItemUpdate,
                      user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session),
                      _: None = Depends(require_csrf)) -> ProfileItemOut:
    resume = await _owned_resume(session, user, resume_id)
    item = await _owned_item(session, user, item_id)
    if item.resume_id != resume.id:
        raise NotFound("Profile item not found.", code="profile_item_not_found")

    data = payload.model_dump(exclude_unset=True)
    if "bullets" in data:
        data["bullets"] = _normalize_bullets(data["bullets"])
    for key, value in data.items():
        setattr(item, key, value)
    item.is_user_edited = True
    item.confidence = 1.0
    await session.commit()
    return ProfileItemOut.model_validate(item)


@router.delete("/{resume_id}/items/{item_id}", response_model=OkResponse)
async def delete_item(resume_id: uuid.UUID, item_id: uuid.UUID,
                      user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session),
                      _: None = Depends(require_csrf)) -> OkResponse:
    resume = await _owned_resume(session, user, resume_id)
    item = await _owned_item(session, user, item_id)
    if item.resume_id != resume.id:
        raise NotFound("Profile item not found.", code="profile_item_not_found")
    await session.delete(item)
    await session.commit()
    return OkResponse()


@router.get("/{resume_id}/skills", response_model=list[SkillOut])
async def list_skills(resume_id: uuid.UUID, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> list[SkillOut]:
    resume = await _owned_resume(session, user, resume_id)
    rows = (await session.scalars(
        select(ResumeSkill).where(ResumeSkill.resume_id == resume.id)
        .order_by(ResumeSkill.sort_order)
    )).all()
    return [
        SkillOut(id=row.id, raw_name=row.raw_name, canonical_name=row.canonical_name,
                 category=row.category, source=row.source)
        for row in rows
    ]


@router.post("/{resume_id}/skills", response_model=SkillOut, status_code=201)
async def add_skill(resume_id: uuid.UUID, payload: SkillCreate,
                    user: User = Depends(current_user),
                    session: AsyncSession = Depends(get_session),
                    _: None = Depends(require_csrf)) -> SkillOut:
    resume = await _owned_resume(session, user, resume_id)
    canonical = canonicalize(payload.name) or payload.name.strip()[:120]
    existing = await session.scalar(
        select(ResumeSkill).where(
            ResumeSkill.resume_id == resume.id, ResumeSkill.canonical_name == canonical,
        )
    )
    if existing is not None:
        return SkillOut(id=existing.id, raw_name=existing.raw_name,
                        canonical_name=existing.canonical_name,
                        category=existing.category, source=existing.source)

    count = await session.scalar(
        select(ResumeSkill.sort_order).where(ResumeSkill.resume_id == resume.id)
        .order_by(ResumeSkill.sort_order.desc()).limit(1)
    )
    skill = ResumeSkill(
        resume_id=resume.id, user_id=user.id, raw_name=payload.name.strip()[:120],
        canonical_name=canonical, category=category_of(canonical).value,
        source="user", sort_order=(count or 0) + 1,
    )
    session.add(skill)
    await session.commit()
    await session.refresh(skill)
    return SkillOut(id=skill.id, raw_name=skill.raw_name,
                    canonical_name=skill.canonical_name, category=skill.category,
                    source=skill.source)


@router.delete("/{resume_id}/skills/{skill_id}", response_model=OkResponse)
async def delete_skill(resume_id: uuid.UUID, skill_id: uuid.UUID,
                       user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session),
                       _: None = Depends(require_csrf)) -> OkResponse:
    resume = await _owned_resume(session, user, resume_id)
    await session.execute(
        sql_delete(ResumeSkill).where(
            ResumeSkill.id == skill_id, ResumeSkill.resume_id == resume.id,
            ResumeSkill.user_id == user.id,
        )
    )
    await session.commit()
    return OkResponse()
