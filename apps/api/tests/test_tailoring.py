"""Tailoring: hard accuracy rules, deterministic planning, patchers and the API flow."""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from datetime import datetime, timezone

import pymupdf
import pytest
from docx import Document
from sqlalchemy import select

from app.models import Company, Job, JobSource
from app.services.jobs.text import dedupe_key, normalize_company, normalize_title
from app.services.resume.docx import read_docx
from app.services.resume.pdf import read_pdf
from app.services.tailoring.docx_apply import apply_docx_edits
from app.services.tailoring.errors import TailoringIntegrityError
from app.services.tailoring.ledger import FactLedger, validate_edit
from app.services.tailoring.pdf_apply import apply_pdf_edits
from app.services.tailoring.plan import (
    Proposal,
    blocks_map,
    deterministic_candidates,
    merge_plans,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_docx(skills="React, TypeScript, Python, FastAPI, PostgreSQL, Docker, AWS") -> bytes:
    document = Document()
    document.add_heading("Jane Doe", 0)
    document.add_paragraph("jane.doe@example.com | +91 98765 43210 | github.com/janedoe")
    document.add_heading("Summary", level=1)
    document.add_paragraph("Backend engineering student focused on Python and distributed systems.")
    document.add_heading("Experience", level=1)
    document.add_paragraph("Backend Intern at Acme Corp")
    document.add_paragraph("Jan 2024 - Jun 2024")
    document.add_paragraph("Built REST APIs in Python with FastAPI and PostgreSQL", style="List Bullet")
    document.add_paragraph("Cut p95 latency by 40% by adding Redis caching", style="List Bullet")
    document.add_heading("Projects", level=1)
    document.add_paragraph("Job Matcher - a FastAPI service that ranks listings using embeddings")
    document.add_paragraph("Implemented Docker deployment and CI with GitHub Actions")
    document.add_heading("Education", level=1)
    document.add_paragraph("B.Tech in Computer Science, Example Institute of Technology, 2027")
    document.add_heading("Skills", level=1)
    document.add_paragraph(skills)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_pdf(text: str = "Jane Doe\nBackend Engineer\nPython, FastAPI, AWS") -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text, fontsize=11)
    data = document.tobytes()
    document.close()
    return data


def ledger_for(docx_bytes: bytes | None = None) -> FactLedger:
    data = docx_bytes or make_docx()
    blocks = read_docx(data).blocks
    return FactLedger.build([block.text for block in blocks], {"Python", "FastAPI", "PostgreSQL"})


def styles_hash(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return hashlib.sha256(archive.read("word/styles.xml")).hexdigest()


# --- the validator: the only thing allowed to veto an edit -------------------


def test_validator_refuses_invented_metric():
    ledger = ledger_for()
    block = {"kind": "bullet", "text": "Built REST APIs in Python with FastAPI and PostgreSQL"}
    result = validate_edit(
        block["text"], "Built REST APIs in Python with FastAPI and PostgreSQL serving 50k RPS",
        block=block, ledger=ledger,
    )
    assert not result.ok
    assert any("50k" in reason or "numeric" in reason.lower() for reason in result.reasons)


def test_validator_refuses_new_skill_and_new_date():
    ledger = ledger_for()
    block = {"kind": "bullet", "text": "Built REST APIs in Python with FastAPI and PostgreSQL"}
    skill = validate_edit(
        block["text"], "Built REST APIs in Python with FastAPI, PostgreSQL and Kubernetes",
        block=block, ledger=ledger,
    )
    assert not skill.ok
    assert any("Kubernetes" in reason for reason in skill.reasons)

    date = validate_edit(
        block["text"], "Built REST APIs in Python with FastAPI and PostgreSQL since 2021",
        block=block, ledger=ledger,
    )
    assert not date.ok
    assert any("Dates" in reason for reason in date.reasons)


def test_validator_refuses_contact_and_heading_edits():
    ledger = ledger_for()
    contact = {"kind": "paragraph", "text": "jane.doe@example.com | github.com/janedoe"}
    assert not validate_edit(contact["text"], "jane@other.com", block=contact, ledger=ledger).ok

    heading = {"kind": "heading", "text": "Professional Experience"}
    assert not validate_edit(heading["text"], "Work History", block=heading, ledger=ledger).ok


def test_validator_allows_safe_rephrase_with_existing_facts():
    ledger = ledger_for()
    block = {"kind": "bullet", "text": "Built REST APIs in Python with FastAPI and PostgreSQL"}
    result = validate_edit(
        block["text"], "Built REST APIs with FastAPI and PostgreSQL using Python",
        block=block, ledger=ledger,
    )
    assert result.ok, result.reasons


# --- deterministic planning and the LLM re-validation gate -------------------


def test_deterministic_plan_reorders_skills_without_adding_claims():
    blocks = read_docx(make_docx()).blocks
    proposals = deterministic_candidates(
        [block.__dict__ for block in blocks], {"Python", "FastAPI", "PostgreSQL"},
    )
    assert proposals
    proposal = proposals[0]
    assert proposal.edit_type == "reorder"
    assert proposal.after.startswith("Python, FastAPI, PostgreSQL")
    assert set(proposal.after.replace(" ", "").split(",")) == set(
        proposal.before.replace(" ", "").split(",")
    )


def test_llm_proposal_adding_a_skill_is_blocked_not_applied():
    blocks = read_docx(make_docx()).blocks
    by_id = blocks_map([block.__dict__ for block in blocks])
    ledger = FactLedger.build([block.text for block in blocks], set())
    unsafe = Proposal(
        block_id="p7",
        edit_type="rephrase",
        before="Built REST APIs in Python with FastAPI and PostgreSQL",
        after="Built REST APIs in Python with FastAPI, PostgreSQL and Kubernetes",
        rationale="Matches the posting.",
        source="llm",
    )
    plan = merge_plans(
        deterministic=[], llm_proposals=[unsafe], blocks_by_id=by_id, ledger=ledger,
        notes=[], gaps=[], llm_meta={"used": True},
    )
    assert plan.proposals == []
    assert plan.blocked
    assert "Kubernetes" in plan.blocked[0].reason


# --- DOCX patcher: change words, keep everything else ------------------------


def test_docx_patch_keeps_styles_and_only_rewrites_the_target_paragraph():
    original = make_docx()
    bullet = next(block for block in read_docx(original).blocks if block.id == "p7")
    after = "Built and shipped REST APIs in Python with FastAPI and PostgreSQL"

    patched, report = apply_docx_edits(
        original, [{"block_id": "p7", "before": bullet.text, "after": after}],
    )

    assert report["applied"] == ["p7"]
    assert report["failed"] == []
    assert styles_hash(patched) == styles_hash(original)
    texts = {block.id: block.text for block in read_docx(patched).blocks}
    assert texts["p7"] == after
    assert texts["p8"] == "Cut p95 latency by 40% by adding Redis caching"


def test_docx_patch_refuses_stale_text_instead_of_guessing():
    original = make_docx()
    patched, report = apply_docx_edits(
        original, [{"block_id": "p7", "before": "Something else entirely",
                    "after": "Something newer entirely"}],
    )
    assert report["applied"] == []
    assert report["failed"]
    texts = {block.id: block.text for block in read_docx(patched).blocks}
    assert texts["p7"].startswith("Built REST APIs")


def test_docx_patch_fails_closed_on_unknown_block():
    original = make_docx()
    patched, report = apply_docx_edits(
        original, [{"block_id": "p999", "before": "x", "after": "y"}],
    )
    assert report["failed"][0]["block_id"] == "p999"
    assert read_docx(patched).blocks[0].text == "Jane Doe"


def test_docx_patch_fails_closed_when_a_protected_part_changes(monkeypatch):
    original = make_docx()
    bullet = next(block for block in read_docx(original).blocks if block.id == "p7")
    calls = {"count": 0}

    def drifting_hashes(data: bytes) -> dict[str, str]:
        calls["count"] += 1
        return {"word/styles.xml": "before" if calls["count"] == 1 else "after"}

    monkeypatch.setattr(
        "app.services.tailoring.docx_apply._zip_hashes", drifting_hashes,
    )
    with pytest.raises(TailoringIntegrityError):
        apply_docx_edits(
            original,
            [{"block_id": "p7", "before": bullet.text,
              "after": "Built and shipped REST APIs in Python with FastAPI and PostgreSQL"}],
        )


# --- PDF patcher: redact one box and re-insert the wrapped text --------------


def test_pdf_patch_rewrites_the_box_and_keeps_the_page_count():
    original = make_pdf()
    layout = read_pdf(original)
    block = layout.blocks[0]
    after = block.text.replace("Backend Engineer", "Platform Engineer")

    patched, report = apply_pdf_edits(
        original, [{"block_id": block.id, "before": block.text, "after": after}],
        blocks_map([block.__dict__ for block in layout.blocks]),
    )

    assert report["applied"] == [block.id]
    assert report["page_count_after"] == report["page_count_before"] == 1
    assert "Platform Engineer" in read_pdf(patched).blocks[0].text


def test_pdf_patch_refuses_text_that_cannot_fit():
    original = make_pdf()
    layout = read_pdf(original)
    block = layout.blocks[0]
    patched, report = apply_pdf_edits(
        original,
        [{"block_id": block.id, "before": block.text, "after": "Word " * 400}],
        blocks_map([block.__dict__ for block in layout.blocks]),
    )
    assert report["applied"] == []
    assert report["failed"]
    # The page is untouched, so the original text is still there.
    assert "Backend Engineer" in read_pdf(patched).blocks[0].text


# --- end-to-end API flow ------------------------------------------------------


async def seed_job(session, description="Python FastAPI PostgreSQL Docker AWS") -> Job:
    source = await session.scalar(select(JobSource).where(JobSource.key == "greenhouse"))
    if source is None:
        source = JobSource(
            key="greenhouse", display_name="Greenhouse", kind="ats_board",
            base_url="https://boards-api.greenhouse.io/v1/boards", config={},
        )
        session.add(source)
        await session.flush()

    normalized = normalize_company("Acme")
    company = await session.scalar(select(Company).where(Company.normalized_name == normalized))
    if company is None:
        company = Company(name="Acme", normalized_name=normalized)
        session.add(company)
        await session.flush()

    job = Job(
        company_id=company.id,
        source_id=source.id,
        external_id=str(uuid.uuid4()),
        dedupe_key=dedupe_key("Acme", "Backend Intern", "Bengaluru"),
        title="Backend Intern",
        title_normalized=normalize_title("Backend Intern") or "backend intern",
        description_text=description,
        description_html=f"<p>{description}</p>",
        description_excerpt=description[:200],
        location_raw="Bengaluru, India",
        locations=[{"name": "Bengaluru, India"}],
        workplace_type="onsite",
        employment_type="internship",
        posted_at=datetime.now(timezone.utc),
        first_seen_at=datetime.now(timezone.utc),
        last_seen_at=datetime.now(timezone.utc),
        application_url="https://example.com/jobs/1",
        status="open",
        status_verified_at=datetime.now(timezone.utc),
        status_method="test",
    )
    session.add(job)
    await session.commit()
    return job


async def test_tailoring_api_requires_approval_before_generation(
    client, register_user, session,
):
    await register_user("tailor@example.com")
    job = await seed_job(session)

    upload = await client.post(
        "/api/v1/resumes",
        files={"file": ("jane.docx", make_docx(), DOCX_MIME)},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["resume"]["id"]

    created = await client.post(
        "/api/v1/tailorings", json={"resume_id": resume_id, "job_id": str(job.id)},
    )
    assert created.status_code == 201, created.text
    plan = created.json()
    assert plan["status"] == "pending_approval"
    assert plan["strategy"] == "docx_surgical"
    assert plan["edits"], "the out-of-order skills line should yield a deterministic edit"
    assert all(edit["status"] in ("accepted", "blocked") for edit in plan["edits"])
    assert plan["downloads"] == {"docx": False, "pdf": False}

    tailoring_id = plan["id"]

    generated = await client.post(
        f"/api/v1/tailorings/{tailoring_id}/generate", json={"approved": True},
    )
    assert generated.status_code == 200, generated.text
    ready = generated.json()
    assert ready["status"] == "ready"
    assert ready["downloads"]["docx"] is True
    assert ready["changes_summary"]["applied"] >= 1

    listed = await client.get("/api/v1/tailorings")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [tailoring_id]

    download = await client.get(f"/api/v1/tailorings/{tailoring_id}/download?format=docx")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith(DOCX_MIME)
    patched = read_docx(download.content)
    assert any("Python" in block.text for block in patched.blocks)

    reused = await client.post(
        "/api/v1/tailorings", json={"resume_id": resume_id, "job_id": str(job.id)},
    )
    assert reused.json()["id"] == tailoring_id

    deleted = await client.delete(f"/api/v1/tailorings/{tailoring_id}")
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/tailorings/{tailoring_id}")).status_code == 404
