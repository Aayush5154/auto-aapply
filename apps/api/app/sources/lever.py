"""Lever postings API (public, no auth).

`createdAt` is epoch milliseconds. Postings removed from the board disappear from
the array, which we treat as closure after a second consecutive miss.
"""

from __future__ import annotations

import time

from app.core.http import get_client
from app.models.enums import JobKind
from app.services.jobs.text import clean_html, html_to_text
from app.sources.base import (
    BoardPage,
    CompanyRef,
    RawJob,
    VerificationResult,
    from_epoch_ms,
    infer_employment,
    infer_workplace,
)

BASE = "https://api.lever.co/v0/postings"
_CACHE_TTL = 300.0
_board_cache: dict[str, tuple[float, set[str]]] = {}


def _salary(posting: dict) -> dict:
    """Only read a range the provider actually publishes. Never estimate."""
    raw = posting.get("salaryRange") or {}
    if not isinstance(raw, dict):
        return {}
    minimum, maximum = raw.get("min"), raw.get("max")
    if minimum is None and maximum is None:
        return {}
    interval = (raw.get("interval") or "").lower()
    period = {"per-hour": "hour", "per-month": "month", "per-year": "year"}.get(interval)
    return {
        "min": float(minimum) if minimum is not None else None,
        "max": float(maximum) if maximum is not None else None,
        "currency": (raw.get("currency") or "").upper() or None,
        "period": period,
    }


class LeverSource:
    key = "lever"
    display_name = "Lever"
    kind = JobKind.ats_board
    base_url = BASE
    attribution = "Job data from Lever job boards, published by the hiring companies."

    async def _fetch_raw(self, token: str) -> list[dict]:
        response = await get_client().get(f"{BASE}/{token}?mode=json")
        if response.status_code == 404:
            raise LookupError(f"Lever board '{token}' not found")
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, list) else []

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        postings = await self._fetch_raw(company.token)
        jobs: list[RawJob] = []
        for item in postings:
            categories = item.get("categories") or {}
            location = categories.get("location")
            all_locations = categories.get("allLocations") or []
            description_html = clean_html(item.get("description") or "")
            description_text = item.get("descriptionPlain") or html_to_text(description_html)
            salary = _salary(item)
            jobs.append(
                RawJob(
                    source_key=self.key,
                    external_id=str(item.get("id")),
                    title=item.get("text") or "Untitled role",
                    company_name=company.name,
                    application_url=item.get("applyUrl") or item.get("hostedUrl") or "",
                    description_html=description_html,
                    description_text=description_text,
                    location_raw=location,
                    locations=[{"name": loc} for loc in all_locations] or (
                        [{"name": location}] if location else []
                    ),
                    workplace_type=infer_workplace(location, item.get("workplaceType")),
                    employment_type=infer_employment(
                        item.get("text", ""), categories.get("commitment")
                    ),
                    salary_min=salary.get("min"),
                    salary_max=salary.get("max"),
                    salary_currency=salary.get("currency"),
                    salary_period=salary.get("period"),
                    posted_at=from_epoch_ms(item.get("createdAt")),
                    posted_at_field="lever.createdAt" if item.get("createdAt") else None,
                    source_url=item.get("hostedUrl"),
                    raw={k: item.get(k) for k in ("id", "createdAt", "hostedUrl", "applyUrl",
                                                  "categories", "workplaceType", "salaryRange")},
                )
            )
        _board_cache[company.token] = (time.monotonic(), {j.external_id for j in jobs})
        return BoardPage(jobs=jobs)

    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult:
        if company is None:
            return VerificationResult("unverified", "none", "board token unknown")
        cached = _board_cache.get(company.token)
        ids: set[str] | None = None
        if cached and (time.monotonic() - cached[0]) < _CACHE_TTL:
            ids = cached[1]
        if ids is None:
            try:
                postings = await self._fetch_raw(company.token)
                ids = {str(p.get("id")) for p in postings}
                _board_cache[company.token] = (time.monotonic(), ids)
            except Exception as exc:  # noqa: BLE001
                return VerificationResult("unverified", "request_failed", type(exc).__name__)
        if external_id in ids:
            return VerificationResult("open", "board_api_present",
                                      "Present on the employer's live Lever board")
        return VerificationResult("closed", "board_api_absent",
                                  "Posting is no longer published on the Lever board")


lever = LeverSource()
