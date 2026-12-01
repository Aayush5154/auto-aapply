"""Jooble search API (optional: requires JOOBLE_API_KEY).

Jooble syndicates listings from many boards and employers, including India-wide
coverage. It is an aggregator: a reachable listing page never proves the role is
open, so verification only closes on 404/410.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.core.config import settings
from app.core.http import get_client, safe_fetch
from app.models.enums import EmploymentType, JobKind
from app.services.jobs.text import clean_html, html_to_text
from app.sources.base import (
    BoardPage,
    CompanyRef,
    RawJob,
    VerificationResult,
    infer_employment,
    infer_workplace,
)

BASE = "https://jooble.org/api"
QUERIES = (
    "software engineer",
    "data scientist",
    "devops engineer",
    "product manager",
    "accountant",
    "digital marketing",
    "ui ux designer",
    "business development",
    "human resources",
    "operations manager",
)


def _parse_updated(value: str | None) -> datetime | None:
    if not value:
        return None
    # .NET serialises 7 fractional digits, which fromisoformat rejects.
    head, _, tail = value.partition(".")
    if tail:
        digits = "".join(ch for ch in tail if ch.isdigit())[:6]
        rest = tail[len(digits):]
        value = f"{head}.{digits}{rest}" if digits else head
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class JoobleSource:
    key = "jooble"
    display_name = "Jooble"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = "Job listings from Jooble (jooble.org). Visit the original posting to apply."

    @property
    def configured(self) -> bool:
        return bool(settings.jooble_api_key)

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        if not self.configured:
            return BoardPage(jobs=[])
        client = get_client()
        location = settings.jooble_location or "India"
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for keywords in QUERIES:
            response = await client.post(
                f"{BASE}/{settings.jooble_api_key}",
                json={"keywords": keywords, "location": location},
                headers={"Content-Type": "application/json"},
            )
            if response.status_code >= 400:
                continue
            for item in response.json().get("jobs", []):
                link = item.get("link") or ""
                external_id = str(item.get("id") or link)
                if not link or external_id in seen:
                    continue
                seen.add(external_id)
                job_location = item.get("location") or location
                snippet = item.get("snippet") or ""
                description_html = clean_html(snippet)
                jobs.append(
                    RawJob(
                        source_key=self.key,
                        external_id=external_id,
                        title=item.get("title") or "Untitled role",
                        company_name=item.get("company") or "Unknown company",
                        application_url=link,
                        description_html=description_html,
                        description_text=html_to_text(description_html),
                        location_raw=job_location,
                        locations=[{"name": job_location}],
                        workplace_type=infer_workplace(job_location, item.get("title")),
                        employment_type=infer_employment(
                            item.get("title", ""), None, item.get("type")
                        ),
                        posted_at=_parse_updated(item.get("updated")),
                        posted_at_field="jooble.updated" if item.get("updated") else None,
                        source_url=link,
                        raw={k: item.get(k) for k in
                             ("id", "updated", "type", "source", "salary")},
                    )
                )
        return BoardPage(jobs=jobs)

    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult:
        result = await safe_fetch(application_url, timeout=4.0)
        if result.status_code in (404, 410):
            return VerificationResult("closed", "aggregator_http_404",
                                      "Posting removed by the aggregator")
        if result.status_code and result.status_code < 400:
            return VerificationResult(
                "unverified", "aggregator_http_200",
                "Aggregator page is reachable; employer-side status cannot be confirmed",
            )
        return VerificationResult("unverified", "request_failed",
                                  result.error or f"http_{result.status_code}")


jooble = JoobleSource()
__all__ = ["JoobleSource", "jooble", "EmploymentType"]
