"""Himalayas remote-jobs API (public, no key).

Every listing is remote. Salaries are shown only when the provider states them;
verification stays conservative because this is an aggregator, not an ATS.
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

BASE = "https://himalayas.app/jobs/api"
_PERIODS = {"annual": "year", "monthly": "month", "weekly": "week", "daily": "day",
            "hourly": "hour"}


def _amount(value) -> float | None:  # noqa: ANN001
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


class HimalayasSource:
    key = "himalayas"
    display_name = "Himalayas"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = ("Remote job listings from Himalayas (himalayas.app). "
                   "Visit the original posting to apply.")

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        # The API caps a page at 20; walk the newest 400 listings in parallel.
        client = get_client()

        async def _page(offset: int) -> list[dict]:
            try:
                response = await client.get(f"{BASE}?limit=20&offset={offset}")
                response.raise_for_status()
                return response.json().get("jobs", [])
            except Exception:  # noqa: BLE001 - one bad page must not drop the feed
                return []

        pages = await asyncio.gather(*(_page(offset) for offset in range(0, 400, 20)))
        items: list[dict] = [item for page in pages for item in page]
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for item in items:
            url = item.get("applicationLink") or item.get("guid") or ""
            external_id = str(item.get("guid") or url)
            if not url or not external_id or external_id in seen:
                continue
            seen.add(external_id)
            restrictions = [r for r in item.get("locationRestrictions") or [] if r]
            description_html = clean_html(item.get("description") or item.get("excerpt") or "")
            salary_min = _amount(item.get("minSalary"))
            salary_max = _amount(item.get("maxSalary"))
            period = _PERIODS.get((item.get("salaryPeriod") or "").lower())
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=external_id,
                    title=item.get("title") or "Untitled role",
                    company_name=item.get("companyName") or "Unknown company",
                    application_url=url,
                    description_html=description_html,
                    description_text=html_to_text(description_html),
                    location_raw=", ".join(restrictions) or "Remote",
                    locations=[{"name": r} for r in restrictions] or [{"name": "Remote"}],
                    workplace_type="remote",
                    employment_type=infer_employment(
                        item.get("title", ""), None, item.get("employmentType")
                    ),
                    salary_min=salary_min,
                    salary_max=salary_max,
                    salary_currency=item.get("currency") if salary_min or salary_max else None,
                    salary_period=period if salary_min or salary_max else None,
                    posted_at=from_epoch_s(item.get("pubDate")),
                    posted_at_field="himalayas.pubDate" if item.get("pubDate") else None,
                    source_url=item.get("guid") or url,
                    raw={key: item.get(key) for key in
                         ("guid", "pubDate", "employmentType", "categories",
                          "parentCategories", "locationRestrictions")},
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


himalayas = HimalayasSource()
__all__ = ["HimalayasSource", "himalayas", "EmploymentType"]
