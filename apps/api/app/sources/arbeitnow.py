"""Arbeitnow job board API (public, no key).

Aggregator with mostly EU roles. Same conservative verification as Remotive.
"""

from __future__ import annotations

import asyncio

from app.core.http import get_client, safe_fetch
from app.models.enums import EmploymentType, JobKind
from app.services.jobs.text import clean_html, html_to_text
from app.sources.base import (
    BoardPage,
    CompanyRef,
    RawJob,
    VerificationResult,
    from_epoch_s,
    infer_employment,
)

BASE = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowSource:
    key = "arbeitnow"
    display_name = "Arbeitnow"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = "Job listings from Arbeitnow (arbeitnow.com). Visit the original posting to apply."

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        # 100 listings per page; three pages keeps the feed fresh without crawling.
        client = get_client()

        async def _page(number: int) -> list[dict]:
            try:
                response = await client.get(BASE, params={"page": number})
                response.raise_for_status()
                return response.json().get("data", [])
            except Exception:  # noqa: BLE001 - one bad page must not drop the feed
                return []

        pages = await asyncio.gather(*(_page(number) for number in (1, 2, 3)))
        jobs: list[RawJob] = []
        for item in (entry for page in pages for entry in page):
            url = item.get("url") or ""
            if not url:
                continue
            description_html = clean_html(item.get("description") or "")
            location = item.get("location")
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=item.get("slug") or url,
                    title=item.get("title") or "Untitled role",
                    company_name=item.get("company_name") or "Unknown company",
                    application_url=url,
                    description_html=description_html,
                    description_text=html_to_text(description_html),
                    location_raw=location,
                    locations=[{"name": location}] if location else [],
                    workplace_type="remote" if item.get("remote") else (
                        "onsite" if location else "unknown"
                    ),
                    employment_type=infer_employment(
                        item.get("title", ""), " ".join(item.get("job_types") or [])
                    ),
                    posted_at=from_epoch_s(item.get("created_at")),
                    posted_at_field="arbeitnow.created_at" if item.get("created_at") else None,
                    source_url=url,
                    raw={k: item.get(k) for k in
                         ("slug", "url", "remote", "job_types", "tags", "created_at")},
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


arbeitnow = ArbeitnowSource()
__all__ = ["ArbeitnowSource", "arbeitnow", "EmploymentType"]
