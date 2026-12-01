"""Scoring and eligibility are deterministic and reproducible."""

from __future__ import annotations

from app.models.enums import Eligibility
from app.services.jobs.rank import CandidateContext, score_job, sort_key
from app.services.jobs.requirements import Requirements


def _score(candidate: CandidateContext, requirements: Requirements, **overrides):
    payload = {
        "title": "Backend Engineer",
        "location": "Bengaluru, India",
        "workplace_type": "onsite",
        "employment_type": "full_time",
        "description": "Build APIs.",
        "requirements": requirements,
        "candidate": candidate,
        "is_verified": True,
    }
    payload.update(overrides)
    return score_job(**payload)


def test_strong_match_is_eligible_and_high():
    candidate = CandidateContext(
        skills={"Python", "AWS", "PostgreSQL", "Docker"},
        experience_months=36,
        graduation_year=2022,
        degree_level="bachelor",
        locations=["Bengaluru"],
        work_modes=["onsite"],
        job_types=["full_time"],
        role_families=["software_engineering"],
    )
    requirements = Requirements(
        skills_required=["Python", "AWS", "PostgreSQL"], min_years=2, degree_level="bachelor",
    )
    result = _score(candidate, requirements)
    assert result.eligibility == Eligibility.eligible.value
    assert result.score >= 70
    assert result.cap_applied == 100
    assert "Python" in result.matching_skills


def test_experience_gap_is_not_eligible_and_capped():
    candidate = CandidateContext(
        skills={"Python"}, experience_months=6, graduation_year=2027,
        degree_level="bachelor", locations=["Pune"], job_types=["internship"],
    )
    requirements = Requirements(skills_required=["Python"], min_years=3, degree_level="bachelor")
    result = _score(candidate, requirements)
    assert result.eligibility in (
        Eligibility.not_eligible.value, Eligibility.potentially_eligible.value,
    )
    assert result.score <= result.cap_applied
    assert result.concerns


def test_missing_graduation_year_is_insufficient_information():
    candidate = CandidateContext(
        skills={"Python", "AWS"}, experience_months=12, graduation_year=None,
        degree_level="unknown", locations=["Bengaluru"],
    )
    requirements = Requirements(
        skills_required=["Python"], graduation_years=[2027], degree_level="bachelor",
    )
    result = _score(candidate, requirements)
    assert result.eligibility == Eligibility.insufficient_information.value
    assert result.cap_applied == 60
    assert result.score <= 60


def test_score_never_exceeds_cap():
    candidate = CandidateContext(skills={"Python"}, experience_months=0, graduation_year=2027,
                                 degree_level="high_school")
    requirements = Requirements(skills_required=["Python"], min_years=5, degree_level="master")
    result = _score(candidate, requirements)
    assert result.score <= result.cap_applied


def test_unverified_job_is_flagged_in_concerns():
    candidate = CandidateContext(skills={"Python"}, experience_months=24)
    requirements = Requirements(skills_required=["Python"])
    result = _score(candidate, requirements, is_verified=False)
    assert any("could not be confirmed" in concern for concern in result.concerns)


def test_sort_key_prefers_verified_then_score():
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    verified_low = sort_key(50, "open", now)
    unverified_high = sort_key(99, "unverified", now)
    assert verified_low < unverified_high


def test_scoring_is_reproducible():
    candidate = CandidateContext(skills={"Python", "React"}, experience_months=18,
                                 graduation_year=2024, degree_level="bachelor")
    requirements = Requirements(skills_required=["Python"], skills_preferred=["React"])
    first = _score(candidate, requirements)
    second = _score(candidate, requirements)
    assert first.to_dict() == second.to_dict()
