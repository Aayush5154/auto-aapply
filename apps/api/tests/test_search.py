"""Search pipeline and chat streaming against real database rows."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.models import Company, Job, JobSource
from app.services.jobs.text import dedupe_key, normalize_company, normalize_title


async def seed_job(session, *, title: str, status: str = "open",
                   company: str = "Acme", location: str = "Bengaluru, India",
                   employment: str = "internship", description: str = "Python FastAPI",
                   posted_at: datetime | None = None) -> Job:
    source = await session.scalar(select(JobSource).where(JobSource.key == "greenhouse"))
    if source is None:
        source = JobSource(
            key="greenhouse", display_name="Greenhouse", kind="ats_board",
            base_url="https://boards-api.greenhouse.io/v1/boards",
            attribution_text="Job data from Greenhouse.", config={"authoritative": True},
        )
        session.add(source)
        await session.flush()

    normalized = normalize_company(company)
    company_row = await session.scalar(
        select(Company).where(Company.normalized_name == normalized)
    )
    if company_row is None:
        company_row = Company(name=company, normalized_name=normalized)
        session.add(company_row)
        await session.flush()

    job = Job(
        company_id=company_row.id,
        source_id=source.id,
        external_id=str(uuid.uuid4()),
        dedupe_key=dedupe_key(company, title, location),
        title=title,
        title_normalized=normalize_title(title) or title.lower(),
        description_text=description,
        description_html=f"<p>{description}</p>",
        description_excerpt=description[:200],
        location_raw=location,
        locations=[{"name": location}],
        workplace_type="onsite",
        employment_type=employment,
        posted_at=posted_at or datetime.now(timezone.utc),
        first_seen_at=datetime.now(timezone.utc),
        last_seen_at=datetime.now(timezone.utc),
        application_url="https://example.com/jobs/1",
        status=status,
        status_verified_at=None if status == "unverified" else datetime.now(timezone.utc),
        status_method="test",
    )
    session.add(job)
    await session.commit()
    return job


def fake_verification(monkeypatch, status: str = "open"):
    async def _verify_many(session, jobs, concurrency=None):
        for job in jobs:
            job.status = status
            job.status_verified_at = datetime.now(timezone.utc)
            job.status_method = "test"
        return {"open": len(jobs) if status == "open" else 0,
                "closed": len(jobs) if status == "closed" else 0,
                "unverified": 0, "skipped": 0}

    monkeypatch.setattr("app.services.jobs.search.verify_many", _verify_many)


async def test_search_ranks_verified_first_and_never_pads(client, register_user, session,
                                                          monkeypatch):
    await register_user("search@example.com")
    fake_verification(monkeypatch, "open")
    await seed_job(session, title="Backend Engineering Intern", status="open")
    await seed_job(session, title="Backend Intern - Platform", status="unverified",
                   company="Beta", description="Node.js and Postgres")
    await seed_job(session, title="Backend Intern (closed)", status="closed",
                   company="Gamma")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {"roles": ["backend engineer"], "job_types": ["internship"]}},
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["returned"] == 2  # closed listing excluded, no padding to 20
    assert payload["shortfall_reason"]
    statuses = [item["job"]["status"] for item in payload["items"]]
    assert statuses[0] == "open"
    assert "closed" not in statuses
    assert payload["items"][0]["job"]["source"]["key"] == "greenhouse"
    assert payload["items"][0]["job"]["apply_url"].startswith("https://")
    assert payload["items"][0]["match"]["score"] >= 0


async def test_unverified_only_search_is_honest(client, register_user, session, monkeypatch):
    await register_user("honest@example.com")
    fake_verification(monkeypatch, "unverified")
    await seed_job(session, title="Backend Intern", status="unverified")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {"roles": ["backend engineer"]}},
    )
    payload = response.json()
    assert payload["returned"] == 1
    assert payload["verified"] == 0
    assert payload["items"][0]["job"]["status"] == "unverified"
    assert payload["shortfall_reason"]


async def test_job_detail_includes_provenance_and_match(client, register_user, session,
                                                        monkeypatch):
    await register_user("detail@example.com")
    fake_verification(monkeypatch, "open")
    job = await seed_job(session, title="Backend Intern")

    search = await client.post(
        "/api/v1/jobs/search", json={"filters": {"roles": ["backend engineer"]}},
    )
    run_id = search.json()["run_id"]

    detail = await client.get(f"/api/v1/jobs/{job.id}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["title"] == "Backend Intern"
    assert payload["source"]["attribution"]
    assert payload["last_verified_at"]
    assert payload["match"] is not None

    match = await client.get(f"/api/v1/jobs/{job.id}/match", params={"run_id": run_id})
    assert match.status_code == 200
    assert "subscores" in match.json()


async def test_saved_jobs_roundtrip(client, register_user, session, monkeypatch):
    await register_user("saver@example.com")
    fake_verification(monkeypatch, "open")
    job = await seed_job(session, title="Backend Intern")

    saved = await client.post(f"/api/v1/jobs/{job.id}/save", json={"note": "Apply Friday"})
    assert saved.status_code == 201

    listing = await client.get("/api/v1/saved")
    assert listing.status_code == 200
    assert listing.json()[0]["job"]["id"] == str(job.id)
    assert listing.json()[0]["note"] == "Apply Friday"

    removed = await client.delete(f"/api/v1/jobs/{job.id}/save")
    assert removed.status_code == 200
    assert (await client.get("/api/v1/saved")).json() == []


def parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        events.append((name, json.loads(data)))
    return events


async def test_chat_asks_a_followup_without_searching(client, register_user):
    await register_user("chat1@example.com")
    conversation = await client.post("/api/v1/conversations", json={})
    conversation_id = conversation.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "hello", "search": True},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert "filters" in names
    assert "followup" in names
    assert "done" in names
    assert "results" not in names


async def test_chat_turn_extracts_filters_and_streams_results(client, register_user, session,
                                                              monkeypatch):
    await register_user("chat2@example.com")
    fake_verification(monkeypatch, "open")
    await seed_job(session, title="Backend Engineering Intern", status="open")
    await seed_job(session, title="Backend Intern", status="open", company="Beta")

    conversation = await client.post("/api/v1/conversations", json={})
    conversation_id = conversation.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"content": "backend internships in Bengaluru with Python", "search": True},
    )
    events = parse_sse(response.text)
    by_name = {}
    for name, data in events:
        by_name.setdefault(name, []).append(data)

    filters = by_name["filters"][-1]
    assert "backend engineer" in filters["filters"]["roles"]
    assert "internship" in filters["filters"]["job_types"]
    assert filters["version"] >= 1
    assert filters["chips"]

    results = by_name["results"][-1]
    assert results["returned"] == 2
    assert results["verified"] == 2
    # Same {job, match} shape as POST /jobs/search so the UI has one item type.
    assert results["items"][0]["job"]["title"]
    assert results["items"][0]["job"]["company"]["name"]
    assert "score" in results["items"][0]["match"]

    done = by_name["done"][-1]
    assert done["message_id"]

    filters_state = await client.get(f"/api/v1/conversations/{conversation_id}/filters")
    assert filters_state.json()["version"] == filters["version"]


async def test_manual_chip_edits_version_the_filters(client, register_user):
    await register_user("chips@example.com")
    conversation = await client.post("/api/v1/conversations", json={})
    conversation_id = conversation.json()["id"]

    patched = await client.patch(
        f"/api/v1/conversations/{conversation_id}/filters",
        json={"filters": {"work_modes": ["remote"]}, "replace_keys": ["work_modes"]},
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == 1
    assert patched.json()["filters"]["work_modes"] == ["remote"]

    second = await client.patch(
        f"/api/v1/conversations/{conversation_id}/filters",
        json={"filters": {"job_types": ["internship"]}},
    )
    assert second.json()["version"] == 2

    reset = await client.post(f"/api/v1/conversations/{conversation_id}/reset-filters")
    assert reset.status_code == 200
    assert reset.json()["filters"]["work_modes"] == []


async def test_location_filter_restricts_results(client, register_user, session, monkeypatch):
    await register_user("loc@example.com")
    fake_verification(monkeypatch, "open")
    for index in range(12):
        await seed_job(session, title=f"Backend Engineering Intern {index}",
                       company=f"Local {index}", location="Bengaluru, India")
    await seed_job(session, title="Backend Engineering Intern", company="Nordic",
                   location="Reykjav\u00edk, Iceland")
    await seed_job(session, title="Backend Engineering Intern", company="Warsaw Co",
                   location="Warsaw, Poland")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {
            "roles": ["backend engineer"],
            "job_types": ["internship"],
            "locations": [{"city": "Bengaluru", "country": "IN"}],
        }},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["returned"] == 12
    assert all("Bengaluru" in item["job"]["location"] for item in payload["items"])
    assert payload["relaxed"] == []


async def test_internship_filter_excludes_untyped_senior_roles(client, register_user, session,
                                                               monkeypatch):
    await register_user("type@example.com")
    fake_verification(monkeypatch, "open")
    await seed_job(session, title="Backend Engineering Intern", employment="internship")
    await seed_job(session, title="Senior Backend Engineer", company="Senior Co",
                   employment="unknown")
    await seed_job(session, title="Backend Platform Engineer", company="Platform Co",
                   employment="full_time")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {"roles": ["backend engineer"], "job_types": ["internship"]}},
    )
    payload = response.json()
    assert [item["job"]["title"] for item in payload["items"]] == [
        "Backend Engineering Intern"
    ]
    # A hard intent is never silently relaxed.
    assert "job_types" not in payload["relaxed"]


async def test_narrow_location_is_relaxed_and_reported(client, register_user, session,
                                                       monkeypatch):
    await register_user("relax@example.com")
    fake_verification(monkeypatch, "open")
    for index in range(4):
        await seed_job(session, title=f"Backend Engineering Intern {index}",
                       company=f"Pune {index}", location="Pune, India")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {
            "roles": ["backend engineer"],
            "job_types": ["internship"],
            "locations": [{"city": "Bengaluru", "country": "IN"}],
        }},
    )
    payload = response.json()
    assert payload["returned"] == 4
    assert "city" in payload["relaxed"]
    assert all("Pune" in item["job"]["location"] for item in payload["items"])


async def test_country_only_filter_is_not_reported_as_a_city_widening(
    client, register_user, session, monkeypatch
):
    await register_user("country@example.com")
    fake_verification(monkeypatch, "open")
    await seed_job(session, title="Backend Engineering Intern", location="Bengaluru, India")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {
            "roles": ["backend engineer"],
            "job_types": ["internship"],
            "locations": [{"country": "IN"}],
        }},
    )
    payload = response.json()
    assert payload["returned"] == 1
    assert "city" not in payload["relaxed"]


async def test_small_non_empty_result_is_not_broadened(client, register_user, session,
                                                        monkeypatch):
    # Three real Bengaluru internships must be returned as-is, not replaced by a
    # wider keyword-relaxed list just because the page is short.
    await register_user("small@example.com")
    fake_verification(monkeypatch, "open")
    for index in range(3):
        await seed_job(session, title=f"Backend Engineering Intern {index}",
                       company=f"Bengaluru {index}", location="Bengaluru, India")
    for index in range(5):
        await seed_job(session, title=f"Sales Associate {index}",
                       company=f"Sales {index}", location="Bengaluru, India")

    response = await client.post(
        "/api/v1/jobs/search",
        json={"filters": {
            "roles": ["backend engineer"],
            "job_types": ["internship"],
            "locations": [{"city": "Bengaluru", "country": "IN"}],
        }},
    )
    payload = response.json()
    assert payload["returned"] == 3
    assert payload["relaxed"] == []
    assert payload["shortfall_reason"]
    assert all("Backend" in item["job"]["title"] for item in payload["items"])
