"""Ingestion status rules: only authoritative boards may mark a listing open."""

from __future__ import annotations

import httpx
import respx
from sqlalchemy import select

from app.models import Job, JobSource, SourceCompany
from app.services.jobs.ingest import sync_board
from app.sources.greenhouse import BASE as GREENHOUSE

BOARD_URL = f"{GREENHOUSE}/figma/jobs?content=true"

BOARD_JSON = {
    "jobs": [
        {
            "id": 141,
            "title": "Backend Intern",
            "company_name": "Figma",
            "absolute_url": "https://boards.greenhouse.io/figma/jobs/141",
            "location": {"name": "Bengaluru, India"},
            "content": "&lt;p&gt;Python and FastAPI&lt;/p&gt;",
            "first_published": "2026-11-01T00:00:00Z",
        }
    ]
}


async def _board(session, *, authoritative: bool) -> tuple[JobSource, SourceCompany]:
    source = JobSource(
        key="greenhouse",
        display_name="Greenhouse",
        kind="ats_board",
        base_url=GREENHOUSE,
        attribution_text="Greenhouse",
        config={"authoritative": authoritative},
    )
    session.add(source)
    await session.flush()
    company = SourceCompany(
        source_id=source.id, board_token="figma", company_name="Figma", enabled=True
    )
    session.add(company)
    await session.commit()
    return source, company


async def test_authoritative_board_marks_listing_open(session):
    source, company = await _board(session, authoritative=True)

    with respx.mock(assert_all_called=True) as mock:
        mock.get(BOARD_URL).mock(return_value=httpx.Response(200, json=BOARD_JSON))
        result = await sync_board(session, source, company)
    await session.commit()

    assert result["inserted"] == 1
    job = await session.scalar(select(Job))
    assert job is not None
    assert job.status == "open"
    assert job.status_method == "board_api_present"
    assert job.status_verified_at is not None
    assert job.is_indexed is True


async def test_aggregator_board_never_claims_open(session):
    source, company = await _board(session, authoritative=False)

    with respx.mock(assert_all_called=True) as mock:
        mock.get(BOARD_URL).mock(return_value=httpx.Response(200, json=BOARD_JSON))
        result = await sync_board(session, source, company)
    await session.commit()

    assert result["inserted"] == 1
    job = await session.scalar(select(Job))
    assert job is not None
    assert job.status == "unverified"
    assert job.status_verified_at is None


async def test_resync_keeps_listing_open_and_refreshes_verification(session):
    source, company = await _board(session, authoritative=True)
    with respx.mock(assert_all_called=True) as mock:
        mock.get(BOARD_URL).mock(return_value=httpx.Response(200, json=BOARD_JSON))
        await sync_board(session, source, company)
    await session.commit()

    job = await session.scalar(select(Job))
    assert job is not None
    first_verified = job.status_verified_at

    with respx.mock(assert_all_called=True) as mock:
        mock.get(BOARD_URL).mock(return_value=httpx.Response(200, json=BOARD_JSON))
        result = await sync_board(session, source, company)
    await session.commit()

    assert result["updated"] == 1
    await session.refresh(job)
    assert job.status == "open"
    assert job.status_verified_at >= first_verified


async def test_multi_city_location_longer_than_300_chars_ingests(session):
    # Real boards (Databricks) publish semicolon-joined location lists far past
    # 300 characters; truncation or a fixed-width column would lose data.
    long_location = "; ".join(f"Remote - State {index:02d}" for index in range(20))
    assert len(long_location) > 300
    payload = {
        "jobs": [
            {
                **BOARD_JSON["jobs"][0],
                "location": {"name": long_location},
            }
        ]
    }
    source, company = await _board(session, authoritative=True)

    with respx.mock(assert_all_called=True) as mock:
        mock.get(BOARD_URL).mock(return_value=httpx.Response(200, json=payload))
        result = await sync_board(session, source, company)
    await session.commit()

    assert result["inserted"] == 1
    job = await session.scalar(select(Job))
    assert job is not None
    assert job.location_raw == long_location
