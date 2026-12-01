"""JSearch API via RapidAPI (optional: requires JSEARCH_API_KEY).

JSearch aggregates LinkedIn, Indeed, Glassdoor and company postings through a
licensed feed - this is the legitimate route to that inventory (no scraping).
Keyed, so the adapter is only registered when the key is present.
"""

from __future__ import annotations

import base64

from app.core.config import settings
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
    parse_iso,
)

BASE = "https://jsearch.p.rapidapi.com/search"
QUERIES = (
    "software engineer",
    "data scientist",
    "devops engineer",
    "product manager",
    "accountant",
    "marketing manager",
    "ui ux designer",
    "business analyst",
)
_PERIODS = {"year": "year", "month": "month", "week": "week", "day": "day", "hour": "hour"}


def _amount(value) -> float | None:  # noqa: ANN001
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _decode_job_id(external_id: str) -> str | None:
    """JSearch job ids are usually base64 of the original posting URL."""
    try:
        decoded = base64.b64decode(external_id + "=" * (-len(external_id) % 4)).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    return decoded if decoded.startswith("http") else None


class JSearchSource:
    key = "jsearch"
    display_name = "JSearch (LinkedIn/Indeed feed)"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = ("Job listings via JSearch (RapidAPI), which syndicates LinkedIn, "
                   "Indeed and employer postings. Visit the original posting to apply.")

    @property
    def configured(self) -> bool:
        return bool(settings.jsearch_api_key)

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        if not self.configured:
            return BoardPage(jobs=[])
        client = get_client()
        headers = {
            "X-RapidAPI-Key": settings.jsearch_api_key,
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for query in QUERIES:
            response = await client.get(
                BASE,
                headers=headers,
                params={
                    "query": query,
                    "page": 1,
                    "num_pages": 1,
                    "country": settings.jsearch_country or "in",
                    "date_posted": "week",
                },
            )
            if response.status_code >= 400:
                continue
            for item in response.json().get("data", []):
                url = item.get("job_apply_link") or ""
                external_id = str(item.get("job_id") or "")
                if not url or not external_id or external_id in seen:
                    continue
                seen.add(external_id)
                place = ", ".join(
                    part for part in (
                        item.get("job_city"), item.get("job_state"), item.get("job_country")
                    ) if part
                )
                salary_min = _amount(item.get("job_min_salary"))
                salary_max = _amount(item.get("job_max_salary"))
                description_html = clean_html(item.get("job_description") or "")
                jobs.append(
                    RawJob(
                        source_key=self.key,
                        external_id=external_id,
                        title=item.get("job_title") or "Untitled role",
                        company_name=item.get("employer_name") or "Unknown company",
                        application_url=url,
                        description_html=description_html,
                        description_text=html_to_text(description_html),
                        location_raw=place or item.get("job_country") or "Unknown location",
                        locations=[{"name": place}] if place else [],
                        workplace_type="remote" if item.get("job_is_remote") else (
                            "onsite" if place else "unknown"
                        ),
                        employment_type=infer_employment(
                            item.get("job_title", ""), None, item.get("job_employment_type")
                        ),
                        salary_min=salary_min,
                        salary_max=salary_max,
                        salary_currency=item.get("job_salary_currency")
                        if salary_min or salary_max else None,
                        salary_period=_PERIODS.get(
                            (item.get("job_salary_period") or "").lower()
                        ) if salary_min or salary_max else None,
                        posted_at=parse_iso(item.get("job_posted_at_datetime_utc"))
                        or from_epoch_s(item.get("job_posted_at_timestamp")),
                        posted_at_field="jsearch.job_posted_at_datetime_utc"
                        if item.get("job_posted_at_datetime_utc") else None,
                        source_url=url,
                        raw={k: item.get(k) for k in
                             ("job_id", "job_publisher", "job_posted_at_datetime_utc",
                              "job_employment_type", "job_is_remote")},
                    )
                )
        return BoardPage(jobs=jobs)

    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult:
        target = _decode_job_id(external_id) or application_url
        result = await safe_fetch(target, timeout=4.0)
        if result.status_code in (404, 410):
            return VerificationResult("closed", "aggregator_http_404",
                                      "Posting removed by the source")
        if result.status_code and result.status_code < 400:
            return VerificationResult(
                "unverified", "aggregator_http_200",
                "Listing page is reachable; employer-side status cannot be confirmed",
            )
        return VerificationResult("unverified", "request_failed",
                                  result.error or f"http_{result.status_code}")


jsearch = JSearchSource()
__all__ = ["JSearchSource", "jsearch", "EmploymentType"]
