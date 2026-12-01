"""We Work Remotely category RSS feeds (public, no key).

Each category feed carries the most recent remote listings; overlapping items are
deduped by link. Items older than 60 days are dropped so the index stays fresh.
Verification is the conservative aggregator check.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from lxml import etree

from app.core.http import get_client, safe_fetch
from app.models.enums import EmploymentType, JobKind
from app.services.jobs.text import clean_html, html_to_text
from app.sources.base import (
    BoardPage,
    CompanyRef,
    RawJob,
    VerificationResult,
)

BASE = "https://weworkremotely.com"
FEEDS = (
    "remote-programming-jobs",
    "remote-full-stack-programming-jobs",
    "remote-back-end-programming-jobs",
    "remote-front-end-programming-jobs",
    "remote-devops-sysadmin-jobs",
    "remote-design-jobs",
    "remote-management-and-finance-jobs",
    "remote-sales-and-marketing-jobs",
    "remote-product-jobs",
    "remote-customer-support-jobs",
)
MAX_AGE_DAYS = 60


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _split_company(title: str) -> tuple[str, str]:
    """WWR item titles are "Company: Role"."""
    company, sep, role = title.partition(": ")
    if sep and role.strip() and len(company) <= 80:
        return company.strip(), role.strip()
    return "Unknown company", title.strip()


class WeWorkRemotelySource:
    key = "weworkremotely"
    display_name = "We Work Remotely"
    kind = JobKind.aggregator
    base_url = BASE
    attribution = ("Remote job listings from We Work Remotely (weworkremotely.com). "
                   "Visit the original posting to apply.")

    async def _fetch_feed(self, slug: str) -> bytes | None:
        try:
            response = await get_client().get(f"{BASE}/categories/{slug}.rss")
        except Exception:  # noqa: BLE001 - one dead category must not break the feed
            return None
        if response.status_code >= 400:
            return None
        return response.content

    async def fetch_board(self, company: CompanyRef) -> BoardPage:
        payloads = await asyncio.gather(*(self._fetch_feed(slug) for slug in FEEDS))
        cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for payload in payloads:
            if not payload:
                continue
            try:
                root = etree.fromstring(payload, parser=etree.XMLParser(recover=True))
            except etree.XMLSyntaxError:
                continue
            if root is None:
                continue
            for item in root.iter("item"):
                link = (item.findtext("link") or "").strip()
                if not link or link in seen:
                    continue
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                posted_at = _parse_date(item.findtext("pubDate"))
                if posted_at is not None and posted_at < cutoff:
                    continue
                seen.add(link)
                company_name, role = _split_company(title)
                region = (item.findtext("region") or "").strip() or "Remote"
                description_html = clean_html(item.findtext("description") or "")
                jobs.append(
                    RawJob(
                        source_key=self.key,
                        external_id=link,
                        title=role,
                        company_name=company_name,
                        application_url=link,
                        description_html=description_html,
                        description_text=html_to_text(description_html),
                        location_raw=region,
                        locations=[{"name": region}],
                        workplace_type="remote",
                        employment_type="unknown",
                        posted_at=posted_at,
                        posted_at_field="weworkremotely.pubDate" if posted_at else None,
                        source_url=link,
                        raw={
                            "link": link,
                            "region": region,
                            "category": (item.findtext("category") or "").strip() or None,
                            "pubDate": item.findtext("pubDate"),
                        },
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


weworkremotely = WeWorkRemotelySource()
__all__ = ["WeWorkRemotelySource", "weworkremotely", "EmploymentType"]
