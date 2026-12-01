"""Skill scanning: boundaries, case sensitivity and longest-match precedence."""

from __future__ import annotations

from app.services.skills import canonicalize, extract_skills


def canonicals(text: str) -> set[str]:
    return {hit.canonical for hit in extract_skills(text)}


def test_case_insensitive_aliases_match_any_casing():
    assert canonicals("We use REACT and node.JS daily") == {"React", "Node.js"}


def test_longest_alias_wins_over_substring():
    assert canonicals("Built React Native apps") == {"React Native"}
    assert canonicals("Built React apps") == {"React"}


def test_short_aliases_require_exact_case():
    # "go" and "c" are ordinary English words; only the proper casing counts.
    assert canonicals("go to the store and see") == set()
    assert canonicals("Go to the store") == set()
    assert canonicals("C and R are languages") == {"C", "R"}


def test_go_to_market_is_not_the_go_language():
    assert canonicals("Go-To-Market Strategy Analyst") == set()
    assert canonicals("go to market with our product") == set()
    assert canonicals("Go developer with Kubernetes") == {"Go", "Kubernetes"}


def test_word_boundaries_prevent_false_positives():
    assert canonicals("JavaScript only") == {"JavaScript"}
    assert "React" not in canonicals("Reactive programming")
    assert "Go" not in canonicals("Google and Django")


def test_multiword_and_punctuated_aliases():
    assert canonicals("experience with scikit-learn and Ci/CD") == {
        "scikit-learn", "CI/CD"
    }
    assert canonicals("we run .NET Core services") == {"ASP.NET"}


def test_empty_text_and_alias_normalisation():
    assert extract_skills("") == []
    assert canonicalize("ReactJS") == "React"
    assert canonicalize("cooking") is None


def test_limit_and_ordering_are_deterministic():
    text = "Python, Docker, AWS, React, PostgreSQL"
    first = extract_skills(text)
    assert [hit.canonical for hit in first] == [
        hit.canonical for hit in extract_skills(text)
    ]
    positions = [hit.start for hit in first]
    assert positions == sorted(positions)
    assert len(extract_skills(text, limit=2)) == 2
