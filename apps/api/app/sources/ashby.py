"""Ashby job board API (public, no auth).

The board payload includes `publishedAt`, `isListed`, `workplaceType` and
`applyUrl`. Unlisted posts must be filtered out - they are not public vacancies.
"""

from __future__ import annotations

import time

from app.core.http import get_client
from app.models.enums import EmploymentType, JobKind, WorkplaceType
from app.services.jobs.text import clean_html, html_to_text
from app.sources.base import (
    BoardPage,
    CompanyRef,
    RawJob,
    VerificationResult,
    infer_employment,
    parse_iso,
)

BASE = "https://api.ashbyhq.com/posting-api/job-board"
_CACHE_TTL = 300.0
_board_cache: dict[str, tuple[float, set[str]]] = {}

_WORKPLACE = {
    "remote": WorkplaceType.remote.value,
    "hybrid": WorkplaceType.hybrid.value,
    "onsite": WorkplaceType.onsite.value,
    "on-site": WorkplaceType.onsite.value,
}


def _compensation(item: dict) -> dict:
    comp = item.get("compensation") or {}
    if not isinstance(comp, dict):
        return {}
    summary = comp.get("compensationTierSummary") or ""
    # Only structured numeric ranges are trusted; free-text summaries are ignored.
    tiers = comp.get("summaryComponents") or []
    for tier in tiers:
        if not isinstance(tier, dict):
            continue
        minimum, maximum = tier.get("minValue"), tier.get("maxValue")
        if minimum is None and maximum is None:
            continue
        return {
            "min": float(minimum) if minimum is not None else None,
            "max": float(maximum) if maximum is not None else None,
            "currency": (tier.get("currencyCode") or "").upper() or None,
            "period": (tier.get("interval") or "").lower() or None,
        }
    if summary:
        return {}
    return {}


class AshbySource:
    key = "ashby"
    display_name = "Ashby"
    kind = JobKind.ats_board
    base_url = BASE
    attribution = "Job data from Ashby job boards, published by the hiring companies."

    async def _fetch_raw(self, token: str) -> list[dict]:
        response = await get_client().get(
            f"{BASE}/{token}?includeCompensation=true"
        )
        if response.status_code == 404:
            raise LookupError(f"Ashby board '{token}' not found")
        response.raise_for_status()
        payload = response.json()
        jobs = payload.get("jobs") if isinstance(payload, dict) else payload
        return jobs or []

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        raw_jobs = await self._fetch_raw(company.token)
        jobs: list[RawJob] = []
        for item in raw_jobs:
            if item.get("isListed") is False:
                continue
            location = item.get("location")
            secondary = [s.get("location") for s in item.get("secondaryLocations") or []
                         if isinstance(s, dict) and s.get("location")]
            workplace = _WORKPLACE.get(str(item.get("workplaceType", "")).lower())
            if workplace is None:
                workplace = WorkplaceType.remote.value if item.get("isRemote") else (
                    WorkplaceType.onsite.value if location else WorkplaceType.unknown.value
                )
            comp = _compensation(item)
            description_html = clean_html(item.get("descriptionHtml") or "")
            description_text = item.get("descriptionPlain") or html_to_text(description_html)
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=str(item.get("id")),
                    title=item.get("title") or "Untitled role",
                    company_name=company.name,
                    application_url=item.get("applyUrl") or item.get("jobUrl") or "",
                    description_html=description_html,
                    description_text=description_text,
                    location_raw=location,
                    locations=[{"name": loc} for loc in [location, *secondary] if loc],
                    workplace_type=workplace,
                    employment_type=infer_employment(
                        item.get("title", ""), None, item.get("employmentType")
                    ),
                    salary_min=comp.get("min"),
                    salary_max=comp.get("max"),
                    salary_currency=comp.get("currency"),
                    salary_period=comp.get("period"),
                    posted_at=parse_iso(item.get("publishedAt")),
                    posted_at_field="ashby.publishedAt" if item.get("publishedAt") else None,
                    source_url=item.get("jobUrl"),
                    raw={k: item.get(k) for k in ("id", "publishedAt", "isListed", "jobUrl",
                                                  "applyUrl", "employmentType", "workplaceType",
                                                  "isRemote", "department", "team")},
                )
            )
        _board_cache[company.token] = (time.monotonic(), {j.external_id for j in jobs})
        return BoardPage(jobs=jobs)

    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult:
        if company is None:
            return VerificationResult("unverified", "none", "board token unknown")
        ids = None
        cached = _board_cache.get(company.token)
        if cached and (time.monotonic() - cached[0]) < _CACHE_TTL:
            ids = cached[1]
        if ids is None:
            try:
                jobs = await self._fetch_raw(company.token)
                ids = {str(j.get("id")) for j in jobs if j.get("isListed") is not False}
                _board_cache[company.token] = (time.monotonic(), ids)
            except Exception as exc:  # noqa: BLE001
                return VerificationResult("unverified", "request_failed", type(exc).__name__)
        if external_id in ids:
            return VerificationResult("open", "board_api_present",
                                      "Listed on the employer's live Ashby board")
        return VerificationResult("closed", "board_api_absent",
                                  "Posting is no longer listed on the Ashby board")


ashby = AshbySource()
__all__ = ["AshbySource", "ashby", "EmploymentType"]
