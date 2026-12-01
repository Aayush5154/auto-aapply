"""Remotive remote-jobs feed (public, attribution required).

Aggregator: a reachable listing page is *not* proof the role is open, so
verification only ever returns `closed` on 404/410 and `unverified` otherwise.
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

BASE = "https://remotive.com/api/remote-jobs"


class RemotiveSource:
    key = "remotive"
    display_name = "Remotive"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = "Remote job listings from Remotive (remotive.com). Please visit the original listing to apply."

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        response = await get_client().get(f"{BASE}?limit=300")
        response.raise_for_status()
        payload = response.json()
        jobs: list[RawJob] = []
        for item in payload.get("jobs", []):
            url = item.get("url") or ""
            if not url:
                continue
            description_html = clean_html(item.get("description") or "")
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=str(item.get("id")),
                    title=item.get("title") or "Untitled role",
                    company_name=item.get("company_name") or "Unknown company",
                    application_url=url,
                    description_html=description_html,
                    description_text=html_to_text(description_html),
                    location_raw=item.get("candidate_required_location") or "Remote",
                    locations=[{"name": item.get("candidate_required_location") or "Remote"}],
                    workplace_type="remote",
                    employment_type=infer_employment(
                        item.get("title", ""), None, item.get("job_type")
                    ),
                    posted_at=parse_iso(item.get("publication_date")),
                    posted_at_field="remotive.publication_date"
                    if item.get("publication_date") else None,
                    source_url=url,
                    raw={k: item.get(k) for k in
                         ("id", "url", "job_type", "publication_date", "category",
                          "candidate_required_location", "company_logo", "salary")},
                )
            )
        return BoardPage(jobs=jobs)

    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult:
        result = await safe_fetch(application_url, timeout=4.0)
        if result.status_code in (404, 410):
            return VerificationResult("closed", "aggregator_http_404",
                                      "Listing removed by the aggregator")
        if result.status_code and result.status_code < 400:
            return VerificationResult(
                "unverified", "aggregator_http_200",
                "Aggregator page is reachable; the employer ATS cannot be verified from here",
            )
        return VerificationResult("unverified", "request_failed",
                                  result.error or f"http_{result.status_code}")


remotive = RemotiveSource()
__all__ = ["RemotiveSource", "remotive", "EmploymentType"]
