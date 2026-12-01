"""Resume parsing and document modelling."""

from app.services.resume.blocks import Block, DocumentLayout, PageGeometry, TextRun
from app.services.resume.parser import (
    ParseOutcome,
    ResumeError,
    UnreadableDocument,
    UnsupportedFormat,
    detect_format,
    ingest_resume,
)
from app.services.resume.profile import ParsedItem, ParsedProfile, ParsedSkill, build_profile

__all__ = [
    "Block", "DocumentLayout", "PageGeometry", "TextRun", "ParseOutcome", "ResumeError",
    "UnreadableDocument", "UnsupportedFormat", "detect_format", "ingest_resume",
    "ParsedItem", "ParsedProfile", "ParsedSkill", "build_profile",
]
