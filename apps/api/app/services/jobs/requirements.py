"""Structured job requirements extracted from a job description.

Deterministic by default; an LLM extractor can refine the same schema when a
provider is configured. Missing information stays missing - we never guess a
salary, a graduation year or an experience bar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.enums import DegreeLevel
from app.services.skills import extract_skills

_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|to|–)?\s*(\d{1,2})?\s*\+?\s*years?",
    re.I,
)
_MONTHS_RE = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|to|–)?\s*(\d{1,2})?\s*\+?\s*months?", re.I)
_MIN_YEARS_RE = re.compile(
    r"(?:at least|minimum(?: of)?|min\.?|no less than)\s*(\d{1,2})\+?\s*years?", re.I
)
_MAX_EXPERIENCE_RE = re.compile(
    r"(?:no more than|up to|less than|under|maximum(?: of)?|max\.?|upto)\s*(\d{1,2})\s*(years?|months?)",
    re.I,
)
_GRAD_RE = re.compile(
    r"(?:graduat\w*|class of|batch of|passing out|pass out)[^\n.]{0,40}?\b(20\d{2})\b", re.I
)
_YEAR_RANGE_RE = re.compile(r"\b(20\d{2})\s*(?:-|–|to)\s*(20\d{2})\b")
_DEGREE_PATTERNS = [
    (re.compile(r"\b(ph\.?d|doctorate|doctoral)\b", re.I), DegreeLevel.doctorate),
    (re.compile(r"\b(m\.?tech|m\.?s\.?|master'?s?|mba|m\.?sc|mca)\b", re.I), DegreeLevel.master),
    (re.compile(r"\b(b\.?tech|b\.?e\.?|bachelor'?s?|b\.?s\.?|b\.?sc|bca|undergraduate)\b", re.I),
     DegreeLevel.bachelor),
    (re.compile(r"\b(diploma|associate)\b", re.I), DegreeLevel.associate),
]
_PREFERRED_RE = re.compile(r"\b(preferred|nice[- ]to[- ]have|bonus|plus|desirable|good to have)\b", re.I)
_INTERN_RE = re.compile(r"\b(intern|internship|trainee|co-?op)\b", re.I)
_SENIOR_RE = re.compile(r"\b(senior|staff|principal|lead|head of|director|vp)\b", re.I)
_JUNIOR_RE = re.compile(r"\b(junior|entry[- ]level|new grad|graduate|fresher|associate)\b", re.I)


@dataclass
class Requirements:
    skills_required: list[str] = field(default_factory=list)
    skills_preferred: list[str] = field(default_factory=list)
    min_years: float | None = None
    max_years: float | None = None
    degree_level: str = DegreeLevel.unknown.value
    graduation_years: list[int] = field(default_factory=list)
    seniority: str | None = None
    is_internship: bool = False
    extraction_method: str = "heuristic"

    def to_dict(self) -> dict:
        return {
            "skills_required": self.skills_required,
            "skills_preferred": self.skills_preferred,
            "min_years": self.min_years,
            "max_years": self.max_years,
            "degree_level": self.degree_level,
            "graduation_years": self.graduation_years,
            "seniority": self.seniority,
            "is_internship": self.is_internship,
            "extraction_method": self.extraction_method,
        }


def _preferred_windows(text: str) -> list[tuple[int, int]]:
    windows: list[tuple[int, int]] = []
    for match in _PREFERRED_RE.finditer(text):
        windows.append((max(0, match.start() - 120), min(len(text), match.end() + 600)))
    return windows


def extract_requirements(title: str, description: str) -> Requirements:
    text = f"{title}\n{description or ''}"
    lowered = text.lower()

    windows = _preferred_windows(text)
    required: list[str] = []
    preferred: list[str] = []
    for hit in extract_skills(text, limit=60):
        in_preferred = any(start <= hit.start <= end for start, end in windows)
        (preferred if in_preferred else required).append(hit.canonical)

    # De-duplicate while preserving order.
    required = list(dict.fromkeys(required))
    preferred = [s for s in dict.fromkeys(preferred) if s not in required]

    req = Requirements(
        skills_required=required[:20],
        skills_preferred=preferred[:15],
        is_internship=bool(_INTERN_RE.search(title)),
    )

    max_match = _MAX_EXPERIENCE_RE.search(text)
    if max_match:
        value = float(max_match.group(1))
        unit = max_match.group(2).lower()
        req.max_years = value / 12.0 if unit.startswith("month") else value

    min_years: float | None = None
    explicit_min = _MIN_YEARS_RE.search(text)
    if explicit_min:
        min_years = float(explicit_min.group(1))
    else:
        # Prefer an experience-section sentence to avoid matching "founded 2012".
        exp_region = _experience_region(text)
        years_match = _YEARS_RE.search(exp_region) if exp_region else None
        months_match = _MONTHS_RE.search(exp_region) if exp_region else None
        if years_match:
            candidate = float(years_match.group(1))
            # "1-3 years" -> minimum 1
            if candidate <= 20:
                min_years = candidate
        elif months_match:
            candidate = float(months_match.group(1))
            if candidate <= 36:
                min_years = round(candidate / 12.0, 2)

    if req.is_internship:
        # Internships rarely require prior professional years; "0-1 years" is noise.
        if min_years is not None and min_years <= 0:
            min_years = None
        if min_years is not None and min_years >= 3:
            min_years = None

    req.min_years = min_years

    for pattern, level in _DEGREE_PATTERNS:
        if pattern.search(text):
            req.degree_level = level.value
            break

    years: list[int] = []
    for match in _GRAD_RE.finditer(text):
        years.append(int(match.group(1)))
    for match in _YEAR_RANGE_RE.finditer(text):
        if _GRAD_RE.search(text[max(0, match.start() - 80): match.end() + 40]) or "batch" in lowered:
            years.extend([int(match.group(1)), int(match.group(2))])
    req.graduation_years = sorted(set(y for y in years if 2020 <= y <= 2035))

    if req.is_internship:
        req.seniority = "intern"
    elif _SENIOR_RE.search(title):
        req.seniority = "senior"
    elif _JUNIOR_RE.search(title):
        req.seniority = "junior"

    return req


def _experience_region(text: str) -> str:
    """Return the chunk around 'experience' to look for year requirements."""
    match = re.search(r"experience", text, re.I)
    if not match:
        return text[:4000]
    start = max(0, match.start() - 400)
    end = min(len(text), match.end() + 400)
    return text[start:end]
