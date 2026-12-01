"""Deterministic job/candidate scoring.

No LLM touches the number. Every component is computed from stored facts and
the weights documented in the architecture, so a score is reproducible and
explainable. Eligibility is computed independently of the score and applied as a
cap, preventing "92% skills match" from masking an unmet hard requirement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.models.enums import DegreeLevel, Eligibility, EmploymentType, JobStatus, WorkplaceType
from app.services.jobs.families import role_family_for
from app.services.jobs.requirements import Requirements

WEIGHTS = {"skills": 40, "experience": 20, "education": 15, "location": 15, "role_type": 10}

CAPS = {
    Eligibility.eligible: 100,
    Eligibility.potentially_eligible: 75,
    Eligibility.not_eligible: 35,
    Eligibility.insufficient_information: 60,
}

_DEGREE_RANK = {
    DegreeLevel.unknown.value: 0,
    DegreeLevel.high_school.value: 1,
    DegreeLevel.associate.value: 2,
    DegreeLevel.bachelor.value: 3,
    DegreeLevel.master.value: 4,
    DegreeLevel.doctorate.value: 5,
}

_COUNTRY_HINTS = {
    "india": ("india", "bengaluru", "bangalore", "mumbai", "pune", "delhi", "hyderabad",
              "chennai", "noida", "gurgaon", "gurugram", "kolkata", "ahmedabad"),
    "united states": ("united states", "usa", "u.s.", "new york", "san francisco", "seattle",
                      "austin", "boston", "chicago", "remote - us"),
    "united kingdom": ("united kingdom", "uk", "london", "manchester", "edinburgh"),
    "canada": ("canada", "toronto", "vancouver", "montreal"),
    "germany": ("germany", "berlin", "munich", "hamburg"),
    "singapore": ("singapore",),
    "australia": ("australia", "sydney", "melbourne"),
    "uae": ("uae", "dubai", "abu dhabi"),
}


@dataclass
class CandidateContext:
    skills: set[str] = field(default_factory=set)
    experience_months: int = 0
    graduation_year: int | None = None
    degree_level: str = DegreeLevel.unknown.value
    locations: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)
    job_types: list[str] = field(default_factory=list)
    role_families: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)


@dataclass
class ScoreResult:
    score: int
    subscores: dict
    eligibility: str
    cap_applied: int
    cap_reason: str
    matching_skills: list[str]
    missing_skills: list[str]
    relevant_experience: list[dict]
    concerns: list[str]
    explanation: str

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "subscores": self.subscores,
            "eligibility": self.eligibility,
            "cap_applied": self.cap_applied,
            "cap_reason": self.cap_reason,
            "matching_skills": self.matching_skills,
            "missing_skills": self.missing_skills,
            "relevant_experience": self.relevant_experience,
            "concerns": self.concerns,
            "explanation": self.explanation,
        }


def _role_family(title: str) -> str:
    return role_family_for(title)


def _country_of(text: str) -> str | None:
    lowered = (text or "").lower()
    for country, hints in _COUNTRY_HINTS.items():
        if any(hint in lowered for hint in hints):
            return country
    return None


def _norm_location(value: str) -> str:
    return re.sub(r"[^a-z\s]", " ", (value or "").lower()).strip()


def _skill_component(required: list[str], preferred: list[str], candidate: set[str]) -> tuple[float, list, list]:
    cand = {s.lower() for s in candidate}
    req = [s for s in dict.fromkeys(required)]
    pref = [s for s in dict.fromkeys(preferred) if s not in req]
    req_lower = {s.lower(): s for s in req}
    pref_lower = {s.lower(): s for s in pref}

    matched_req = [req_lower[s] for s in req_lower if s in cand]
    matched_pref = [pref_lower[s] for s in pref_lower if s in cand]
    missing = [req_lower[s] for s in req_lower if s not in cand]

    req_cov = len(matched_req) / len(req) if req else None
    pref_cov = len(matched_pref) / len(pref) if pref else None

    if req_cov is None and pref_cov is None:
        score = 0.5  # JD did not state skills; neutral rather than punitive
    elif req_cov is None:
        score = 0.4 + 0.4 * pref_cov
    elif pref_cov is None:
        score = req_cov
    else:
        score = 0.7 * req_cov + 0.3 * pref_cov

    matched = list(dict.fromkeys(matched_req + matched_pref))
    return score, matched, missing


def _experience_component(candidate_months: int, req: Requirements) -> float:
    if req.min_years is None:
        base = 0.8
    else:
        need = int(req.min_years * 12)
        if need <= 0:
            base = 1.0 if candidate_months >= 0 else 0.8
        elif candidate_months >= need:
            base = 1.0
        elif candidate_months >= need * 0.75:
            base = 0.8
        elif candidate_months >= need * 0.5:
            base = 0.5
        else:
            base = 0.05
    if req.max_years is not None and candidate_months > req.max_years * 12 * 1.5:
        base = max(0.1, base - 0.25)
    return base


def _education_component(candidate_degree: str, req: Requirements) -> float:
    if req.degree_level == DegreeLevel.unknown.value:
        return 0.85
    cand = _DEGREE_RANK.get(candidate_degree, 0)
    need = _DEGREE_RANK.get(req.degree_level, 0)
    if need == 0:
        return 0.85
    if cand >= need:
        return 1.0
    if cand == 0:
        return 0.4
    if need - cand == 1:
        return 0.55
    return 0.1


def _location_component(job_location: str, workplace: str, candidate: CandidateContext) -> float:
    if not candidate.locations and not candidate.work_modes:
        # The candidate stated no preference; do not punish any location.
        return 1.0 if workplace == WorkplaceType.remote.value else 0.7

    job_loc = _norm_location(job_location)
    candidate_country = next(
        (_country_of(loc) for loc in candidate.locations if _country_of(loc)), None
    )
    job_country = _country_of(job_location)

    if workplace == WorkplaceType.remote.value:
        if "remote" not in candidate.work_modes and candidate.work_modes:
            return 0.4  # they asked for on-site/hybrid work
        for location in candidate.locations:
            loc = _norm_location(location)
            if loc and loc in job_loc:
                return 1.0
        if job_country is None:
            return 1.0  # globally remote: workable from anywhere
        if candidate_country and job_country == candidate_country:
            return 0.95
        # Remote but restricted to another country (e.g. "Remote - US").
        return 0.15

    if not candidate.locations:
        return 0.7
    for location in candidate.locations:
        loc = _norm_location(location)
        if loc and loc in job_loc:
            return 1.0
    if candidate_country and job_country and candidate_country == job_country:
        return 0.65
    if workplace == WorkplaceType.hybrid.value:
        return 0.25
    return 0.2


def _role_type_component(job_title: str, employment_type: str, candidate: CandidateContext) -> float:
    wanted = {t.lower() for t in candidate.job_types}
    employment = (employment_type or "").lower()
    if not wanted:
        type_score = 0.8
    elif employment in wanted:
        type_score = 1.0
    elif employment == EmploymentType.unknown.value:
        type_score = 0.6
    else:
        type_score = 0.25

    family = _role_family(job_title)
    if not candidate.role_families:
        family_score = 0.8
    elif family in candidate.role_families:
        family_score = 1.0
    elif family == "other":
        family_score = 0.5
    else:
        family_score = 0.3
    return 0.6 * type_score + 0.4 * family_score


def _eligibility(candidate: CandidateContext, req: Requirements) -> tuple[str, str]:
    if req.graduation_years:
        if candidate.graduation_year is None:
            return (Eligibility.insufficient_information.value,
                    f"This role targets {', '.join(str(y) for y in req.graduation_years)} "
                    f"graduates and your graduation year is not on your profile.")
        if candidate.graduation_year not in req.graduation_years:
            return (Eligibility.not_eligible.value,
                    f"The role is restricted to {', '.join(str(y) for y in req.graduation_years)} "
                    f"graduates; you graduate in {candidate.graduation_year}.")

    if req.min_years and req.min_years > 0:
        need = req.min_years * 12
        if candidate.experience_months < need * 0.5:
            return (Eligibility.not_eligible.value,
                    f"Requires about {req.min_years:g} years of experience; your resume shows "
                    f"roughly {candidate.experience_months / 12:.1f} years.")
        if candidate.experience_months < need:
            return (Eligibility.potentially_eligible.value,
                    f"Requires about {req.min_years:g} years and you show "
                    f"{candidate.experience_months / 12:.1f} years - close, but not confirmed.")

    cand_rank = _DEGREE_RANK.get(candidate.degree_level, 0)
    need_rank = _DEGREE_RANK.get(req.degree_level, 0)
    if need_rank and cand_rank:
        if cand_rank < need_rank:
            if need_rank - cand_rank == 1:
                return (Eligibility.potentially_eligible.value,
                        f"Prefers a {req.degree_level} qualification; you hold a "
                        f"{candidate.degree_level.replace('_', ' ')}.")
            return (Eligibility.not_eligible.value,
                    f"Requires a {req.degree_level} qualification.")

    if req.graduation_years and candidate.graduation_year is None:
        return (Eligibility.insufficient_information.value,
                "Graduation-year eligibility could not be confirmed from your profile.")

    return (Eligibility.eligible.value, "")


def score_job(
    *,
    title: str,
    location: str,
    workplace_type: str,
    employment_type: str,
    description: str,
    requirements: Requirements,
    candidate: CandidateContext,
    is_verified: bool,
    posted_at: datetime | None = None,
) -> ScoreResult:
    skills_score, matching, missing = _skill_component(
        requirements.skills_required, requirements.skills_preferred, candidate.skills
    )
    experience_score = _experience_component(candidate.experience_months, requirements)
    education_score = _education_component(candidate.degree_level, requirements)
    location_score = _location_component(location, workplace_type, candidate)
    role_score = _role_type_component(title, employment_type, candidate)

    components = {
        "skills": skills_score,
        "experience": experience_score,
        "education": education_score,
        "location": location_score,
        "role_type": role_score,
    }
    raw = sum(WEIGHTS[key] * value for key, value in components.items())
    subscores = {key: round(WEIGHTS[key] * value, 1) for key, value in components.items()}

    eligibility, cap_reason = _eligibility(candidate, requirements)
    cap = CAPS[Eligibility(eligibility)]
    score = int(round(min(raw, cap)))

    # Graduation-year fit is part of the education/eligibility picture; make sure
    # a verified-open role still cannot outrank an eligible one purely on skills.
    if eligibility == Eligibility.not_eligible.value:
        score = min(score, 35)

    concerns: list[str] = []
    if missing:
        concerns.append("Missing required skills: " + ", ".join(missing[:5]))
    if requirements.min_years and candidate.experience_months < requirements.min_years * 12:
        concerns.append(
            f"Role asks for ~{requirements.min_years:g} years; you show "
            f"{candidate.experience_months / 12:.1f} years of experience."
        )
    if requirements.graduation_years and candidate.graduation_year not in requirements.graduation_years:
        concerns.append(
            "Graduation-year requirement: "
            + ", ".join(str(y) for y in requirements.graduation_years)
        )
    if location_score < 0.5:
        concerns.append(f"Location may not match your preferences ({location or 'not stated'}).")
    if not is_verified:
        concerns.append("Active status could not be confirmed by the source.")

    relevant: list[dict] = []
    required_set = {s.lower() for s in requirements.skills_required}
    for item in candidate.evidence:
        item_skills = {str(s).lower() for s in item.get("skills", [])}
        overlap = sorted(required_set & item_skills)
        if overlap:
            relevant.append({
                "title": item.get("title"),
                "organization": item.get("organization"),
                "kind": item.get("kind"),
                "matched_skills": overlap[:4],
            })
    relevant = relevant[:3]

    explanation = _template_explanation(
        title=title, score=score, eligibility=eligibility, matching=matching,
        missing=missing, concerns=concerns, cap_reason=cap_reason,
    )

    return ScoreResult(
        score=score,
        subscores=subscores,
        eligibility=eligibility,
        cap_applied=cap,
        cap_reason=cap_reason,
        matching_skills=matching[:10],
        missing_skills=missing[:8],
        relevant_experience=relevant,
        concerns=concerns[:5],
        explanation=explanation,
    )


def _template_explanation(*, title: str, score: int, eligibility: str, matching: list[str],
                          missing: list[str], concerns: list[str], cap_reason: str) -> str:
    parts: list[str] = []
    if matching:
        parts.append(f"Your resume evidences {', '.join(matching[:4])}")
    if eligibility == Eligibility.eligible.value:
        parts.append("and you appear to meet the stated eligibility requirements")
    elif eligibility == Eligibility.potentially_eligible.value:
        parts.append("though eligibility is only a partial match")
    elif eligibility == Eligibility.not_eligible.value:
        parts.append("but a hard requirement does not appear to be met")
    else:
        parts.append("but key eligibility details are missing")
    lead = f"{title} scores {score}/100. " + " ".join(parts) + "."
    if cap_reason:
        lead += f" {cap_reason}"
    if missing:
        lead += f" Not evidenced in your resume: {', '.join(missing[:3])}."
    return re.sub(r"\s+", " ", lead).strip()


def sort_key(score: int, status: str, posted_at: datetime | None) -> tuple:
    """Verified first, then score, then fresher postings."""
    verified = 0 if status == JobStatus.open.value else 1
    timestamp = posted_at or datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (verified, -score, -timestamp.timestamp())
