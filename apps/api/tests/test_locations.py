"""Location vocabulary: city filters stay narrow, country filters stay broad."""

from __future__ import annotations

from app.services.jobs.locations import (
    CITY_TERMS,
    COUNTRY_TERMS,
    count_locations,
    terms_for,
)


def test_city_filter_does_not_include_other_cities():
    # The country vocabulary lists Pune/Mumbai/etc so a country-only filter can
    # match boards that omit "India". A city filter must not inherit that.
    terms = terms_for("Bengaluru", "IN")
    assert set(terms) == {"bengaluru", "bangalore"}
    assert "pune" not in terms
    assert "india" not in terms


def test_country_filter_expands_to_known_cities():
    terms = terms_for(None, "IN")
    assert "india" in terms
    assert "bengaluru" in terms
    assert "pune" in terms


def test_city_aliases_are_canonicalised():
    assert terms_for("bangalore", None) == terms_for("Bengaluru", None)
    assert set(terms_for("gurgaon", None)) == {"gurugram", "gurgaon"}


def test_unknown_city_falls_back_to_literal_term():
    assert terms_for("Atlantis", None) == ["atlantis"]


def test_no_location_yields_no_terms():
    assert terms_for(None, None) == []


def test_every_country_vocabulary_is_lowercase():
    # Matching is case-insensitive SQL, but the vocabulary itself must be clean.
    for code, terms in COUNTRY_TERMS.items():
        assert all(term == term.lower() for term in terms), code
    for city, terms in CITY_TERMS.items():
        assert all(term == term.lower() for term in terms), city


def test_state_filter_covers_its_cities_but_not_the_country():
    terms = terms_for(None, "IN", "Karnataka")
    assert "karnataka" in terms
    assert "bengaluru" in terms
    assert "mysuru" in terms
    assert "pune" not in terms
    assert "india" not in terms


def test_count_locations_builds_country_state_city_counts():
    payload = count_locations([
        ("Bengaluru, Karnataka, India",
         [{"city": "Bengaluru", "state": "Karnataka", "country": "IN"}], "onsite"),
        ("Remote - India", [], "remote"),
        ("Berlin, Germany", [], "hybrid"),
    ])
    india = next(country for country in payload["countries"] if country["code"] == "IN")
    karnataka = next(state for state in india["states"] if state["name"] == "Karnataka")
    bengaluru = next(city for city in karnataka["cities"] if city["name"] == "Bengaluru")
    assert india["count"] == 2
    assert karnataka["count"] == 1
    assert bengaluru["count"] == 1
    assert payload["remote_count"] == 1
    assert payload["total"] == 3
