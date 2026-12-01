"""Greenhouse job boards (public, no auth).

Verified behaviour (2026-11): the board endpoint returns `first_published` and
`updated_at`, and the single-job endpoint returns 404 for removed requisitions -
our authoritative closure signal.
"""

from __future__ import annotations

from app.core.http import get_client
from app.models.enums import EmploymentType, JobKind, WorkplaceType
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

BASE = "https://boards-api.greenhouse.io/v1/boards"


class GreenhouseSource:
    key = "greenhouse"
    display_name = "Greenhouse"
    kind = JobKind.ats_board
    base_url = BASE
    attribution = "Job data from Greenhouse job boards, published by the hiring companies."

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        url = f"{BASE}/{company.token}/jobs?content=true"
        response = await get_client().get(url)
        if response.status_code == 404:
            raise LookupError(f"Greenhouse board '{company.token}' not found")
        response.raise_for_status()
        payload = response.json()

        jobs: list[RawJob] = []
        for item in payload.get("jobs", []):
            location = (item.get("location") or {}).get("name")
            content = item.get("content") or ""
            description_html = clean_html(content)
            description_text = html_to_text(content)
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=str(item.get("id")),
                    title=item.get("title") or "Untitled role",
                    company_name=item.get("company_name") or company.name,
                    application_url=item.get("absolute_url") or "",
                    description_html=description_html,
                    description_text=description_text,
                    location_raw=location,
                    locations=[{"name": location}] if location else [],
                    workplace_type=infer_workplace(location),
                    employment_type=infer_employment(item.get("title", "")),
                    posted_at=parse_iso(item.get("first_published")),
                    posted_at_field="greenhouse.first_published"
                    if item.get("first_published") else None,
                    source_updated_at=parse_iso(item.get("updated_at")),
                    source_url=item.get("absolute_url"),
                    raw={k: item.get(k) for k in
                         ("id", "internal_job_id", "requisition_id", "education",
                          "first_published", "updated_at", "absolute_url", "metadata")},
                )
            )
        return BoardPage(jobs=jobs, etag=response.headers.get("etag"))

    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult:
        if company is None:
            return VerificationResult("unverified", "none", "board token unknown")
        url = f"{BASE}/{company.token}/jobs/{external_id}"
        try:
            response = await get_client().get(url, timeout=8.0)
        except Exception as exc:  # noqa: BLE001
            return VerificationResult("unverified", "request_failed", type(exc).__name__)
        if response.status_code == 200:
            return VerificationResult("open", "board_api_200",
                                      "Present on the employer's live Greenhouse board")
        if response.status_code in (404, 410):
            return VerificationResult("closed", "board_api_404",
                                      "Requisition no longer exists on the employer board")
        return VerificationResult("unverified", f"http_{response.status_code}",
                                  "Provider did not give a definitive answer")


greenhouse = GreenhouseSource()

__all__ = ["GreenhouseSource", "greenhouse", "EmploymentType", "WorkplaceType"]
