"""Adzuna search API (optional: requires ADZUNA_APP_ID / ADZUNA_APP_KEY).

Disabled unless both credentials are set. Salaries are reported in the local
currency of the country feed, which is a documented property of the API.
"""

from __future__ import annotations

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
    parse_iso,
)

BASE = "https://api.adzuna.com/v1/api/jobs"
CURRENCY_BY_COUNTRY = {
    "in": "INR", "us": "USD", "gb": "GBP", "de": "EUR", "fr": "EUR", "nl": "EUR",
    "au": "AUD", "ca": "CAD", "sg": "SGD", "ae": "AED", "ie": "EUR", "nz": "NZD",
}


def _amount(value) -> float | None:  # noqa: ANN001
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


class AdzunaSource:
    key = "adzuna"
    display_name = "Adzuna"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = "Job listings from Adzuna (adzuna.com). Visit the original posting to apply."

    @property
    def configured(self) -> bool:
        return bool(settings.adzuna_app_id and settings.adzuna_app_key)

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        if not self.configured:
            return BoardPage(jobs=[])
        country = settings.adzuna_country.strip().lower() or "in"
        # 50 results per page; three pages of the freshest listings.
        results: list[dict] = []
        for page in (1, 2, 3):
            response = await get_client().get(
                f"{BASE}/{country}/search/{page}",
                params={
                    "app_id": settings.adzuna_app_id,
                    "app_key": settings.adzuna_app_key,
                    "results_per_page": 50,
                    "content-type": "application/json",
                },
            )
            if response.status_code >= 400:
                break
            page_results = response.json().get("results", [])
            results.extend(page_results)
            if len(page_results) < 50:
                break
        currency = CURRENCY_BY_COUNTRY.get(country)
        jobs: list[RawJob] = []
        for item in results:
            url = item.get("redirect_url") or ""
            if not url:
                continue
            location = (item.get("location") or {}).get("display_name")
            description_html = clean_html(item.get("description") or "")
            salary_min = _amount(item.get("salary_min"))
            salary_max = _amount(item.get("salary_max"))
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=str(item.get("id") or url),
                    title=item.get("title") or "Untitled role",
                    company_name=(item.get("company") or {}).get("display_name")
                    or "Unknown company",
                    application_url=url,
                    description_html=description_html,
                    description_text=html_to_text(description_html),
                    location_raw=location,
                    locations=[{"name": location}] if location else [],
                    workplace_type=infer_workplace(location),
                    employment_type=infer_employment(
                        item.get("title", ""), None, item.get("contract_time")
                    ),
                    salary_min=salary_min,
                    salary_max=salary_max,
                    salary_currency=currency if salary_min or salary_max else None,
                    salary_period="year" if salary_min or salary_max else None,
                    posted_at=parse_iso(item.get("created")),
                    posted_at_field="adzuna.created" if item.get("created") else None,
                    source_url=url,
                    raw={key: item.get(key) for key in
                         ("id", "created", "contract_time", "contract_type")},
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


adzuna = AdzunaSource()
__all__ = ["AdzunaSource", "adzuna", "EmploymentType"]
