"""Job, company, source, match and search schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class SourceOut(ORMModel):
    key: str
    display_name: str
    kind: str
    base_url: str | None = None
    attribution_text: str | None = None
    enabled: bool = True
    last_sync_at: datetime | None = None
    health: dict = Field(default_factory=dict)
    authoritative: bool = False
    companies: int = 0
    jobs: int = 0


class CompanyOut(ORMModel):
    id: uuid.UUID
    name: str
    domain: str | None = None
    logo_url: str | None = None


class MatchOut(ORMModel):
    score: int
    subscores: dict = Field(default_factory=dict)
    eligibility: str
    score_cap_applied: int = 100
    cap_reason: str | None = None
    matching_skills: list = Field(default_factory=list)
    missing_skills: list = Field(default_factory=list)
    relevant_experience: list = Field(default_factory=list)
    concerns: list = Field(default_factory=list)
    explanation: str = ""
    rank: int = 0


class JobOut(BaseModel):
    id: uuid.UUID
    title: str
    company: CompanyOut
    source: dict[str, Any]
    location: str | None = None
    workplace_type: str = "unknown"
    employment_type: str = "unknown"
    status: str
    posted_at: datetime | None = None
    first_seen_at: datetime | None = None
    last_verified_at: datetime | None = None
    verification_method: str | None = None
    salary: dict[str, Any] | None = None
    apply_url: str
    source_url: str | None = None
    description_excerpt: str = ""
    description_html: str | None = None
    description_text: str | None = None
    requirements: dict[str, Any] | None = None
    match: MatchOut | None = None
    saved: bool = False


class SearchRequest(BaseModel):
    filters: dict[str, Any] | None = None
    filters_version: int | None = None
    conversation_id: uuid.UUID | None = None
    limit: int = Field(default=20, ge=1, le=50)
    verify_top: int = Field(default=24, ge=0, le=120)


class SearchItem(BaseModel):
    job: JobOut
    match: MatchOut


class SearchResponse(BaseModel):
    run_id: uuid.UUID
    requested: int
    returned: int
    verified: int
    unverified_available: int
    shortfall_reason: str | None = None
    relaxed: list[str] = Field(default_factory=list)
    duration_ms: int = 0
    source_status: list[dict] = Field(default_factory=list)
    items: list[SearchItem] = Field(default_factory=list)


class SearchRunOut(ORMModel):
    id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    filters_snapshot: dict = Field(default_factory=dict)
    candidate_count: int = 0
    verified_count: int = 0
    unverified_count: int = 0
    returned_count: int = 0
    source_status: list = Field(default_factory=list)
    shortfall_reason: str | None = None
    duration_ms: int = 0
    created_at: datetime


class SavedJobIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class SavedJobOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    note: str | None = None
    job: JobOut


class FacetValue(BaseModel):
    value: str
    count: int


class FacetsOut(BaseModel):
    role_family: list[FacetValue] = Field(default_factory=list)
    workplace_type: list[FacetValue] = Field(default_factory=list)
    employment_type: list[FacetValue] = Field(default_factory=list)
    location: list[FacetValue] = Field(default_factory=list)
    total: int = 0


class LocationCityOut(BaseModel):
    name: str
    count: int = 0


class LocationStateOut(BaseModel):
    name: str
    count: int = 0
    cities: list[LocationCityOut] = Field(default_factory=list)


class LocationCountryOut(BaseModel):
    code: str
    name: str
    count: int = 0
    states: list[LocationStateOut] = Field(default_factory=list)
    cities: list[LocationCityOut] = Field(default_factory=list)


class LocationOptionsOut(BaseModel):
    countries: list[LocationCountryOut] = Field(default_factory=list)
    remote_count: int = 0
    total: int = 0


class BrowseResponse(BaseModel):
    items: list[JobOut] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 24
    pages: int = 0
    has_more: bool = False
    filters: dict[str, Any] = Field(default_factory=dict)
