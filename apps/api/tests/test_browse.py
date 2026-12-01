"""Paginated browse: role, location, salary and page-by-page behaviour."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Company, Job, JobSource
from app.services.jobs.text import dedupe_key, normalize_company, normalize_title


async def seed(session, *, title: str, company: str = "Acme",
               location: str = "Bengaluru, Karnataka, India",
               salary_min: float | None = None, currency: str | None = None,
               status: str = "open", posted_days_ago: int = 1,
               locations: list[dict] | None = None) -> Job:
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

    posted = datetime.now(timezone.utc) - timedelta(days=posted_days_ago)
    job = Job(
        company_id=company_row.id,
        source_id=source.id,
        external_id=str(uuid.uuid4()),
        dedupe_key=dedupe_key(company, title, location),
        title=title,
        title_normalized=normalize_title(title) or title.lower(),
        description_text=f"{title} role",
        description_html=f"<p>{title} role</p>",
        description_excerpt=f"{title} role",
        location_raw=location,
        locations=locations or [{"name": location}],
        workplace_type="onsite",
        employment_type="full_time",
        salary_min=salary_min,
        salary_currency=currency,
        salary_period="year" if salary_min else None,
        posted_at=posted,
        first_seen_at=posted,
        last_seen_at=posted,
        application_url=f"https://example.com/jobs/{uuid.uuid4()}",
        status=status,
        status_verified_at=datetime.now(timezone.utc),
        status_method="test",
        is_indexed=True,
    )
    session.add(job)
    await session.commit()
    return job


async def test_browse_is_paginated(client, register_user, session):
    await register_user("browse@example.com")
    for index in range(5):
        await seed(session, title=f"Backend Engineer {index}", posted_days_ago=index + 1)

    first = await client.get("/api/v1/jobs?page=1&page_size=2")
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["total"] == 5
    assert payload["pages"] == 3
    assert payload["has_more"] is True
    assert len(payload["items"]) == 2

    last = await client.get("/api/v1/jobs?page=3&page_size=2")
    body = last.json()
    assert len(body["items"]) == 1
    assert body["has_more"] is False
    assert body["items"][0]["title"] == "Backend Engineer 4"


async def test_browse_excludes_closed_by_default(client, register_user, session):
    await register_user("closed@example.com")
    await seed(session, title="Open Role")
    await seed(session, title="Closed Role", company="Beta", status="closed")

    response = await client.get("/api/v1/jobs")
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["title"] == "Open Role"


async def test_role_family_filter(client, register_user, session):
    await register_user("family@example.com")
    await seed(session, title="Machine Learning Engineer")
    await seed(session, title="Accountant", company="Finance Co")
    await seed(session, title="Site Reliability Engineer", company="Ops Co")

    data_ml = await client.get("/api/v1/jobs?role_family=data_ml")
    assert [item["title"] for item in data_ml.json()["items"]] == ["Machine Learning Engineer"]

    finance = await client.get("/api/v1/jobs?role_family=finance_accounting")
    assert [item["title"] for item in finance.json()["items"]] == ["Accountant"]


async def test_country_state_city_filters_nest(client, register_user, session):
    await register_user("geo@example.com")
    await seed(session, title="Bengaluru Role", location="Bengaluru, Karnataka, India",
               locations=[{"city": "Bengaluru", "state": "Karnataka", "country": "IN"}])
    await seed(session, title="Pune Role", company="Pune Co", location="Pune, Maharashtra, India",
               locations=[{"city": "Pune", "state": "Maharashtra", "country": "IN"}])
    await seed(session, title="Berlin Role", company="Berlin Co", location="Berlin, Germany",
               locations=[{"city": "Berlin", "country": "DE"}])

    india = await client.get("/api/v1/jobs?country=IN")
    assert india.json()["total"] == 2

    karnataka = await client.get("/api/v1/jobs?country=IN&state=Karnataka")
    assert [item["title"] for item in karnataka.json()["items"]] == ["Bengaluru Role"]

    pune = await client.get("/api/v1/jobs?country=IN&city=Pune")
    assert [item["title"] for item in pune.json()["items"]] == ["Pune Role"]

    germany = await client.get("/api/v1/jobs?country=DE")
    assert [item["title"] for item in germany.json()["items"]] == ["Berlin Role"]


async def test_salary_filter_is_annualised_and_currency_scoped(client, register_user, session):
    await register_user("salary@example.com")
    await seed(session, title="High Pay", salary_min=1_500_000, currency="INR")
    await seed(session, title="Lower Pay", company="Beta", salary_min=800_000, currency="INR")
    await seed(session, title="No Salary", company="Gamma")

    response = await client.get(
        "/api/v1/jobs?salary_min=1000000&salary_currency=INR"
    )
    assert [item["title"] for item in response.json()["items"]] == ["High Pay"]


async def test_location_options_carry_counts(client, register_user, session):
    await register_user("locations@example.com")
    await seed(session, title="One", location="Bengaluru, Karnataka, India",
               locations=[{"city": "Bengaluru", "state": "Karnataka", "country": "IN"}])
    await seed(session, title="Two", company="Two Co", location="Mumbai, Maharashtra, India",
               locations=[{"city": "Mumbai", "state": "Maharashtra", "country": "IN"}])

    response = await client.get("/api/v1/jobs/locations")
    assert response.status_code == 200, response.text
    payload = response.json()
    india = next(country for country in payload["countries"] if country["code"] == "IN")
    karnataka = next(state for state in india["states"] if state["name"] == "Karnataka")
    bengaluru = next(city for city in karnataka["cities"] if city["name"] == "Bengaluru")
    assert india["count"] == 2
    assert karnataka["count"] == 1
    assert bengaluru["count"] == 1
    assert payload["total"] == 2
