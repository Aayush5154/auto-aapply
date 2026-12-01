"""Deterministic natural-language filter extraction."""

from __future__ import annotations

from app.services.chat import filters as flt


def test_full_sentence_extraction():
    result = flt.extract_filters(
        "backend internships in Bangalore or remote for 2027 grads with Python and AWS"
    )
    updates = result.updates
    assert "backend engineer" in updates["roles"]
    assert "internship" in updates["job_types"]
    assert {"city": "Bengaluru", "country": "IN"} in updates["locations"]
    assert "remote" in updates["work_modes"]
    assert updates["graduation_years"] == [2027]
    assert "Python" in updates["skills_required"]
    assert "AWS" in updates["skills_required"]


def test_skill_claims_are_preferences_not_requirements():
    result = flt.extract_filters("I know React and Node, looking for full stack work")
    assert "skills_preferred" in result.updates
    assert "skills_required" not in result.updates
    assert set(result.updates["skills_preferred"]) >= {"React", "Node.js"}


def test_fresher_sets_experience_cap():
    result = flt.extract_filters("fresher roles only, no experience")
    assert result.updates["experience_max_months"] == 12


def test_replacement_intent_replaces_lists():
    current = flt.empty_filters()
    current["locations"] = [{"city": "Bengaluru", "country": "IN"}]
    result = flt.extract_filters("change location to Mumbai instead", current)
    assert "locations" in result.replace_keys
    assert result.updates["locations"] == [{"city": "Mumbai", "country": "IN"}]


def test_switch_to_remote_drops_city_but_keeps_country():
    current = flt.empty_filters()
    current["locations"] = [{"city": "Bengaluru", "country": "IN"}]
    result = flt.extract_filters("actually make it remote", current)
    # Remote work is not city-bound; the country remains as a work-authorisation
    # anchor. Keeping "Bengaluru" would make the query return nothing.
    assert "locations" in result.replace_keys
    assert result.updates["locations"] == [{"country": "IN"}]


def test_remote_with_explicit_city_keeps_the_city():
    # "in Bangalore or remote" is a disjunction, so the city is still meaningful.
    result = flt.extract_filters("backend internships in Bangalore or remote")
    assert {"city": "Bengaluru", "country": "IN"} in result.updates["locations"]
    assert "remote" in result.updates["work_modes"]


def test_merge_is_additive_by_default():
    current = flt.empty_filters()
    current["roles"] = ["backend engineer"]
    merged, provenance = flt.merge_filters(
        current, {"roles": ["frontend engineer"]}, [], message_id="m1"
    )
    assert merged["roles"] == ["backend engineer", "frontend engineer"]
    assert provenance["roles"]["source_message_id"] == "m1"


def test_merge_replaces_when_asked():
    current = flt.empty_filters()
    current["roles"] = ["backend engineer"]
    merged, _ = flt.merge_filters(current, {"roles": ["data engineer"]}, ["roles"])
    assert merged["roles"] == ["data engineer"]


def test_followups_shrink_as_filters_arrive():
    empty = flt.followup_questions(flt.empty_filters())
    assert len(empty) >= 1
    full = flt.followup_questions({
        **flt.empty_filters(),
        "roles": ["backend engineer"], "job_types": ["internship"],
        "locations": [{"city": "Pune", "country": "IN"}],
        "graduation_years": [2027],
    })
    assert full == []


def test_chips_describe_every_filter():
    filters = {
        **flt.empty_filters(),
        "roles": ["backend engineer"], "job_types": ["internship"],
        "locations": [{"city": "Pune", "country": "IN"}], "work_modes": ["remote"],
        "skills_required": ["Python"], "posted_within_days": 7,
    }
    labels = {chip["label"] for chip in flt.filter_chips(filters)}
    assert {"Backend Engineer", "Internship", "Pune", "Remote", "Python", "Last 7 days"} <= labels


def test_unknown_skills_are_canonicalized():
    filters = {"skills_required": ["reactjs", "node js", "golang"]}
    result = flt.canonicalize_skill_filters(filters)
    assert result["skills_required"] == ["React", "Node.js", "Go"]
