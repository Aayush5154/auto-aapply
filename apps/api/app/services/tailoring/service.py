"""Tailoring orchestration: plan -> explicit approval -> patch -> preview -> export."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, Conflict, Forbidden, NotFound
from app.core.storage import blob_store
from app.models import (
    Company,
    Job,
    JobRequirement,
    JobSource,
    ProfileItem,
    Resume,
    ResumeDocument,
    ResumeSkill,
    TailoredResume,
    TailoringEdit,
    User,
)
from app.models.enums import (
    EditStatus,
    FidelityClass,
    SourceFormat,
    TailoringStatus,
    TailoringStrategy,
)
from app.services.jobs.text import slugify
from app.services.resume import pdf as pdf_reader
from app.services.skills import canonicalize, extract_skills
from app.services.tailoring.docx_apply import apply_docx_edits
from app.services.tailoring.errors import TailoringError, TailoringIntegrityError
from app.services.tailoring.export import docx_to_pdf
from app.services.tailoring.ledger import FactLedger, is_editable_block
from app.services.tailoring.llm_plan import propose_with_llm
from app.services.tailoring.pdf_apply import apply_pdf_edits
from app.services.tailoring.plan import (
    PlanResult,
    blocks_map,
    deterministic_candidates,
    gaps_for,
    merge_plans,
)
from app.services.tailoring.rebuild import rebuild_docx, rebuild_pdf

log = logging.getLogger(__name__)

API_PREFIX = "/api/v1"
SUMMARY_LIMIT = 60


@dataclass
class TailoringContext:
    resume: Resume
    document: ResumeDocument
    job: Job
    company: Company
    source: JobSource
    requirement: JobRequirement | None
    blocks: list[dict]
    ledger: FactLedger
    jd_skills: set[str]
    jd_text: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _owned_tailoring(
    session: AsyncSession, user: User, tailoring_id: uuid.UUID
) -> TailoredResume:
    row = await session.scalar(
        select(TailoredResume).where(
            TailoredResume.id == tailoring_id, TailoredResume.user_id == user.id,
        )
    )
    if row is None:
        raise NotFound("Tailoring job not found.", code="tailoring_not_found")
    return row


async def load_tailoring(
    session: AsyncSession, user: User, tailoring_id: uuid.UUID
) -> TailoredResume:
    return await _owned_tailoring(session, user, tailoring_id)


async def load_context(
    session: AsyncSession, user: User, resume_id: uuid.UUID, job_id: uuid.UUID
) -> TailoringContext:
    resume = await session.scalar(
        select(Resume).where(
            Resume.id == resume_id, Resume.user_id == user.id, Resume.deleted_at.is_(None),
        )
    )
    if resume is None:
        raise NotFound("Resume not found.", code="resume_not_found")
    document = await session.get(ResumeDocument, resume.id)
    if document is None or not document.blocks:
        raise ApiError(
            "This resume has not been parsed into an editable document yet.",
            code="resume_not_ready", status_code=409,
        )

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

    skills = (await session.scalars(
        select(ResumeSkill.canonical_name).where(ResumeSkill.resume_id == resume.id)
    )).all()
    items = (await session.scalars(
        select(ProfileItem).where(ProfileItem.resume_id == resume.id)
    )).all()

    blocks = list(document.blocks or [])
    ledger = FactLedger.build(
        [str(block.get("text") or "") for block in blocks],
        skills,
        profile_items=items,
    )

    jd_skills: set[str] = set()
    if requirement is not None:
        for value in list(requirement.skills_required or []) + list(
            requirement.skills_preferred or []
        ):
            canonical = canonicalize(str(value)) or str(value).strip()
            if canonical:
                jd_skills.add(canonical)
    if len(jd_skills) < 8:
        for hit in extract_skills(job.description_text or "")[:30]:
            jd_skills.add(hit.canonical)
    jd_text = "\n".join(
        part for part in (job.title, job.description_text or "") if part
    )[:12000]

    return TailoringContext(
        resume=resume, document=document, job=job, company=company, source=source,
        requirement=requirement, blocks=blocks, ledger=ledger, jd_skills=jd_skills,
        jd_text=jd_text,
    )


def pick_strategy(ctx: TailoringContext) -> str:
    if ctx.resume.source_format == SourceFormat.docx.value:
        return TailoringStrategy.docx_surgical.value
    if ctx.resume.fidelity_class == FidelityClass.low.value:
        return TailoringStrategy.pdf_rebuild.value
    if not any(is_editable_block(block) for block in ctx.blocks):
        return TailoringStrategy.pdf_rebuild.value
    return TailoringStrategy.pdf_patch.value


def _limits(ctx: TailoringContext, strategy: str) -> list[str]:
    common = [
        "Only sections that already exist are rewritten — no new bullets, sections or claims.",
        "Every number, date, employer, institution, degree and skill is checked against "
        "the original document before it is written.",
        "Your original file is never modified.",
    ]
    if strategy == TailoringStrategy.docx_surgical.value:
        return common + [
            "Fonts, colours, tables, headers, footers, numbering and images are preserved "
            "byte-for-byte.",
        ]
    if strategy == TailoringStrategy.pdf_patch.value:
        return common + [
            "Only the edited text boxes are touched; everything else stays pixel-identical.",
            "Rewritten text may shrink up to 8% to fit its original box; edits that still do "
            "not fit are refused and reported.",
            "The original embedded font is not always reusable, so a compatible base font is "
            "used inside edited boxes (reported below).",
        ]
    return common + [
        "This PDF has no reliable text layer, so the resume is rebuilt from extracted layout "
        "settings. The design will be close but not identical.",
        "The DOCX download is the fully editable output.",
    ]


async def find_reusable(
    session: AsyncSession, user: User, resume_id: uuid.UUID, job_id: uuid.UUID
) -> TailoredResume | None:
    return await session.scalar(
        select(TailoredResume).where(
            TailoredResume.user_id == user.id,
            TailoredResume.resume_id == resume_id,
            TailoredResume.job_id == job_id,
            TailoredResume.status.in_([
                TailoringStatus.pending_approval.value,
                TailoringStatus.generating.value,
                TailoringStatus.ready.value,
            ]),
        ).order_by(TailoredResume.created_at.desc()).limit(1)
    )


def _plan_result(
    ctx: TailoringContext, deterministic, llm_proposals, llm_notes, llm_meta
) -> PlanResult:
    return merge_plans(
        deterministic=deterministic,
        llm_proposals=llm_proposals,
        blocks_by_id=blocks_map(ctx.blocks),
        ledger=ctx.ledger,
        notes=llm_notes,
        gaps=gaps_for(ctx.ledger, ctx.jd_skills),
        llm_meta=llm_meta,
    )


async def create_plan(
    session: AsyncSession,
    user: User,
    *,
    resume_id: uuid.UUID,
    job_id: uuid.UUID,
    parent_id: uuid.UUID | None = None,
) -> TailoredResume:
    ctx = await load_context(session, user, resume_id, job_id)
    strategy = pick_strategy(ctx)

    deterministic = deterministic_candidates(ctx.blocks, ctx.jd_skills)
    llm_proposals, llm_notes, llm_meta = await propose_with_llm(
        job_title=ctx.job.title,
        company=ctx.company.name,
        jd_text=ctx.jd_text,
        jd_skills=ctx.jd_skills,
        blocks=ctx.blocks,
        already_edited={proposal.block_id for proposal in deterministic},
    )
    plan = _plan_result(ctx, deterministic, llm_proposals, llm_notes, llm_meta)

    notes = list(plan.notes)
    if not llm_meta.get("used"):
        notes.append(
            "Deterministic improvements only: skill ordering, canonical spelling and filler "
            "removal. Enable an LLM provider for sentence-level rewriting."
        )

    tailoring = TailoredResume(
        user_id=user.id,
        resume_id=ctx.resume.id,
        job_id=ctx.job.id,
        status=TailoringStatus.pending_approval.value,
        strategy=strategy,
        edit_plan={
            "source": plan.source,
            "notes": notes[:12],
            "gaps": plan.gaps[:30],
            "limits": _limits(ctx, strategy),
        },
        accuracy_report={
            "checked": len(plan.proposals) + len(plan.blocked),
            "proposed": len(plan.proposals),
            "blocked": len(plan.blocked),
            "rejected": 0,
            "rules": [
                "no new numbers",
                "no changed dates",
                "no unsupported skills",
                "no new employers or institutions",
                "no claim-strength escalation",
                "no contact rewrites",
                "layout length budget",
            ],
        },
        fidelity_report={
            "strategy": strategy,
            "warnings": list(ctx.document.fidelity_report.get("warnings") or []),
            "previews": [],
        },
        changes_summary={
            "proposed": len(plan.proposals),
            "blocked": len(plan.blocked),
            "accepted": len(plan.proposals),
            "rejected": 0,
            "applied": 0,
        },
        model_meta=plan.model_meta or {},
        parent_id=parent_id,
    )
    session.add(tailoring)
    await session.flush()

    for proposal in plan.proposals:
        block = next(
            (item for item in ctx.blocks if str(item.get("id")) == proposal.block_id), {},
        )
        session.add(TailoringEdit(
            tailored_resume_id=tailoring.id,
            block_ref={"block_id": proposal.block_id, "kind": block.get("kind")},
            edit_type=proposal.edit_type,
            before_text=proposal.before,
            after_text=proposal.after,
            evidence={
                "rationale": proposal.rationale,
                "job_keyword": proposal.job_keyword,
                "source": proposal.source,
            },
            status=EditStatus.accepted.value,
            applied=False,
        ))
    for blocked in plan.blocked:
        session.add(TailoringEdit(
            tailored_resume_id=tailoring.id,
            block_ref={"block_id": blocked.block_id},
            edit_type=blocked.edit_type,
            before_text=blocked.before,
            after_text=blocked.after,
            evidence={"violations": [blocked.reason]},
            status=EditStatus.blocked.value,
            blocked_reason=blocked.reason,
            applied=False,
        ))

    await session.commit()
    await session.refresh(tailoring)
    log.info(
        "tailoring %s planned for resume %s / job %s: %s proposed, %s blocked, strategy=%s",
        tailoring.id, ctx.resume.id, ctx.job.id, len(plan.proposals), len(plan.blocked),
        strategy,
    )
    return tailoring


async def _edits_for(session: AsyncSession, tailoring_id: uuid.UUID) -> list[TailoringEdit]:
    return list((await session.scalars(
        select(TailoringEdit).where(TailoringEdit.tailored_resume_id == tailoring_id)
        .order_by(TailoringEdit.status, TailoringEdit.id)
    )).all())


def _edit_payload(edit: TailoringEdit) -> dict:
    return {
        "block_id": str((edit.block_ref or {}).get("block_id") or ""),
        "before": edit.before_text,
        "after": edit.after_text,
        "edit_type": edit.edit_type,
    }


def _preview_keys_prefix(tailoring: TailoredResume) -> str:
    return (
        f"resumes/{tailoring.user_id}/{tailoring.resume_id}/tailored/{tailoring.id}/preview"
    )


def _store_previews(tailoring: TailoredResume, pdf_bytes: bytes) -> list[str]:
    keys: list[str] = []
    try:
        images = pdf_reader.render_previews(pdf_bytes)
    except Exception as exc:  # previews never fail a tailoring run
        log.warning("tailored preview rendering failed for %s: %s", tailoring.id, exc)
        return keys
    prefix = _preview_keys_prefix(tailoring)
    for index, image in enumerate(images, start=1):
        key = f"{prefix}/p{index}.png"
        blob_store.write(key, image)
        keys.append(key)
    return keys


def _original_previews(document: ResumeDocument) -> list[str]:
    return list((document.fidelity_report or {}).get("previews") or [])


async def _run_generation(
    session: AsyncSession, user: User, tailoring: TailoredResume
) -> TailoredResume:
    ctx = await load_context(session, user, tailoring.resume_id, tailoring.job_id)
    edits = await _edits_for(session, tailoring.id)
    accepted = [edit for edit in edits if edit.status == EditStatus.accepted.value]

    tailoring.status = TailoringStatus.generating.value
    tailoring.approved_at = tailoring.approved_at or _now()
    model_meta = dict(tailoring.model_meta or {})
    model_meta.pop("error", None)
    tailor_id = tailoring.id
    await session.commit()

    report: dict[str, Any] = {}
    output_docx: str | None = None
    output_pdf: str | None = None
    previews: list[str] = []
    baseline = f"resumes/{tailoring.user_id}/{tailoring.resume_id}/tailored/{tailor_id}"

    try:
        if not accepted:
            original = blob_store.read(ctx.resume.storage_key)
            if ctx.resume.source_format == SourceFormat.docx.value:
                output_docx = f"{baseline}/tailored.docx"
                blob_store.write(output_docx, original)
            else:
                output_pdf = f"{baseline}/tailored.pdf"
                blob_store.write(output_pdf, original)
                previews = _store_previews(tailoring, original)
            report = {
                "strategy": tailoring.strategy,
                "applied": [],
                "failed": [],
                "note": "No safe content changes were available; your original was copied "
                        "unchanged.",
            }
        elif tailoring.strategy == TailoringStrategy.docx_surgical.value:
            original = blob_store.read(ctx.resume.storage_key)
            patched, report = await asyncio.to_thread(
                apply_docx_edits, original, [_edit_payload(edit) for edit in accepted],
            )
            output_docx = f"{baseline}/tailored.docx"
            blob_store.write(output_docx, patched)
            pdf_bytes, pdf_report = await asyncio.to_thread(docx_to_pdf, patched)
            report["pdf_export"] = pdf_report
            if pdf_bytes:
                output_pdf = f"{baseline}/tailored.pdf"
                blob_store.write(output_pdf, pdf_bytes)
                previews = _store_previews(tailoring, pdf_bytes)
        elif tailoring.strategy == TailoringStrategy.pdf_patch.value:
            original = blob_store.read(ctx.resume.storage_key)
            patched, report = await asyncio.to_thread(
                apply_pdf_edits, original, [_edit_payload(edit) for edit in accepted],
                blocks_map(ctx.blocks),
            )
            output_pdf = f"{baseline}/tailored.pdf"
            blob_store.write(output_pdf, patched)
            previews = _store_previews(tailoring, patched)
        else:
            docx_bytes, report = await asyncio.to_thread(
                rebuild_docx, ctx.blocks, ctx.document.style_tokens or {},
            )
            output_docx = f"{baseline}/tailored.docx"
            blob_store.write(output_docx, docx_bytes)
            pdf_bytes = await asyncio.to_thread(
                rebuild_pdf, ctx.blocks, ctx.document.style_tokens or {},
            )
            report["pdf_export"] = {"available": bool(pdf_bytes)}
            if pdf_bytes:
                output_pdf = f"{baseline}/tailored.pdf"
                blob_store.write(output_pdf, pdf_bytes)
                previews = _store_previews(tailoring, pdf_bytes)

        applied_ids = set(report.get("applied") or [])
        failed = {str(item.get("block_id")): str(item.get("reason") or "") for item in
                  report.get("failed") or []}
        for edit in edits:
            if edit.status != EditStatus.accepted.value:
                continue
            block_id = str((edit.block_ref or {}).get("block_id") or "")
            if block_id in applied_ids:
                edit.applied = True
            elif block_id in failed:
                edit.status = EditStatus.blocked.value
                edit.blocked_reason = failed[block_id] or "This edit could not be applied."
                edit.applied = False

        applied_edits = [edit for edit in edits if edit.applied]
        rejected = sum(1 for edit in edits if edit.status == EditStatus.rejected.value)
        blocked = sum(1 for edit in edits if edit.status == EditStatus.blocked.value)
        tailoring.accuracy_report = {
            **(tailoring.accuracy_report or {}),
            "proposed": sum(1 for edit in edits if edit.status != EditStatus.blocked.value),
            "applied": len(applied_edits),
            "blocked": blocked,
            "rejected": rejected,
        }
        fidelity = dict(tailoring.fidelity_report or {})
        fidelity.update({
            "strategy": tailoring.strategy,
            "previews": previews,
            "warnings": fidelity.get("warnings") or [],
            "patch": report,
        })
        tailoring.fidelity_report = fidelity
        tailoring.output_docx_key = output_docx
        tailoring.output_pdf_key = output_pdf
        tailoring.changes_summary = {
            "proposed": len(edits),
            "accepted": len(accepted),
            "applied": len(applied_edits),
            "blocked": blocked,
            "rejected": rejected,
            "characters_before": sum(len(edit.before_text) for edit in applied_edits),
            "characters_after": sum(len(edit.after_text) for edit in applied_edits),
        }
        tailoring.status = TailoringStatus.ready.value
        tailoring.generated_at = _now()
        model_meta["dirty"] = False
        tailoring.model_meta = model_meta
        await session.commit()
        await session.refresh(tailoring)
        return tailoring
    except TailoringError as exc:
        tailoring.status = TailoringStatus.failed.value
        model_meta["error"] = str(exc)
        tailoring.model_meta = model_meta
        await session.commit()
        raise ApiError(
            str(exc), code=exc.code, status_code=422,
            details={"tailoring_id": str(tailor_id), **exc.details},
        ) from exc
    except Exception as exc:  # noqa: BLE001 - never leave a stuck "generating" row
        log.exception("tailoring generation failed for %s", tailor_id)
        tailoring.status = TailoringStatus.failed.value
        model_meta["error"] = "Generation failed; the original document was not modified."
        tailoring.model_meta = model_meta
        await session.commit()
        raise ApiError(
            "The tailored file could not be generated. Your original is unchanged.",
            code="tailoring_failed", status_code=500,
            details={"tailoring_id": str(tailor_id), "type": type(exc).__name__},
        ) from exc


async def generate_outputs(
    session: AsyncSession, user: User, tailoring_id: uuid.UUID, *, approved: bool
) -> TailoredResume:
    if approved is not True:
        raise Forbidden(
            "Tailoring only runs after you explicitly approve it.",
            code="approval_required",
        )
    tailoring = await _owned_tailoring(session, user, tailoring_id)
    if tailoring.status == TailoringStatus.generating.value:
        raise Conflict("This resume is already being generated.", code="tailoring_in_progress")
    return await _run_generation(session, user, tailoring)


async def regenerate_outputs(
    session: AsyncSession, user: User, tailoring_id: uuid.UUID
) -> TailoredResume:
    tailoring = await _owned_tailoring(session, user, tailoring_id)
    if tailoring.approved_at is None:
        raise Forbidden(
            "Approve this tailoring before regenerating the file.", code="approval_required",
        )
    if tailoring.status == TailoringStatus.generating.value:
        raise Conflict("This resume is already being generated.", code="tailoring_in_progress")
    return await _run_generation(session, user, tailoring)


async def set_edit_status(
    session: AsyncSession, user: User, tailoring_id: uuid.UUID, edit_id: uuid.UUID,
    status: str,
) -> TailoringEdit:
    if status not in (EditStatus.accepted.value, EditStatus.rejected.value):
        raise ApiError("Edits can only be accepted or rejected.", code="invalid_edit_status",
                       status_code=422)
    tailoring = await _owned_tailoring(session, user, tailoring_id)
    if tailoring.status == TailoringStatus.generating.value:
        raise Conflict(
            "Wait for the current file to finish generating before changing edits.",
            code="tailoring_in_progress",
        )
    edit = await session.scalar(
        select(TailoringEdit).where(
            TailoringEdit.id == edit_id, TailoringEdit.tailored_resume_id == tailoring.id,
        )
    )
    if edit is None:
        raise NotFound("Edit not found.", code="tailoring_edit_not_found")
    if edit.status == EditStatus.blocked.value:
        raise Conflict(
            "Blocked edits cannot be accepted — they would add something you have not done.",
            code="edit_blocked",
        )
    edit.status = status
    edit.applied = False
    if tailoring.status == TailoringStatus.ready.value:
        meta = dict(tailoring.model_meta or {})
        meta["dirty"] = True
        tailoring.model_meta = meta
        tailoring.status = TailoringStatus.pending_approval.value
        tailoring.generated_at = None
    await session.commit()
    await session.refresh(edit)
    return edit


async def serialize_tailoring(
    session: AsyncSession, tailoring: TailoredResume, *, include_edits: bool = True
) -> dict[str, Any]:
    resume = await session.get(Resume, tailoring.resume_id)
    row = (await session.execute(
        select(Job, Company).join(Company, Company.id == Job.company_id)
        .where(Job.id == tailoring.job_id)
    )).first()
    job, company = row if row is not None else (None, None)
    document = await session.get(ResumeDocument, tailoring.resume_id)
    edits = await _edits_for(session, tailoring.id) if include_edits else []

    fidelity = dict(tailoring.fidelity_report or {})
    preview_keys_list = list(fidelity.get("previews") or [])
    original_keys = _original_previews(document) if document is not None else []

    payload: dict[str, Any] = {
        "id": tailoring.id,
        "status": tailoring.status,
        "strategy": tailoring.strategy,
        "created_at": tailoring.created_at,
        "updated_at": tailoring.updated_at,
        "approved_at": tailoring.approved_at,
        "generated_at": tailoring.generated_at,
        "parent_id": tailoring.parent_id,
        "resume": {
            "id": resume.id if resume else tailoring.resume_id,
            "display_name": resume.display_name if resume else "Resume",
            "source_format": resume.source_format if resume else "",
            "fidelity_class": resume.fidelity_class if resume else "",
            "preview_urls": [
                f"{API_PREFIX}/resumes/{tailoring.resume_id}/preview/{index}"
                for index in range(1, len(original_keys) + 1)
            ],
            "document_url": f"{API_PREFIX}/resumes/{tailoring.resume_id}/document",
        },
        "job": {
            "id": job.id if job else tailoring.job_id,
            "title": job.title if job else "Job",
            "company": company.name if company else "",
            "apply_url": job.application_url if job else None,
            "status": job.status if job else None,
        },
        "edit_plan": tailoring.edit_plan or {},
        "accuracy_report": tailoring.accuracy_report or {},
        "fidelity_report": fidelity,
        "changes_summary": tailoring.changes_summary or {},
        "model_meta": tailoring.model_meta or {},
        "dirty": bool((tailoring.model_meta or {}).get("dirty")),
        "preview_urls": [
            f"{API_PREFIX}/tailorings/{tailoring.id}/preview/{index}"
            for index in range(1, len(preview_keys_list) + 1)
        ],
        "downloads": {
            "docx": bool(tailoring.output_docx_key),
            "pdf": bool(tailoring.output_pdf_key),
        },
        "edits": [
            {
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
            for edit in edits
        ],
    }
    return payload


async def list_tailorings(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    rows = (await session.scalars(
        select(TailoredResume).where(TailoredResume.user_id == user.id)
        .order_by(TailoredResume.created_at.desc()).limit(SUMMARY_LIMIT)
    )).all()
    result: list[dict[str, Any]] = []
    for tailoring in rows:
        payload = await serialize_tailoring(session, tailoring, include_edits=False)
        payload["status"] = tailoring.status
        payload["changes_summary"] = tailoring.changes_summary or {}
        result.append(payload)
    return result


def preview_key(tailoring: TailoredResume, page: int) -> str | None:
    keys = list((tailoring.fidelity_report or {}).get("previews") or [])
    if 1 <= page <= len(keys):
        return keys[page - 1]
    return None


def tailoring_download(
    tailoring: TailoredResume, fmt: str
) -> tuple[str, str, str]:
    if fmt == "docx":
        if not tailoring.output_docx_key:
            raise NotFound(
                "A DOCX download is not available for this tailoring.",
                code="download_unavailable",
            )
        media = (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        return tailoring.output_docx_key, media, "docx"
    if fmt == "pdf":
        if not tailoring.output_pdf_key:
            raise NotFound(
                "A PDF download is not available for this tailoring.",
                code="download_unavailable",
            )
        return tailoring.output_pdf_key, "application/pdf", "pdf"
    raise ApiError("Choose format=pdf or format=docx.", code="invalid_download_format",
                   status_code=422)


async def delete_tailoring(
    session: AsyncSession, user: User, tailoring_id: uuid.UUID
) -> None:
    tailoring = await _owned_tailoring(session, user, tailoring_id)
    prefix = f"resumes/{tailoring.user_id}/{tailoring.resume_id}/tailored/{tailoring.id}"
    blob_store.delete_prefix(prefix)
    await session.delete(tailoring)
    await session.commit()


def download_filename(tailoring: TailoredResume, resume: Resume | None, fmt: str) -> str:
    stem = slugify(resume.display_name if resume else "resume")
    return f"{stem}-tailored-{str(tailoring.id)[:8]}.{fmt}"


__all__ = [
    "API_PREFIX", "TailoringContext", "TailoringError", "TailoringIntegrityError",
    "build_plan_for", "create_plan", "delete_tailoring", "download_filename",
    "find_reusable", "generate_outputs", "list_tailorings", "load_context",
    "load_tailoring",
    "preview_key", "regenerate_outputs", "serialize_tailoring", "set_edit_status",
    "tailoring_download",
]

# Compatibility alias used by __init__.
build_plan_for = create_plan
