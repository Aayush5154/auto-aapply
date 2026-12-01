"""Remote OK public feed (no key, attribution required).

The feed is a JSON array whose first element is a legal/attribution object.
Pay figures are kept only when non-zero; the feed does not state a currency, so
none is assumed.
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
    from_epoch_s,
    infer_employment,
)

BASE = "https://remoteok.com/api"


def _amount(value) -> float | None:  # noqa: ANN001
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


class RemoteOkSource:
    key = "remoteok"
    display_name = "Remote OK"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = ("Remote job listings from Remote OK (remoteok.com). "
                   "Visit the original posting to apply.")

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        response = await get_client().get(BASE)
        response.raise_for_status()
        payload = response.json()
        jobs: list[RawJob] = []
        for item in payload if isinstance(payload, list) else []:
            url = item.get("apply_url") or item.get("url") or ""
            external_id = str(item.get("id") or "")
            if not url or not external_id:
                continue
            location = item.get("location") or "Remote"
            description_html = clean_html(item.get("description") or "")
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=external_id,
                    title=item.get("position") or "Untitled role",
                    company_name=item.get("company") or "Unknown company",
                    application_url=url,
                    description_html=description_html,
                    description_text=html_to_text(description_html),
                    location_raw=location,
                    locations=[{"name": location}],
                    workplace_type="remote",
                    employment_type=infer_employment(
                        item.get("position", ""), " ".join(item.get("tags") or [])
                    ),
                    salary_min=_amount(item.get("salary_min")),
                    salary_max=_amount(item.get("salary_max")),
                    salary_currency=None,
                    salary_period=None,
                    posted_at=from_epoch_s(item.get("epoch")),
                    posted_at_field="remoteok.epoch" if item.get("epoch") else None,
                    source_url=item.get("url") or url,
                    raw={key: item.get(key) for key in ("id", "epoch", "tags", "location")},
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


remoteok = RemoteOkSource()
__all__ = ["RemoteOkSource", "remoteok", "EmploymentType"]
