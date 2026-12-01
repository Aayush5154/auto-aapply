"""Working Nomads job feed (public, no key).

Remote-only board. The feed states a region rather than a country, so the region
is kept verbatim; verification is the conservative aggregator check.
"""

from __future__ import annotations

from app.core.http import get_client, safe_fetch
from app.models.enums import EmploymentType, JobKind
from app.services.jobs.text import clean_html, html_to_text
from app.sources.base import (
    BoardPage,
    CompanyRef,
    RawJob,
    VerificationResult,
    infer_employment,
    parse_iso,
)

BASE = "https://www.workingnomads.com/api/exposed_jobs/"


class WorkingNomadsSource:
    key = "workingnomads"
    display_name = "Working Nomads"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = ("Remote job listings from Working Nomads (workingnomads.com). "
                   "Visit the original posting to apply.")

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        response = await get_client().get(BASE)
        response.raise_for_status()
        jobs: list[RawJob] = []
        for item in response.json() if isinstance(response.json(), list) else []:
            url = item.get("url") or ""
            if not url:
                continue
            location = item.get("location") or "Remote"
            description_html = clean_html(item.get("description") or "")
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=url.rstrip("/").rsplit("/", 1)[-1] or url,
                    title=item.get("title") or "Untitled role",
                    company_name=item.get("company_name") or "Unknown company",
                    application_url=url,
                    description_html=description_html,
                    description_text=html_to_text(description_html),
                    location_raw=location,
                    locations=[{"name": location}],
                    workplace_type="remote",
                    employment_type=infer_employment(item.get("title", "")),
                    posted_at=parse_iso(item.get("pub_date")),
                    posted_at_field="workingnomads.pub_date" if item.get("pub_date") else None,
                    source_url=url,
                    raw={k: item.get(k) for k in
                         ("title", "company_name", "category_name", "tags", "location",
                          "pub_date")},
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


workingnomads = WorkingNomadsSource()
__all__ = ["WorkingNomadsSource", "workingnomads", "EmploymentType"]
