"""Model registry - importing this module registers all tables on Base.metadata."""

from app.models.audit import AuditLog
from app.models.chat import Conversation, Message, SearchFilterState
from app.models.job import (
    BackgroundJob,
    Company,
    Job,
    JobRequirement,
    JobSource,
    Match,
    SavedJob,
    SearchRun,
    SourceCompany,
)
from app.models.resume import ProfileItem, Resume, ResumeDocument, ResumeSkill
from app.models.tailoring import TailoredResume, TailoringEdit
from app.models.user import AuthSession, CandidateProfile, User

__all__ = [
    "AuditLog",
    "AuthSession",
    "BackgroundJob",
    "CandidateProfile",
    "Company",
    "Conversation",
    "Job",
    "JobRequirement",
    "JobSource",
    "Match",
    "Message",
    "ProfileItem",
    "Resume",
    "ResumeDocument",
    "ResumeSkill",
    "SavedJob",
    "SearchFilterState",
    "SearchRun",
    "SourceCompany",
    "TailoredResume",
    "TailoringEdit",
    "User",
]
