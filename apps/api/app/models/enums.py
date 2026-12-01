"""Enumerations shared by models, schemas and services."""

from enum import StrEnum


class SourceFormat(StrEnum):
    pdf = "pdf"
    docx = "docx"


class ParseStatus(StrEnum):
    pending = "pending"
    parsing = "parsing"
    parsed = "parsed"
    needs_review = "needs_review"
    failed = "failed"


class FidelityClass(StrEnum):
    high = "high"
    medium = "medium"
    low = "low"


class ProfileItemKind(StrEnum):
    education = "education"
    experience = "experience"
    internship = "internship"
    project = "project"
    certification = "certification"
    achievement = "achievement"
    award = "award"
    publication = "publication"
    volunteer = "volunteer"


class SkillCategory(StrEnum):
    language = "language"
    framework = "framework"
    database = "database"
    cloud = "cloud"
    tool = "tool"
    soft = "soft"
    domain = "domain"
    other = "other"


class JobStatus(StrEnum):
    open = "open"
    closed = "closed"
    unverified = "unverified"
    stale = "stale"


class WorkplaceType(StrEnum):
    remote = "remote"
    hybrid = "hybrid"
    onsite = "onsite"
    unknown = "unknown"


class EmploymentType(StrEnum):
    internship = "internship"
    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    temporary = "temporary"
    unknown = "unknown"


class Eligibility(StrEnum):
    eligible = "eligible"
    potentially_eligible = "potentially_eligible"
    not_eligible = "not_eligible"
    insufficient_information = "insufficient_information"


class DegreeLevel(StrEnum):
    high_school = "high_school"
    associate = "associate"
    bachelor = "bachelor"
    master = "master"
    doctorate = "doctorate"
    unknown = "unknown"


class MessageRole(StrEnum):
    user = "user"
    assistant = "assistant"
    system = "system"
    tool = "tool"


class TailoringStatus(StrEnum):
    draft = "draft"
    pending_approval = "pending_approval"
    generating = "generating"
    ready = "ready"
    failed = "failed"
    rejected = "rejected"


class TailoringStrategy(StrEnum):
    docx_surgical = "docx_surgical"
    pdf_patch = "pdf_patch"
    pdf_rebuild = "pdf_rebuild"
    html_rebuild = "html_rebuild"


class EditType(StrEnum):
    rephrase = "rephrase"
    reorder = "reorder"
    emphasise = "emphasise"
    keyword_align = "keyword_align"
    ats_cleanup = "ats_cleanup"
    summary_rewrite = "summary_rewrite"


class EditStatus(StrEnum):
    proposed = "proposed"
    accepted = "accepted"
    rejected = "rejected"
    blocked = "blocked"


class JobKind(StrEnum):
    ats_board = "ats_board"
    aggregator = "aggregator"
    company_page = "company_page"
    fixture = "fixture"


class RunStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"
