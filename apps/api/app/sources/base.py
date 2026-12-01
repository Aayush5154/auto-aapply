"""Source adapter contract.

Adding a provider = one module implementing this interface + a registry entry.
Nothing in search, ranking, verification or the UI needs to change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Protocol

from app.models.enums import EmploymentType, JobKind, WorkplaceType


@dataclass
class CompanyRef:
    token: str
    name: str
    domain: str | None = None


@dataclass
class RawJob:
    source_key: str
    external_id: str
    title: str
    company_name: str
    application_url: str
    description_html: str = ""
    description_text: str = ""
    location_raw: str | None = None
    locations: list[dict] = field(default_factory=list)
    workplace_type: str = WorkplaceType.unknown.value
    employment_type: str = EmploymentType.unknown.value
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    posted_at: datetime | None = None
    posted_at_field: str | None = None
    source_updated_at: datetime | None = None
    source_url: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class BoardPage:
    jobs: list[RawJob]
    etag: str | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class VerificationResult:
    status: Literal["open", "closed", "unverified"]
    method: str
    detail: str = ""
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class JobSource(Protocol):
    key: str
    display_name: str
    kind: JobKind
    base_url: str
    attribution: str | None

    async def fetch_board(self, company: CompanyRef) -> BoardPage: ...
    async def verify(self, company: CompanyRef | None, external_id: str,
                     application_url: str) -> VerificationResult: ...


# --- shared inference helpers (never fabricate: only classify what is present) ---

_REMOTE_RE = re.compile(r"\b(remote|anywhere|distributed|work from home|wfh)\b", re.I)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.I)
_INTERN_RE = re.compile(r"\b(intern|internship|trainee|co-?op|graduate)\b", re.I)
_PARTTIME_RE = re.compile(r"\b(part[- ]time)\b", re.I)
_CONTRACT_RE = re.compile(r"\b(contract|contractor|freelance|temporary)\b", re.I)


def infer_workplace(location: str | None, *extra: str | None) -> str:
    haystack = " ".join(x for x in (location, *extra) if x) or ""
    if _HYBRID_RE.search(haystack):
        return WorkplaceType.hybrid.value
    if _REMOTE_RE.search(haystack):
        return WorkplaceType.remote.value
    if location and location.strip():
        return WorkplaceType.onsite.value
    return WorkplaceType.unknown.value


def infer_employment(title: str, commitment: str | None = None,
                     explicit: str | None = None) -> str:
    if explicit:
        raw = explicit.lower().replace(" ", "").replace("-", "").replace("_", "")
        mapping = {
            "fulltime": EmploymentType.full_time.value,
            "parttime": EmploymentType.part_time.value,
            "intern": EmploymentType.internship.value,
            "internship": EmploymentType.internship.value,
            "contract": EmploymentType.contract.value,
            "contractor": EmploymentType.contract.value,
            "temporary": EmploymentType.temporary.value,
        }
        if raw in mapping:
            return mapping[raw]
    haystack = f"{title} {commitment or ''}"
    if _INTERN_RE.search(haystack):
        return EmploymentType.internship.value
    if _PARTTIME_RE.search(haystack):
        return EmploymentType.part_time.value
    if _CONTRACT_RE.search(haystack):
        return EmploymentType.contract.value
    if commitment and "full" in commitment.lower():
        return EmploymentType.full_time.value
    return EmploymentType.unknown.value


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def from_epoch_ms(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value) / 1000.0, tz=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def from_epoch_s(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


__all__ = [
    "BoardPage",
    "CompanyRef",
    "JobSource",
    "RawJob",
    "VerificationResult",
    "from_epoch_ms",
    "from_epoch_s",
    "infer_employment",
    "infer_workplace",
    "parse_iso",
]
