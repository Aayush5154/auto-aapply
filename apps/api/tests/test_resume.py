"""Resume parsing: DOCX structure, PDF text, scanned PDFs and the API flow."""

from __future__ import annotations

import hashlib
import io

import pymupdf
from docx import Document

from app.services.resume.docx import read_docx
from app.services.resume.parser import detect_format, ingest_resume
from app.services.resume.pdf import read_pdf

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_docx() -> bytes:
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
    document.add_paragraph("Python, FastAPI, PostgreSQL, Docker, AWS, React, TypeScript")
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


def make_blank_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.draw_rect(pymupdf.Rect(72, 72, 400, 400), color=(0.2, 0.2, 0.2))
    data = document.tobytes()
    document.close()
    return data


def test_detect_format_by_magic_bytes():
    assert detect_format("cv.pdf", make_pdf()) == "pdf"
    assert detect_format("cv.docx", make_docx()) == "docx"


def test_docx_layout_and_profile_extraction():
    layout = read_docx(make_docx())
    assert layout.blocks
    assert any(block.kind == "heading" for block in layout.blocks)
    assert layout.has_tables is False

    from app.services.resume.profile import build_profile

    profile = build_profile(layout)
    assert profile.name == "Jane Doe"
    assert profile.email == "jane.doe@example.com"
    assert profile.graduation_year == 2027
    assert profile.degree_level == "bachelor"
    assert any(item.kind in ("experience", "internship") for item in profile.items)
    assert any(item.kind == "project" for item in profile.items)
    assert "Python" in {skill.canonical for skill in profile.skills}
    assert profile.experience_months >= 5


def test_pdf_text_layer_is_high_fidelity():
    layout = read_pdf(make_pdf())
    assert layout.text_chars > 0
    assert layout.blocks[0].bbox
    assert layout.warnings == []


def test_scanned_pdf_is_low_fidelity():
    from app.services.resume.parser import _fidelity

    layout = read_pdf(make_blank_pdf())
    fidelity, report = _fidelity(layout, "pdf")
    assert fidelity == "low"
    assert "scanned" in report["reason"].lower()


async def test_upload_parse_and_download_roundtrip(client, register_user):
    await register_user("resume@example.com")
    data = make_docx()

    response = await client.post(
        "/api/v1/resumes",
        files={"file": ("jane.docx", data, DOCX_MIME)},
        data={"display_name": "Jane - backend"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    resume_id = payload["resume"]["id"]
    assert payload["resume"]["parse_status"] == "parsed"
    assert payload["items_extracted"] >= 3
    assert payload["skills_extracted"] >= 5

    detail = await client.get(f"/api/v1/resumes/{resume_id}")
    assert detail.status_code == 200
    assert detail.json()["block_count"] > 0

    document = await client.get(f"/api/v1/resumes/{resume_id}/document")
    assert document.status_code == 200
    assert document.json()["blocks"]

    items = await client.get(f"/api/v1/resumes/{resume_id}/items")
    assert items.status_code == 200 and items.json()

    skills = await client.get(f"/api/v1/resumes/{resume_id}/skills")
    assert any(skill["canonical_name"] == "Python" for skill in skills.json())

    download = await client.get(f"/api/v1/resumes/{resume_id}/download")
    assert download.status_code == 200
    assert hashlib.sha256(download.content).hexdigest() == hashlib.sha256(data).hexdigest()

    duplicate = await client.post(
        "/api/v1/resumes",
        files={"file": ("jane-again.docx", data, DOCX_MIME)},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["duplicate"] is True


async def test_scanned_pdf_gets_low_fidelity_warning(session):
    from app.core.security import hash_password
    from app.models import User

    user = User(email="scan@example.com", password_hash=hash_password("password123"))
    session.add(user)
    await session.commit()
    await session.refresh(user)


    outcome = await ingest_resume(
        session, user_id=user.id, filename="scan.pdf", data=make_blank_pdf(),
    )
    assert outcome.resume.fidelity_class == "low"
    assert "scanned" in (outcome.document.fidelity_report or {}).get("reason", "").lower()


async def test_pdf_upload_renders_previews(client, register_user):
    await register_user("pdf@example.com")
    response = await client.post(
        "/api/v1/resumes",
        files={"file": ("cv.pdf", make_pdf("Jane Doe\nPython and AWS engineer with 3 years") ,
                        "application/pdf")},
    )
    assert response.status_code == 201
    resume_id = response.json()["resume"]["id"]
    detail = await client.get(f"/api/v1/resumes/{resume_id}")
    previews = detail.json()["preview_urls"]
    assert previews

    image = await client.get(previews[0])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content[:8] == b"\x89PNG\r\n\x1a\n"
