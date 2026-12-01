"""Upload -> layout model -> profile facts -> persisted resume."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.storage import blob_store
from app.models import (
    CandidateProfile,
    ProfileItem,
    Resume,
    ResumeDocument,
    ResumeSkill,
)
from app.models.enums import FidelityClass, ParseStatus, SourceFormat
from app.services.resume import docx as docx_reader
from app.services.resume import pdf as pdf_reader
from app.services.resume.blocks import DocumentLayout
from app.services.resume.profile import ParsedProfile, build_profile

log = logging.getLogger(__name__)

MAX_PAGES = 12


class ResumeError(Exception):
    code = "resume_error"


class UnsupportedFormat(ResumeError):
    code = "resume_unsupported_format"


class UnreadableDocument(ResumeError):
    code = "resume_unreadable"


@dataclass
class ParseOutcome:
    resume: Resume
    document: ResumeDocument
    profile: ParsedProfile
    layout: DocumentLayout
    previews: list[str] = field(default_factory=list)
    duplicate: bool = False


def detect_format(filename: str, data: bytes) -> str:
    if data[:5] == b"%PDF-":
        return SourceFormat.pdf.value
    if data[:4] == b"PK\x03\x04":
        # A DOCX is a zip; reject other zips by looking for the document part.
        if b"word/document.xml" in data[:4000] or b"word/document.xml" in data:
            return SourceFormat.docx.value
        raise UnsupportedFormat("This .zip is not a Word document.")
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix == "pdf":
        raise UnreadableDocument("The file has a .pdf name but is not a valid PDF.")
    if suffix in ("docx",):
        raise UnreadableDocument("The file has a .docx name but is not a valid DOCX.")
    if suffix == "doc":
        raise UnsupportedFormat(
            "Legacy .doc files are not supported. Save the document as .docx or PDF and "
            "upload it again."
        )
    raise UnsupportedFormat("Upload a PDF or DOCX resume.")


def _fidelity(layout: DocumentLayout, source_format: str) -> tuple[str, dict]:
    report: dict = {
        "warnings": list(layout.warnings),
        "columns": layout.columns,
        "has_tables": layout.has_tables,
        "has_images": layout.has_images,
        "scanned_pages": layout.scanned_pages,
        "text_chars": layout.text_chars,
        "source_format": source_format,
    }
    if source_format == SourceFormat.pdf.value:
        if layout.text_chars < 200:
            report["reason"] = (
                "Almost no selectable text was found - this looks like a scanned or "
                "image-only PDF. In-place editing is not reliable."
            )
            return FidelityClass.low.value, report
        if layout.scanned_pages or layout.columns > 1:
            report["reason"] = (
                "Layout-preserving edits are supported, but some pages have no text layer "
                "or use multiple columns."
            )
            return FidelityClass.medium.value, report
        return FidelityClass.high.value, report

    if layout.has_tables or layout.has_images:
        report["reason"] = (
            "DOCX text is edited at run level, so fonts and styles survive. Tables and "
            "images are preserved as-is."
        )
        return FidelityClass.medium.value, report
    return FidelityClass.high.value, report


def _suggest_display_name(filename: str, profile: ParsedProfile) -> str:
    stem = re.sub(r"\.[^.]+$", "", filename or "Resume")
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    if profile.name:
        return f"{profile.name} - {stem}"[:200] if stem else profile.name[:200]
    return (stem or "Resume")[:200]


async def _parse_bytes(data: bytes, source_format: str) -> tuple[DocumentLayout, ParsedProfile]:
    def work() -> tuple[DocumentLayout, ParsedProfile]:
        if source_format == SourceFormat.pdf.value:
            layout = pdf_reader.read_pdf(data)
        else:
            layout = docx_reader.read_docx(data)
        if len(layout.pages) > MAX_PAGES:
            raise UnreadableDocument(f"Resumes over {MAX_PAGES} pages are not supported.")
        profile = build_profile(layout)
        return layout, profile

    return await asyncio.to_thread(work)


async def _render_previews(data: bytes, source_format: str, resume_id: uuid.UUID) -> list[str]:
    if source_format != SourceFormat.pdf.value:
        return []

    def render() -> list[bytes]:
        return pdf_reader.render_previews(data)

    try:
        images = await asyncio.to_thread(render)
    except Exception as exc:  # previews are a nicety, never a hard failure
        log.warning("preview rendering failed for %s: %s", resume_id, exc)
        return []

    keys: list[str] = []
    for index, image in enumerate(images, start=1):
        key = f"resumes/{resume_id}/preview/p{index}.png"
        blob_store.write(key, image)
        keys.append(key)
    return keys


def _profile_items(resume: Resume, profile: ParsedProfile) -> list[ProfileItem]:
    return [
        ProfileItem(
            resume_id=resume.id,
            user_id=resume.user_id,
            kind=item.kind,
            title=item.title,
            organization=item.organization,
            location=item.location,
            start_date=item.start_date,
            end_date=item.end_date,
            is_current=item.is_current,
            bullets=item.bullets,
            technologies=item.technologies,
            url=item.url,
            description=item.description,
            sort_order=item.sort_order,
            source_ref=item.source_ref,
            confidence=item.confidence,
        )
        for item in profile.items
    ]


def _resume_skills(resume: Resume, profile: ParsedProfile) -> list[ResumeSkill]:
    return [
        ResumeSkill(
            resume_id=resume.id,
            user_id=resume.user_id,
            raw_name=skill.raw[:120],
            canonical_name=skill.canonical[:120],
            category=skill.category,
            evidence_ref=skill.source_ref,
            sort_order=index,
        )
        for index, skill in enumerate(profile.skills)
    ]


async def _sync_candidate_profile(session: AsyncSession, user_id: uuid.UUID,
                                  profile: ParsedProfile) -> None:
    candidate = await session.get(CandidateProfile, user_id)
    if candidate is None:
        candidate = CandidateProfile(user_id=user_id)
        session.add(candidate)
        await session.flush()

    # Only fill blanks. Parsed data must never overwrite what the user typed.
    if not candidate.headline and profile.headline:
        candidate.headline = profile.headline[:200]
    if not candidate.summary and profile.summary:
        candidate.summary = profile.summary
    if not candidate.graduation_year and profile.graduation_year:
        candidate.graduation_year = profile.graduation_year
    if (not candidate.degree_level or candidate.degree_level == "unknown") \
            and profile.degree_level != "unknown":
        candidate.degree_level = profile.degree_level
    if not candidate.field_of_study and profile.field_of_study:
        candidate.field_of_study = profile.field_of_study[:200]
    if not candidate.institution and profile.institution:
        candidate.institution = profile.institution[:240]
    if not candidate.phone and profile.phone:
        candidate.phone = profile.phone[:40]
    if profile.links:
        candidate.links = {**profile.links, **(candidate.links or {})}
    if not candidate.total_experience_months and profile.experience_months:
        candidate.total_experience_months = profile.experience_months


async def ingest_resume(
    session: AsyncSession, *, user_id: uuid.UUID, filename: str, data: bytes,
    mime_type: str = "",
) -> ParseOutcome:
    if not data:
        raise UnreadableDocument("The uploaded file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ResumeError(f"Files must be under {settings.max_upload_mb} MB.")

    digest = hashlib.sha256(data).hexdigest()
    existing = await session.scalar(
        select(Resume).where(
            Resume.user_id == user_id, Resume.sha256 == digest, Resume.deleted_at.is_(None),
        )
    )
    if existing is not None:
        document = await session.get(ResumeDocument, existing.id)
        report = (document.fidelity_report if document else None) or {}
        layout = DocumentLayout(blocks=[], pages=[], warnings=report.get("warnings", []))
        log.info("resume %s already uploaded (sha match), reusing", existing.id)
        return ParseOutcome(
            resume=existing,
            document=document,  # type: ignore[arg-type]
            profile=ParsedProfile(),
            layout=layout,
            previews=list(report.get("previews") or []),
            duplicate=True,
        )

    source_format = detect_format(filename, data)
    layout, profile = await _parse_bytes(data, source_format)

    resume_id = uuid.uuid4()
    extension = "pdf" if source_format == SourceFormat.pdf.value else "docx"
    storage_key = f"resumes/{user_id}/{resume_id}/original.{extension}"
    blob_store.write(storage_key, data)

    is_first = not await session.scalar(
        select(Resume.id).where(Resume.user_id == user_id, Resume.deleted_at.is_(None)).limit(1)
    )
    fidelity, report = _fidelity(layout, source_format)
    previews = await _render_previews(data, source_format, resume_id)
    if previews:
        report["previews"] = previews

    resume = Resume(
        id=resume_id,
        user_id=user_id,
        display_name=_suggest_display_name(filename, profile),
        original_filename=filename[:260],
        storage_key=storage_key,
        mime_type=mime_type or (
            "application/pdf" if source_format == SourceFormat.pdf.value
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        size_bytes=len(data),
        sha256=digest,
        source_format=source_format,
        page_count=max(len(layout.pages), 1),
        parse_status=ParseStatus.parsed.value,
        fidelity_class=fidelity,
        is_primary=is_first,
    )
    session.add(resume)

    document = ResumeDocument(
        resume_id=resume_id,
        page_geometry={
            "pages": [
                {"index": page.index, "width": page.width, "height": page.height}
                for page in layout.pages
            ],
            "units": "pt",
        },
        style_tokens=layout.style_tokens(),
        blocks=[block.as_dict() for block in layout.blocks],
        fidelity_report=report,
        extracted_text=layout.text[:200_000],
    )
    session.add(document)

    # ProfileItem / ResumeSkill carry a plain FK with no ORM relationship, so the unit
    # of work cannot infer that `resume` must be inserted first. Flush it explicitly.
    await session.flush()

    for item in _profile_items(resume, profile):
        session.add(item)
    for skill in _resume_skills(resume, profile):
        session.add(skill)

    await _sync_candidate_profile(session, user_id, profile)
    await session.commit()
    await session.refresh(resume)

    log.info(
        "parsed resume %s: %s blocks, %s items, %s skills, fidelity=%s",
        resume.id, len(layout.blocks), len(profile.items), len(profile.skills), fidelity,
    )
    return ParseOutcome(
        resume=resume, document=document, profile=profile, layout=layout, previews=previews,
    )


async def mark_failed(session: AsyncSession, resume: Resume, message: str) -> None:
    resume.parse_status = ParseStatus.failed.value
    resume.parse_error = message[:2000]
    await session.commit()


__all__ = [
    "ParseOutcome", "ResumeError", "UnreadableDocument", "UnsupportedFormat",
    "detect_format", "ingest_resume", "mark_failed",
]
