"""Location vocabulary used to turn filters into SQL predicates.

Job boards publish locations as free text ("Bengaluru, India", "Remote - US",
"Greater London"), so matching is deliberately conservative: a filter only
matches a literal place name (or a city inside the selected state/country),
never a fuzzy guess. The hierarchy also powers the Discover cascading selects.
"""

from __future__ import annotations

import re

from sqlalchemy import String, cast, or_
from sqlalchemy.sql.elements import ColumnElement

# code -> name, aliases, states (state -> cities). `cities` holds places that
# have no meaningful state grouping (city-states and small countries).
COUNTRY_DATA: dict[str, dict] = {
    "IN": {
        "name": "India",
        "aliases": ("india", "bharat"),
        "states": {
            "Karnataka": (
                "bengaluru", "bangalore", "mysuru", "mysore", "hubballi", "hubli",
                "mangaluru", "mangalore",
            ),
            "Maharashtra": (
                "mumbai", "bombay", "pune", "nagpur", "nashik", "thane", "navi mumbai",
            ),
            "Delhi": ("delhi", "new delhi"),
            "Haryana": ("gurugram", "gurgaon", "faridabad", "panipat", "karnal"),
            "Uttar Pradesh": ("noida", "greater noida", "ghaziabad", "lucknow", "kanpur", "varanasi"),
            "Telangana": ("hyderabad", "secunderabad", "warangal"),
            "Tamil Nadu": ("chennai", "coimbatore", "madurai", "tiruchirappalli", "trichy"),
            "West Bengal": ("kolkata", "calcutta", "howrah"),
            "Gujarat": ("ahmedabad", "surat", "vadodara", "gandhinagar"),
            "Rajasthan": ("jaipur", "jodhpur", "udaipur"),
            "Kerala": ("kochi", "cochin", "thiruvananthapuram", "trivandrum", "kozhikode"),
            "Madhya Pradesh": ("indore", "bhopal"),
            "Punjab": ("mohali", "ludhiana", "amritsar"),
            "Odisha": ("bhubaneswar", "cuttack"),
            "Assam": ("guwahati",),
            "Uttarakhand": ("dehradun",),
            "Chandigarh": ("chandigarh",),
        },
        "cities": (),
    },
    "US": {
        "name": "United States",
        "aliases": ("united states", "usa", "u.s.a", "u.s.", "america", "remote - us",
                    "remote us"),
        "states": {
            "California": (
                "san francisco", "los angeles", "san diego", "san jose", "palo alto",
                "mountain view", "sunnyvale", "santa monica", "oakland", "sacramento",
            ),
            "New York": ("new york", "nyc", "brooklyn", "buffalo"),
            "Washington": ("seattle", "bellevue", "redmond"),
            "Texas": ("austin", "dallas", "houston", "san antonio"),
            "Massachusetts": ("boston", "cambridge"),
            "Illinois": ("chicago",),
            "Colorado": ("denver", "boulder"),
            "Georgia": ("atlanta",),
            "Florida": ("miami", "tampa", "orlando"),
            "North Carolina": ("raleigh", "charlotte"),
            "Virginia": ("arlington", "richmond"),
            "Pennsylvania": ("philadelphia", "pittsburgh"),
            "Oregon": ("portland",),
            "Arizona": ("phoenix", "tempe"),
            "Utah": ("salt lake city",),
        },
        "cities": (),
    },
    "GB": {
        "name": "United Kingdom",
        "aliases": ("united kingdom", "uk", "britain", "great britain"),
        "states": {
            "England": ("london", "manchester", "birmingham", "leeds", "bristol",
                        "cambridge", "oxford"),
            "Scotland": ("edinburgh", "glasgow"),
            "Wales": ("cardiff",),
            "Northern Ireland": ("belfast",),
        },
        "cities": (),
    },
    "CA": {
        "name": "Canada",
        "aliases": ("canada",),
        "states": {
            "Ontario": ("toronto", "ottawa", "waterloo", "mississauga"),
            "British Columbia": ("vancouver", "victoria"),
            "Quebec": ("montreal", "quebec city"),
            "Alberta": ("calgary", "edmonton"),
        },
        "cities": (),
    },
    "DE": {
        "name": "Germany",
        "aliases": ("germany", "deutschland"),
        "states": {
            "Berlin": ("berlin",),
            "Bavaria": ("munich", "nuernberg", "nuremberg"),
            "Hamburg": ("hamburg",),
            "Hesse": ("frankfurt",),
            "North Rhine-Westphalia": ("cologne", "dusseldorf", "bonn"),
            "Baden-Wurttemberg": ("stuttgart", "heidelberg"),
        },
        "cities": (),
    },
    "AU": {
        "name": "Australia",
        "aliases": ("australia",),
        "states": {
            "New South Wales": ("sydney",),
            "Victoria": ("melbourne",),
            "Queensland": ("brisbane",),
            "Western Australia": ("perth",),
        },
        "cities": (),
    },
    "AE": {
        "name": "United Arab Emirates",
        "aliases": ("uae", "united arab emirates"),
        "states": {"Dubai": ("dubai",), "Abu Dhabi": ("abu dhabi",), "Sharjah": ("sharjah",)},
        "cities": (),
    },
    "SG": {"name": "Singapore", "aliases": ("singapore",), "states": {},
           "cities": ("singapore",)},
    "NL": {"name": "Netherlands", "aliases": ("netherlands", "holland"),
           "states": {"North Holland": ("amsterdam",), "South Holland": ("rotterdam", "the hague")},
           "cities": ()},
    "FR": {"name": "France", "aliases": ("france",),
           "states": {"Ile-de-France": ("paris",)}, "cities": ()},
    "IE": {"name": "Ireland", "aliases": ("ireland",), "states": {"Leinster": ("dublin",)},
           "cities": ()},
    "JP": {"name": "Japan", "aliases": ("japan",), "states": {"Tokyo": ("tokyo",)},
           "cities": ()},
    "EU": {"name": "Europe", "aliases": ("europe", "european union", "emea"), "states": {},
           "cities": ()},
}

# Canonical city spelling -> alternate spellings seen on boards.
CITY_ALIASES: dict[str, tuple[str, ...]] = {
    "bengaluru": ("bengaluru", "bangalore"),
    "mumbai": ("mumbai", "bombay"),
    "delhi": ("delhi", "new delhi"),
    "gurugram": ("gurugram", "gurgaon"),
    "kolkata": ("kolkata", "calcutta"),
    "kochi": ("kochi", "cochin"),
    "thiruvananthapuram": ("thiruvananthapuram", "trivandrum"),
    "mysuru": ("mysuru", "mysore"),
    "hubballi": ("hubballi", "hubli"),
    "mangaluru": ("mangaluru", "mangalore"),
    "tiruchirappalli": ("tiruchirappalli", "trichy"),
    "new york": ("new york", "nyc"),
    "san francisco": ("san francisco", "sf"),
    "nuremberg": ("nuremberg", "nuernberg"),
    "the hague": ("the hague", "hague"),
}

_CITY_ENTRIES: dict[str, dict] = {}
_STATE_ENTRIES: dict[str, dict] = {}
for _code, _country in COUNTRY_DATA.items():
    for _state, _cities in _country["states"].items():
        _STATE_ENTRIES.setdefault(_state.lower(), {"name": _state, "country": _code})
        for _city in _cities:
            # The first spelling is the canonical, display form; the rest are
            # aliases that resolve to the same entry.
            _CITY_ENTRIES.setdefault(
                _city, {"name": _cities[0].title(), "country": _code, "state": _state}
            )
    for _city in _country["cities"]:
        _CITY_ENTRIES.setdefault(
            _city, {"name": _city.title(), "country": _code, "state": None}
        )


def _dedupe(terms) -> list[str]:  # noqa: ANN001
    return list(dict.fromkeys(term for term in terms if term))


_ALIAS_TO_CANONICAL: dict[str, str] = {}
for _canonical, _aliases in CITY_ALIASES.items():
    for _alias in _aliases:
        _ALIAS_TO_CANONICAL[_alias] = _canonical


def city_terms(city: str) -> list[str]:
    key = city.strip().lower()
    canonical = _ALIAS_TO_CANONICAL.get(key, key)
    return _dedupe(CITY_ALIASES.get(canonical, (key,)))


def state_terms(state: str, country: str | None = None) -> list[str]:
    key = state.strip().lower()
    terms = [key]
    for code, data in COUNTRY_DATA.items():
        if country and code != country.strip().upper():
            continue
        for name, cities in data["states"].items():
            if name.lower() == key:
                for city in cities:
                    terms.extend(city_terms(city))
    return _dedupe(terms)


def country_terms(country: str) -> list[str]:
    code = country.strip().upper()
    data = COUNTRY_DATA.get(code)
    if data is None:
        return [country.strip().lower()]
    terms = [data["name"].lower(), *data["aliases"]]
    for state, cities in data["states"].items():
        terms.append(state.lower())
        for city in cities:
            terms.extend(city_terms(city))
    for city in data["cities"]:
        terms.extend(city_terms(city))
    return _dedupe(terms)


# Backwards-compatible vocabularies (lower case terms only).
COUNTRY_TERMS: dict[str, tuple[str, ...]] = {
    code: tuple(country_terms(code)) for code in COUNTRY_DATA
}
CITY_TERMS: dict[str, tuple[str, ...]] = {
    city: tuple(city_terms(city)) for city in _CITY_ENTRIES
}


def terms_for(city: str | None, country: str | None, state: str | None = None) -> list[str]:
    """Textual signals for one structured location filter.

    Narrowest wins: a city matches that city only. A state matches its own name
    plus its cities. A country matches the country name plus every state and
    city in the vocabulary (boards often write "Bengaluru" without "India").
    """
    if city:
        return city_terms(city)
    if state:
        return state_terms(state, country)
    if country:
        return country_terms(country)
    return []


_WORD_SAFE = re.compile(r"^[a-z]{4,}$")


def _matches(column, term: str) -> ColumnElement[bool]:  # noqa: ANN001
    # Short or punctuated terms ("uk", "u.s.a") need word boundaries, otherwise
    # "uk" would match "Ukraine" and "us" would match "Belarus".
    if _WORD_SAFE.match(term):
        return column.ilike(f"%{term}%")
    pattern = rf"\m{re.escape(term)}\M"
    return column.op("~*")(pattern)


def job_matches(job_location: ColumnElement, locations_json: ColumnElement,
                term: str) -> ColumnElement[bool]:
    """Match a term against the raw location and the structured locations list."""
    return or_(
        _matches(job_location, term),
        _matches(cast(locations_json, String), term),
    )


def any_location_clause(job_location: ColumnElement, locations_json: ColumnElement,
                        filters: list[dict]) -> ColumnElement[bool] | None:
    clauses = []
    for loc in filters:
        if not isinstance(loc, dict):
            continue
        for term in terms_for(loc.get("city"), loc.get("country"), loc.get("state")):
            clauses.append(job_matches(job_location, locations_json, term))
    if not clauses:
        return None
    return or_(*clauses)


def location_label(loc: dict) -> str | None:
    """Human label for a stored location filter (city, else state, else country)."""
    if loc.get("city"):
        return _CITY_ENTRIES.get(str(loc["city"]).strip().lower(), {}).get("name") or str(loc["city"])
    if loc.get("state"):
        return str(loc["state"])
    if loc.get("country"):
        return COUNTRY_DATA.get(str(loc["country"]).upper(), {}).get("name") or str(loc["country"])
    return None


def _city_options(cities) -> list[dict]:  # noqa: ANN001
    seen: dict[str, dict] = {}
    for city in cities:
        name = _CITY_ENTRIES[city]["name"]
        seen.setdefault(name, {"name": name})
    return list(seen.values())


def location_options() -> list[dict]:
    """Static country/state/city tree for the Discover cascading selects."""
    countries: list[dict] = []
    for code, data in COUNTRY_DATA.items():
        states = [
            {"name": state, "cities": _city_options(cities)}
            for state, cities in data["states"].items()
        ]
        countries.append({
            "code": code,
            "name": data["name"],
            "states": states,
            "cities": _city_options(data["cities"]),
        })
    return countries


def text_matches(location_text: str, city: str | None = None, state: str | None = None,
                 country: str | None = None) -> bool:
    """Python-side equivalent of the SQL matcher, used for facet counts."""
    haystack = (location_text or "").lower()
    for term in terms_for(city, country, state):
        if _WORD_SAFE.match(term):
            if term in haystack:
                return True
        elif re.search(rf"\b{re.escape(term)}\b", haystack):
            return True
    return False


_CANONICAL_CITIES: list[dict] = []
for _code, _country in COUNTRY_DATA.items():
    for _state, _cities in _country["states"].items():
        _CANONICAL_CITIES.append({
            "country": _code, "state": _state, "name": _cities[0].title(),
            "terms": city_terms(_cities[0]),
        })
    for _city in _country["cities"]:
        _CANONICAL_CITIES.append({
            "country": _code, "state": None, "name": _city.title(), "terms": city_terms(_city),
        })

_COUNTRY_NAME_TERMS: dict[str, tuple[str, ...]] = {
    code: (data["name"].lower(), *data["aliases"]) for code, data in COUNTRY_DATA.items()
}


def _row_text(raw: str | None, locations_json) -> str:  # noqa: ANN001
    parts = [raw or ""]
    if isinstance(locations_json, list):
        for item in locations_json:
            if isinstance(item, dict):
                parts.extend(str(value) for value in item.values() if isinstance(value, str))
            elif isinstance(item, str):
                parts.append(item)
    return " ".join(parts).lower()


def _text_has(text: str, term: str) -> bool:
    if _WORD_SAFE.match(term):
        return term in text
    return bool(re.search(rf"\b{re.escape(term)}\b", text))


def count_locations(rows: list[tuple]) -> dict:
    """Count indexed jobs per country/state/city from stored location text.

    One pass over rows; counts are approximate when a listing names several
    places, but each row is counted at most once per bucket.
    """
    city_counts: dict[tuple[str, str | None, str], int] = {}
    state_counts: dict[tuple[str, str], int] = {}
    country_counts: dict[str, int] = {}
    remote = 0
    for raw, locations_json, workplace in rows:
        text = _row_text(raw, locations_json)
        if workplace == "remote":
            remote += 1
        matched_cities = set()
        for city in _CANONICAL_CITIES:
            if any(_text_has(text, term) for term in city["terms"]):
                matched_cities.add((city["country"], city["state"], city["name"]))
        matched_states = {(country, state) for country, state, _ in matched_cities if state}
        for country, state in list(matched_states):
            data = COUNTRY_DATA[country]
            for name in data["states"]:
                if name == state and _text_has(text, name.lower()):
                    matched_states.add((country, name))
        matched_countries = {country for country, _, _ in matched_cities}
        for code, terms in _COUNTRY_NAME_TERMS.items():
            if any(_text_has(text, term) for term in terms):
                matched_countries.add(code)
        matched_countries |= {country for country, _ in matched_states}

        for key in matched_cities:
            city_counts[key] = city_counts.get(key, 0) + 1
        for key in matched_states:
            state_counts[key] = state_counts.get(key, 0) + 1
        for code in matched_countries:
            country_counts[code] = country_counts.get(code, 0) + 1

    options = location_options()
    for option in options:
        code = option["code"]
        option["count"] = country_counts.get(code, 0)
        for country_city in option["cities"]:
            country_city["count"] = city_counts.get((code, None, country_city["name"]), 0)
        for state in option["states"]:
            state["count"] = state_counts.get((code, state["name"]), 0)
            for city in state["cities"]:
                city["count"] = city_counts.get((code, state["name"], city["name"]), 0)
            state["cities"].sort(key=lambda item: (-item["count"], item["name"]))
        option["states"].sort(key=lambda item: (-item["count"], item["name"]))
    options.sort(key=lambda item: (-item["count"], item["name"]))
    return {"countries": options, "remote_count": remote, "total": len(rows)}


__all__ = [
    "COUNTRY_DATA",
    "COUNTRY_TERMS",
    "CITY_TERMS",
    "CITY_ALIASES",
    "terms_for",
    "city_terms",
    "state_terms",
    "country_terms",
    "job_matches",
    "any_location_clause",
    "location_label",
    "location_options",
    "text_matches",
]
