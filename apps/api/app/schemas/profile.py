"""Candidate profile and profile-item schemas."""

from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class CandidateProfileOut(ORMModel):
    user_id: uuid.UUID
    headline: str | None = None
    summary: str | None = None
    current_location: str | None = None
    preferred_locations: list = Field(default_factory=list)
    work_modes: list = Field(default_factory=list)
    job_types: list = Field(default_factory=list)
    graduation_year: int | None = None
    degree_level: str = "unknown"
    field_of_study: str | None = None
    institution: str | None = None
    total_experience_months: int = 0
    links: dict = Field(default_factory=dict)
    phone: str | None = None
    expected_stipend_min: int | None = None


class CandidateProfileUpdate(BaseModel):
    headline: str | None = Field(default=None, max_length=200)
    summary: str | None = None
    current_location: str | None = Field(default=None, max_length=200)
    preferred_locations: list[str] | None = None
    work_modes: list[str] | None = None
    job_types: list[str] | None = None
    graduation_year: int | None = Field(default=None, ge=1980, le=2040)
    degree_level: str | None = None
    field_of_study: str | None = Field(default=None, max_length=200)
    institution: str | None = Field(default=None, max_length=240)
    total_experience_months: int | None = Field(default=None, ge=0, le=720)
    links: dict[str, str] | None = None
    phone: str | None = Field(default=None, max_length=40)
    expected_stipend_min: int | None = Field(default=None, ge=0)


class ProfileItemOut(ORMModel):
    id: uuid.UUID
    resume_id: uuid.UUID
    kind: str
    title: str | None = None
    organization: str | None = None
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False
    bullets: list = Field(default_factory=list)
    technologies: list = Field(default_factory=list)
    url: str | None = None
    description: str | None = None
    sort_order: int = 0
    confidence: float = 0.8
    is_user_edited: bool = False


class ProfileItemUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=240)
    organization: str | None = Field(default=None, max_length=240)
    location: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None
    bullets: list[dict] | list[str] | None = None
    technologies: list[str] | None = None
    url: str | None = Field(default=None, max_length=500)
    description: str | None = None


class SkillOut(BaseModel):
    id: uuid.UUID | None = None
    raw_name: str
    canonical_name: str
    category: str = "other"
    source: str = "parsed"


class SkillCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
