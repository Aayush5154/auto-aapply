"""Natural language -> structured search filters.

Deterministic extraction is the source of truth; an LLM may add to it, but its
output is validated against this closed schema. Every captured value keeps the
message it came from so the UI can explain the filter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.services.jobs.locations import COUNTRY_DATA
from app.services.jobs.salary import annual_salary_floor
from app.services.skills import canonicalize, extract_skills

FILTER_KEYS = (
    "roles", "role_families", "locations", "work_modes", "job_types",
    "experience_min_months", "experience_max_months", "graduation_years",
    "requires_stipend", "stipend_min", "skills_required", "skills_preferred",
    "posted_within_days", "salary_min", "salary_currency",
    "include_keywords", "exclude_keywords", "exclude_companies",
)

LIST_KEYS = {"roles", "role_families", "work_modes", "job_types", "graduation_years",
             "skills_required", "skills_preferred", "include_keywords",
             "exclude_keywords", "exclude_companies"}

ROLE_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\b(full[- ]?stack|mern|mean)\b", re.I), "full stack developer", "software_engineering"),
    (re.compile(r"\b(back[- ]?end|backend)\b", re.I), "backend engineer", "software_engineering"),
    (re.compile(r"\b(front[- ]?end|frontend|react developer|ui developer)\b", re.I),
     "frontend engineer", "software_engineering"),
    (re.compile(r"\b(software engineer\w*|software engineering|software developer\w*|"
                r"sde|developer|programmer)\b", re.I),
     "software engineer", "software_engineering"),
    (re.compile(r"\b(machine learning|ml engineer|ml|ai engineer|artificial intelligence|ai)\b",
                re.I), "machine learning engineer", "data_ml"),
    (re.compile(r"\b(data scientist|data science)\b", re.I), "data scientist", "data_ml"),
    (re.compile(r"\b(data analyst|business analyst|analytics)\b", re.I),
     "data analyst", "data_ml"),
    (re.compile(r"\b(data engineer)\b", re.I), "data engineer", "data_ml"),
    (re.compile(r"\b(devops|sre|site reliability|platform engineer|cloud engineer)\b", re.I),
     "devops engineer", "devops_security"),
    (re.compile(r"\b(security engineer|cyber ?security)\b", re.I), "security engineer",
     "devops_security"),
    (re.compile(r"\b(product manager|product management|pm role)\b", re.I),
     "product manager", "product"),
    (re.compile(r"\b(ui/?ux|designer|product design)\b", re.I), "product designer", "design"),
    (re.compile(r"\b(qa|test engineer|sdet|quality assurance)\b", re.I),
     "qa engineer", "qa"),
    (re.compile(r"\b(android|ios|mobile developer|mobile engineer)\b", re.I),
     "mobile engineer", "software_engineering"),
    (re.compile(r"\b(accountant|accounting|accounts?(?!\s+(?:manager|executive|director))|"
                r"accounts payable|accounts receivable|bookkeep\w*|audit(?:or|ing)?|"
                r"taxation|tax analyst|treasury|fp&a|finance|financial analyst|"
                r"investment banking|equity research|credit analyst|risk analyst|"
                r"underwrit\w*|actuar\w*)\b", re.I),
     "finance / accounting", "finance_accounting"),
    (re.compile(r"\b(sales|business development|account executive|account manager|"
                r"marketing|digital marketing|content marketing|growth marketing|"
                r"seo|brand manager)\b", re.I),
     "sales / marketing", "sales_marketing"),
    (re.compile(r"\b(operations|supply chain|logistics|procurement|program manager|"
                r"project manager)\b", re.I), "operations", "operations"),
    (re.compile(r"\b(hr|human resources|recruiter|recruiting|talent acquisition|"
                r"people operations)\b", re.I), "hr / recruiting", "people_hr"),
    (re.compile(r"\b(customer support|customer success|technical support|support engineer|"
                r"call center)\b", re.I), "customer support", "customer_support"),
    (re.compile(r"\b(legal counsel|lawyer|paralegal|compliance officer)\b", re.I),
     "legal / compliance", "legal"),
]

LOCATIONS: dict[str, tuple[str, str]] = {
    # city -> (canonical, country)
    "bengaluru": ("Bengaluru", "IN"), "bangalore": ("Bengaluru", "IN"),
    "mumbai": ("Mumbai", "IN"), "pune": ("Pune", "IN"), "delhi": ("Delhi", "IN"),
    "new delhi": ("Delhi", "IN"), "hyderabad": ("Hyderabad", "IN"),
    "chennai": ("Chennai", "IN"), "noida": ("Noida", "IN"),
    "gurugram": ("Gurugram", "IN"), "gurgaon": ("Gurugram", "IN"),
    "kolkata": ("Kolkata", "IN"), "ahmedabad": ("Ahmedabad", "IN"),
    "jaipur": ("Jaipur", "IN"), "indore": ("Indore", "IN"),
    "london": ("London", "GB"), "manchester": ("Manchester", "GB"),
    "edinburgh": ("Edinburgh", "GB"), "dublin": ("Dublin", "IE"),
    "berlin": ("Berlin", "DE"), "munich": ("Munich", "DE"),
    "amsterdam": ("Amsterdam", "NL"), "paris": ("Paris", "FR"),
    "toronto": ("Toronto", "CA"), "vancouver": ("Vancouver", "CA"),
    "new york": ("New York", "US"), "san francisco": ("San Francisco", "US"),
    "seattle": ("Seattle", "US"), "austin": ("Austin", "US"),
    "boston": ("Boston", "US"), "chicago": ("Chicago", "US"),
    "singapore": ("Singapore", "SG"), "dubai": ("Dubai", "AE"),
    "sydney": ("Sydney", "AU"), "melbourne": ("Melbourne", "AU"),
    "tokyo": ("Tokyo", "JP"),
}

COUNTRIES: dict[str, str] = {
    "india": "IN", "indian": "IN", "united states": "US", "usa": "US", "u.s.": "US",
    "america": "US", "united kingdom": "GB", "uk": "GB", "britain": "GB",
    "canada": "CA", "germany": "DE", "singapore": "SG", "uae": "AE",
    "united arab emirates": "AE", "australia": "AU", "netherlands": "NL",
    "europe": "EU", "eu": "EU", "france": "FR", "ireland": "IE", "japan": "JP",
}

# Every city in the shared location vocabulary is addressable in chat too.
for _code, _data in COUNTRY_DATA.items():
    for _state, _cities in _data["states"].items():
        for _city in _cities:
            LOCATIONS.setdefault(_city, (_city.title(), _code))
    for _city in _data["cities"]:
        LOCATIONS.setdefault(_city, (_city.title(), _code))

STATES: dict[str, tuple[str, str]] = {}
for _code, _data in COUNTRY_DATA.items():
    for _state in _data["states"]:
        STATES.setdefault(_state.lower(), (_state, _code))

COUNTRY_NAMES: dict[str, str] = {
    "IN": "India", "US": "the United States", "GB": "the United Kingdom",
    "CA": "Canada", "DE": "Germany", "SG": "Singapore", "AE": "the UAE",
    "AU": "Australia", "NL": "the Netherlands", "EU": "Europe",
    "FR": "France", "IE": "Ireland", "JP": "Japan",
}

_INTERN_RE = re.compile(r"\b(intern|internship|internships|trainee|co-?op)\b", re.I)
_FULLTIME_RE = re.compile(r"\b(full[- ]?time|permanent|full time role)\b", re.I)
_PARTTIME_RE = re.compile(r"\bpart[- ]?time\b", re.I)
_CONTRACT_RE = re.compile(r"\b(contract|freelance|contractual)\b", re.I)
_REMOTE_RE = re.compile(r"\b(remote|work from home|wfh|anywhere)\b", re.I)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.I)

_MAX_EXP_RE = re.compile(
    r"(?:no more than|less than|under|at most|max(?:imum)?|upto|up to)\s*(\d{1,2})\s*(month|months|year|years)",
    re.I,
)
_FRESHER_RE = re.compile(r"\b(fresher|freshers|entry[- ]level|no experience|0-?1 years?)\b", re.I)
_MIN_EXP_RE = re.compile(r"(\d{1,2})\s*\+\s*(?:years?|yrs?)", re.I)

_GRAD_YEAR_RE = re.compile(
    r"\b(20\d{2})\s*(?:graduate|graduates|grads|batch|passing out|pass out|class)\b", re.I
)
_GRAD_YEAR_PREFIX_RE = re.compile(
    r"\b(?:class of|batch of|graduating in|graduate in|grad year)\s*(20\d{2})\b", re.I
)
_FINAL_YEAR_RE = re.compile(r"\bfinal[- ]year\b|\bpre[- ]final\b", re.I)

_RECENT_RE = re.compile(r"\b(recent|recently|fresh|new postings?|latest)\b", re.I)
_WEEK_RE = re.compile(r"\b(last|past|previous)\s*(week|7 days)\b", re.I)
_MONTH_RE = re.compile(r"\b(last|past|this)\s*(month|30 days)\b", re.I)
_TODAY_RE = re.compile(r"\b(today|24 hours|last 24 hours)\b", re.I)

_STIPEND_RE = re.compile(r"\b(stipend|stipendiary|paid internship|paid intern)\b", re.I)
_MONEY_RE = re.compile(r"(?:₹|rs\.?|inr|\$|usd|€|eur)\s*([\d,]+(?:\.\d+)?)\s*(k|thousand|lakh|lpa)?",
                       re.I)

_REPLACE_RE = re.compile(r"\b(change|instead|rather|actually|switch|update|make it|only)\b", re.I)

_MERN = ("MongoDB", "Express", "React", "Node.js")
_MEAN = ("MongoDB", "Express", "Angular", "Node.js")


def empty_filters() -> dict[str, Any]:
    return {
        "roles": [], "role_families": [], "locations": [], "work_modes": [],
        "job_types": [], "experience_min_months": None, "experience_max_months": None,
        "graduation_years": [], "requires_stipend": False,
        "stipend_min": None, "skills_required": [], "skills_preferred": [],
        "posted_within_days": None, "salary_min": None, "salary_currency": None,
        "include_keywords": [], "exclude_keywords": [],
        "exclude_companies": [], "notes": [],
    }


def _add_unique(target: list, values) -> None:
    for value in values:
        if value and value not in target:
            target.append(value)


def _money_to_int(raw: str, unit: str | None) -> int | None:
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None
    unit = (unit or "").lower()
    if unit in ("k", "thousand"):
        value *= 1000
    elif unit == "lakh":
        value *= 100_000
    elif unit == "lpa":
        value = value * 100_000 / 12
    return int(value)


def _extract_salary(text: str) -> dict[str, Any] | None:
    parsed = annual_salary_floor(text)
    if parsed is None:
        return None
    amount, currency = parsed
    return {"salary_min": amount, "salary_currency": currency}


@dataclass
class Extraction:
    updates: dict[str, Any] = field(default_factory=dict)
    replace_keys: list[str] = field(default_factory=list)
    clarifications: list[dict] = field(default_factory=list)
    confidence: float = 0.0


def extract_filters(text: str, current: dict | None = None) -> Extraction:
    current = current or empty_filters()
    lower = text.lower()
    updates: dict[str, Any] = {}
    replace: list[str] = []

    # --- roles ---
    roles: list[str] = []
    families: list[str] = []
    for pattern, label, family in ROLE_PATTERNS:
        if pattern.search(text):
            _add_unique(roles, [label])
            _add_unique(families, [family])
    if "mern" in lower or "mongo" in lower and "express" in lower:
        _add_unique(updates.setdefault("skills_preferred", []), _MERN)
    if "mean" in lower:
        _add_unique(updates.setdefault("skills_preferred", []), _MEAN)
    if roles:
        updates["roles"] = roles
        updates["role_families"] = families
        if _REPLACE_RE.search(text):
            replace.extend(["roles", "role_families"])

    # --- job type ---
    types: list[str] = []
    if _INTERN_RE.search(text):
        types.append("internship")
    if _FULLTIME_RE.search(text):
        types.append("full_time")
    if _PARTTIME_RE.search(text):
        types.append("part_time")
    if _CONTRACT_RE.search(text):
        types.append("contract")
    if types:
        updates["job_types"] = types
        if _REPLACE_RE.search(text):
            replace.append("job_types")

    # --- work mode ---
    modes: list[str] = []
    if _REMOTE_RE.search(text):
        modes.append("remote")
    if _HYBRID_RE.search(text):
        modes.append("hybrid")
    if modes:
        updates["work_modes"] = modes
        if _REPLACE_RE.search(text):
            replace.append("work_modes")

    # --- locations ---
    locations: list[dict] = []
    for name, (canonical, country) in LOCATIONS.items():
        if re.search(rf"\b{re.escape(name)}\b", lower):
            if not any(loc["city"] == canonical for loc in locations):
                locations.append({"city": canonical, "country": country})
    if not locations:
        for name, (canonical, country) in STATES.items():
            if re.search(rf"\b{re.escape(name)}\b", lower):
                if not any(loc.get("state") == canonical for loc in locations):
                    locations.append({"state": canonical, "country": country})
    country_codes: list[str] = []
    for name, code in COUNTRIES.items():
        if re.search(rf"\b{re.escape(name)}\b", lower) and code not in country_codes:
            country_codes.append(code)

    if locations:
        updates["locations"] = locations
        replace.append("locations")
    elif "remote" in modes:
        # Remote roles are not city-bound. Keep the country as a work-authorisation
        # anchor but drop the city, otherwise "remote in Bengaluru" can only match
        # listings whose location text literally names Bengaluru.
        anchors = [{"country": code} for code in country_codes]
        if not anchors:
            anchors = [
                {"country": loc["country"]}
                for loc in current.get("locations") or []
                if isinstance(loc, dict) and loc.get("country")
            ]
        if anchors:
            updates["locations"] = list({tuple(sorted(a.items())): a for a in anchors}.values())
            replace.append("locations")
    elif country_codes:
        updates["locations"] = [{"country": code} for code in country_codes]
        replace.append("locations")

    # --- salary floor ---
    salary = _extract_salary(text)
    if salary:
        updates.update(salary)
        replace.extend(["salary_min", "salary_currency"])

    # --- experience ---
    max_match = _MAX_EXP_RE.search(text)
    if max_match:
        value = int(max_match.group(1))
        unit = max_match.group(2).lower()
        updates["experience_max_months"] = value * 12 if unit.startswith("year") else value
        replace.append("experience_max_months")
    elif _FRESHER_RE.search(text):
        updates["experience_max_months"] = 12
        replace.append("experience_max_months")

    min_match = _MIN_EXP_RE.search(text)
    if min_match and not _MAX_EXP_RE.search(text):
        updates["experience_min_months"] = int(min_match.group(1)) * 12
        replace.append("experience_min_months")

    # --- graduation year ---
    years: list[int] = []
    for pattern in (_GRAD_YEAR_RE, _GRAD_YEAR_PREFIX_RE):
        for match in pattern.finditer(text):
            years.append(int(match.group(1)))
    if years:
        updates["graduation_years"] = sorted(set(years))
        replace.append("graduation_years")
    elif _FINAL_YEAR_RE.search(text):
        updates["graduation_years"] = []  # ask instead of guessing
        updates["notes"] = ["final_year"]

    # --- freshness ---
    if _TODAY_RE.search(text):
        updates["posted_within_days"] = 3
    elif _WEEK_RE.search(text):
        updates["posted_within_days"] = 7
    elif _MONTH_RE.search(text):
        updates["posted_within_days"] = 30
    elif _RECENT_RE.search(text):
        updates["posted_within_days"] = 14
    if "posted_within_days" in updates:
        replace.append("posted_within_days")

    # --- stipend ---
    if _STIPEND_RE.search(text):
        updates["requires_stipend"] = True
        replace.append("requires_stipend")
    money = _MONEY_RE.search(text)
    if money and _STIPEND_RE.search(text):
        amount = _money_to_int(money.group(1), money.group(2))
        if amount:
            currency = "INR" if re.search(r"₹|inr|rs|lakh|lpa", lower) else (
                "USD" if re.search(r"\$|usd", lower) else "EUR"
            )
            updates["stipend_min"] = {"amount": amount, "currency": currency, "period": "month"}
            replace.append("stipend_min")

    # --- skills ---
    hits = extract_skills(text, limit=15)
    claimed = [h.canonical for h in hits]
    if claimed:
        # "I know X" is a candidate claim; "with X" is a requirement.
        claim_context = re.search(
            r"\b(i know|i have|i've|i am|my skills|experienced in|worked with|proficient)\b",
            lower,
        )
        target = "skills_preferred" if claim_context else "skills_required"
        bucket = updates.setdefault(target, [])
        _add_unique(bucket, claimed)
        if _REPLACE_RE.search(text):
            replace.append(target)

    # --- exclusions ---
    exclude = re.findall(r"\b(?:not|exclude|except|no)\s+([a-z0-9 .+#-]{2,30})", lower)
    if exclude:
        updates["exclude_keywords"] = [e.strip() for e in exclude[:4]]

    if "remote" in modes and any(loc.get("city") for loc in locations):
        updates["notes"] = list(updates.get("notes", [])) + ["remote_or_city"]

    confidence = min(1.0, 0.25 + 0.15 * len([k for k in updates if k != "notes"]))
    return Extraction(updates=updates, replace_keys=list(dict.fromkeys(replace)),
                      confidence=confidence)


def merge_filters(current: dict, updates: dict, replace_keys: list[str],
                  *, message_id: str | None = None,
                  provenance: dict | None = None) -> tuple[dict, dict]:
    # Copy list values: _add_unique appends in place, and a shared list would make
    # the old state look identical to the merged one.
    merged = empty_filters()
    for key, value in (current or {}).items():
        merged[key] = list(value) if isinstance(value, list) else value
    provenance = dict(provenance or {})
    for key, value in updates.items():
        if key not in FILTER_KEYS:
            continue
        if value in (None, [], {}, ""):
            if key in replace_keys:
                merged[key] = value
            continue
        if key in LIST_KEYS:
            if key in replace_keys:
                merged[key] = list(value)
            else:
                _add_unique(merged[key], value)
        else:
            merged[key] = value
        provenance[key] = {
            "value": merged.get(key),
            "confidence": 0.9 if key not in ("skills_preferred",) else 0.7,
            "source_message_id": message_id,
        }
    return merged, provenance


def followup_questions(filters: dict) -> list[dict]:
    questions: list[dict] = []
    if not filters.get("roles") and not filters.get("skills_required") \
            and not filters.get("skills_preferred"):
        questions.append({
            "id": "role",
            "question": "What kind of role should I look for - backend, frontend, full stack, "
                        "data/ML, DevOps, finance or something else?",
            "options": ["Backend", "Frontend", "Full stack", "Data / ML", "DevOps",
                        "Finance / accounting"],
        })
    if not filters.get("job_types"):
        questions.append({
            "id": "job_type",
            "question": "Are you looking for internships or full-time roles?",
            "options": ["Internship", "Full-time", "Either"],
        })
    if not filters.get("locations") and not filters.get("work_modes"):
        questions.append({
            "id": "location",
            "question": "Where would you like to work - a specific city, or remote?",
            "options": ["Remote", "Bengaluru", "Hyderabad", "Anywhere in India"],
        })
    if "internship" in (filters.get("job_types") or []) and not filters.get("graduation_years"):
        questions.append({
            "id": "graduation_year",
            "question": "Which graduation year should I check eligibility against?",
            "options": ["2026", "2027", "2028"],
        })
    return questions[:2]


def _salary_label(filters: dict) -> str | None:
    amount = filters.get("salary_min")
    if not amount:
        return None
    currency = (filters.get("salary_currency") or "").upper()
    amount = float(amount)
    if currency == "INR" and amount >= 100_000:
        return f"₹{amount / 100_000:g} LPA+"
    symbol = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}.get(currency, "")
    if amount >= 1000:
        return f"{symbol}{amount / 1000:g}k+"
    return f"{symbol}{amount:g}+"


def filter_chips(filters: dict) -> list[dict]:
    chips: list[dict] = []
    for role in filters.get("roles") or []:
        chips.append({"group": "Role", "key": "roles", "label": role.title()})
    for loc in filters.get("locations") or []:
        if loc.get("city"):
            chips.append({"group": "Location", "key": "locations",
                          "label": loc["city"], "value": loc["city"]})
        elif loc.get("state"):
            chips.append({"group": "Location", "key": "locations",
                          "label": loc["state"], "value": loc["state"]})
        elif loc.get("country"):
            code = loc["country"]
            chips.append({"group": "Location", "key": "locations",
                          "label": COUNTRY_NAMES.get(code, code), "value": code})
    for mode in filters.get("work_modes") or []:
        chips.append({"group": "Location", "key": "work_modes", "label": mode.title()})
    for job_type in filters.get("job_types") or []:
        chips.append({"group": "Type", "key": "job_types",
                      "label": job_type.replace("_", " ").title()})
    for year in filters.get("graduation_years") or []:
        chips.append({"group": "Eligibility", "key": "graduation_years", "label": f"{year} graduate"})
    if filters.get("experience_max_months"):
        chips.append({"group": "Eligibility", "key": "experience_max_months",
                      "label": f"≤ {filters['experience_max_months']} months experience"})
    if filters.get("requires_stipend"):
        chips.append({"group": "Type", "key": "requires_stipend", "label": "Paid / stipend"})
    salary_label = _salary_label(filters)
    if salary_label:
        chips.append({"group": "Pay", "key": "salary_min", "label": salary_label})
    for skill in filters.get("skills_required") or []:
        chips.append({"group": "Skills", "key": "skills_required", "label": skill})
    for skill in filters.get("skills_preferred") or []:
        if skill not in (filters.get("skills_required") or []):
            chips.append({"group": "Skills", "key": "skills_preferred", "label": skill})
    if filters.get("posted_within_days"):
        chips.append({"group": "Freshness", "key": "posted_within_days",
                      "label": f"Last {filters['posted_within_days']} days"})
    return chips


def summarize(filters: dict) -> str:
    parts: list[str] = []
    if filters.get("job_types"):
        parts.append(" / ".join(t.replace("_", " ") for t in filters["job_types"]))
    if filters.get("roles"):
        parts.append(", ".join(filters["roles"]))
    locations = [
        loc.get("city") or loc.get("state")
        or COUNTRY_NAMES.get(loc.get("country") or "", loc.get("country"))
        for loc in filters.get("locations") or []
    ]
    locations += [m for m in filters.get("work_modes") or []]
    if locations:
        parts.append(" or ".join(dict.fromkeys(locations)))
    salary_label = _salary_label(filters)
    if salary_label:
        parts.append(salary_label)
    if filters.get("graduation_years"):
        parts.append(", ".join(f"{y} graduates" for y in filters["graduation_years"]))
    if filters.get("skills_required"):
        parts.append("skills: " + ", ".join(filters["skills_required"][:4]))
    return " · ".join(p for p in parts if p) or "all open roles"


def canonicalize_skill_filters(filters: dict) -> dict:
    for key in ("skills_required", "skills_preferred"):
        values = [canonicalize(v) or v for v in filters.get(key) or []]
        filters[key] = list(dict.fromkeys(values))
    return filters
