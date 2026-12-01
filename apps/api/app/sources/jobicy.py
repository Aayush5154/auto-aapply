"""Jobicy remote-jobs API (public, no key).

APAC and "anywhere" feeds are merged so India-eligible remote roles are included
without pretending Jobicy publishes an India-only endpoint.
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

BASE = "https://jobicy.com/api/v2/remote-jobs"
FEEDS = ("apac", "anywhere")


def _amount(value) -> float | None:  # noqa: ANN001
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


class JobicySource:
    key = "jobicy"
    display_name = "Jobicy"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = "Remote job listings from Jobicy (jobicy.com). Visit the original posting to apply."

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        client = get_client()
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for geo in FEEDS:
            response = await client.get(f"{BASE}?count=100&geo={geo}")
            response.raise_for_status()
            for item in response.json().get("jobs", []):
                url = item.get("url") or ""
                external_id = str(item.get("id") or "")
                if not url or not external_id or external_id in seen:
                    continue
                seen.add(external_id)
                location = item.get("jobGeo") or "Remote"
                description_html = clean_html(
                    item.get("jobDescription") or item.get("jobExcerpt") or ""
                )
                salary_min = _amount(item.get("annualSalaryMin"))
                salary_max = _amount(item.get("annualSalaryMax"))
                jobs.append(
                    RawJob(
                        source_key=self.key,
                        external_id=external_id,
                        title=item.get("jobTitle") or "Untitled role",
                        company_name=item.get("companyName") or "Unknown company",
                        application_url=url,
                        description_html=description_html,
                        description_text=html_to_text(description_html),
                        location_raw=location,
                        locations=[{"name": location}],
                        workplace_type="remote",
                        employment_type=infer_employment(
                            item.get("jobTitle", ""),
                            " ".join(item.get("jobType") or []),
                        ),
                        salary_min=salary_min,
                        salary_max=salary_max,
                        salary_currency=(item.get("salaryCurrency")
                                         if salary_min or salary_max else None),
                        salary_period="year" if salary_min or salary_max else None,
                        posted_at=parse_iso(item.get("pubDate")),
                        posted_at_field="jobicy.pubDate" if item.get("pubDate") else None,
                        source_url=url,
                        raw={key: item.get(key) for key in
                             ("id", "pubDate", "jobType", "jobGeo", "jobIndustry")},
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


jobicy = JobicySource()
__all__ = ["JobicySource", "jobicy", "EmploymentType"]
