"""Resume tailoring: plan, explicit approval, regenerate, preview and download."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_csrf
from app.core.db import get_session
from app.core.errors import Conflict, NotFound
from app.core.ratelimit import client_key, enforce
from app.core.storage import blob_store
from app.models import Resume, User
from app.models.enums import TailoringStatus
from app.schemas.tailoring import (
    TailoringApprovalIn,
    TailoringCreateIn,
    TailoringEditOut,
    TailoringEditStatusIn,
    TailoringOut,
)
from app.services.tailoring import (
    build_plan_for,
    delete_tailoring,
    find_reusable,
    generate_outputs,
    list_tailorings,
    load_tailoring,
    preview_key,
    regenerate_outputs,
    serialize_tailoring,
    set_edit_status,
    tailoring_download,
)
from app.services.tailoring.service import download_filename

router = APIRouter(prefix="/tailorings", tags=["tailoring"])


@router.get("", response_model=list[TailoringOut])
async def list_all(user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session)) -> list[dict]:
    return await list_tailorings(session, user)


@router.post("", response_model=TailoringOut, status_code=201)
async def create(payload: TailoringCreateIn, request: Request, user: User = Depends(current_user),
                 _: None = Depends(require_csrf),
                 session: AsyncSession = Depends(get_session)) -> dict:
    enforce(client_key(request, "tailoring-plan"), limit=30, window_seconds=3600)
    existing = await find_reusable(session, user, payload.resume_id, payload.job_id)
    if existing is not None and not payload.force:
        if existing.status == TailoringStatus.generating.value:
            raise Conflict(
                "A tailoring for this job is already being generated.",
                code="tailoring_in_progress",
            )
        return await serialize_tailoring(session, existing)

    tailoring = await build_plan_for(
        session, user, resume_id=payload.resume_id, job_id=payload.job_id,
        parent_id=existing.id if payload.force and existing else None,
    )
    if payload.approved:
        tailoring = await generate_outputs(
            session, user, tailoring.id, approved=payload.approved,
        )
    return await serialize_tailoring(session, tailoring)


@router.get("/{tailoring_id}", response_model=TailoringOut)
async def read(tailoring_id: uuid.UUID, user: User = Depends(current_user),
               session: AsyncSession = Depends(get_session)) -> dict:
    tailoring = await load_tailoring(session, user, tailoring_id)
    return await serialize_tailoring(session, tailoring)


@router.post("/{tailoring_id}/generate", response_model=TailoringOut)
async def generate(tailoring_id: uuid.UUID, payload: TailoringApprovalIn, request: Request,
                   user: User = Depends(current_user),
                   _: None = Depends(require_csrf),
                   session: AsyncSession = Depends(get_session)) -> dict:
    enforce(client_key(request, "tailoring-generate"), limit=60, window_seconds=3600)
    tailoring = await generate_outputs(
        session, user, tailoring_id, approved=payload.approved,
    )
    return await serialize_tailoring(session, tailoring)


@router.post("/{tailoring_id}/regenerate", response_model=TailoringOut)
async def regenerate(tailoring_id: uuid.UUID, user: User = Depends(current_user),
                     _: None = Depends(require_csrf),
                     session: AsyncSession = Depends(get_session)) -> dict:
    tailoring = await regenerate_outputs(session, user, tailoring_id)
    return await serialize_tailoring(session, tailoring)


@router.patch("/{tailoring_id}/edits/{edit_id}", response_model=TailoringEditOut)
async def update_edit(tailoring_id: uuid.UUID, edit_id: uuid.UUID,
                      payload: TailoringEditStatusIn, user: User = Depends(current_user),
                      _: None = Depends(require_csrf),
                      session: AsyncSession = Depends(get_session)) -> dict:
    edit = await set_edit_status(
        session, user, tailoring_id, edit_id, payload.status,
    )
    return {
        "id": edit.id,
        "block_id": (edit.block_ref or {}).get("block_id"),
        "kind": (edit.block_ref or {}).get("kind"),
        "edit_type": edit.edit_type,
        "before_text": edit.before_text,
        "after_text": edit.after_text,
        "rationale": (edit.evidence or {}).get("rationale"),
        "job_keyword": (edit.evidence or {}).get("job_keyword"),
        "source": (edit.evidence or {}).get("source", "deterministic"),
        "status": edit.status,
        "blocked_reason": edit.blocked_reason,
        "applied": edit.applied,
    }


@router.get("/{tailoring_id}/preview/{page}")
async def preview(tailoring_id: uuid.UUID, page: int, user: User = Depends(current_user),
                  session: AsyncSession = Depends(get_session)) -> Response:
    tailoring = await load_tailoring(session, user, tailoring_id)
    key = preview_key(tailoring, page)
    if key is None or not blob_store.exists(key):
        raise NotFound("No preview is available for that page.", code="preview_not_found")
    return Response(
        content=blob_store.read(key), media_type="image/png",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/{tailoring_id}/download")
async def download(tailoring_id: uuid.UUID,
                   fmt: str = Query("pdf", alias="format", pattern="^(pdf|docx)$"),
                   user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session)) -> FileResponse:
    tailoring = await load_tailoring(session, user, tailoring_id)
    key, media_type, extension = tailoring_download(tailoring, fmt)
    if not blob_store.exists(key):
        raise NotFound("The generated file is no longer stored.", code="file_missing")
    resume = await session.get(Resume, tailoring.resume_id)
    return FileResponse(
        blob_store.local_path(key), media_type=media_type,
        filename=download_filename(tailoring, resume, extension),
    )


@router.delete("/{tailoring_id}", status_code=204)
async def remove(tailoring_id: uuid.UUID, user: User = Depends(current_user),
                 _: None = Depends(require_csrf),
                 session: AsyncSession = Depends(get_session)) -> Response:
    await delete_tailoring(session, user, tailoring_id)
    return Response(status_code=204)
