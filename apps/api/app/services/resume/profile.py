"""Heuristic resume -> structured profile extraction.

Every value keeps a ``source_ref`` back to the block it came from so the UI can
show evidence and the tailoring validator can prove a claim exists. Heuristics
prefer omissions over guesses: a missing graduation year becomes ``None``, never
an invented one.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date

from app.models.enums import DegreeLevel, ProfileItemKind
from app.services.resume.blocks import Block, DocumentLayout
from app.services.skills import canonicalize, category_of, extract_skills

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_RANGE_RE = re.compile(
    r"(?:(?P<m1>[A-Za-z]{3,9})\.?\s*['’]?\s*)?(?P<y1>(?:19|20)\d{2})"
    r"\s*(?:-|–|—|to|until|through)\s*"
    r"(?:(?P<m2>[A-Za-z]{3,9})\.?\s*['’]?\s*)?(?P<y2>(?:19|20)\d{2}|present|current|now|ongoing)",
    re.I,
)
_SINGLE_DATE_RE = re.compile(r"(?:(?P<m>[A-Za-z]{3,9})\.?\s*)?(?P<y>(?:19|20)\d{2})")

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"(?:(?:\+|00)\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,4}\d{2,4}")
_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s,;)]+|(?:linkedin\.com|github\.com)/[^\s,;)]+", re.I)

_SECTION_ALIASES: dict[str, set[str]] = {
    "summary": {"summary", "professional summary", "objective", "career objective", "profile",
                "about me", "about"},
    "experience": {"experience", "work experience", "professional experience", "employment",
                   "employment history", "work history", "career history", "internships",
                   "internship experience", "industry experience"},
    "education": {"education", "academics", "academic background", "academic details",
                  "educational qualifications", "qualifications", "education details"},
    "skills": {"skills", "technical skills", "technologies", "tech stack", "technical expertise",
               "core competencies", "skills & tools", "tools & technologies", "expertise"},
    "projects": {"projects", "personal projects", "academic projects", "selected projects",
                 "key projects", "project experience"},
    "certifications": {"certifications", "certificates", "licenses", "licenses & certifications",
                       "courses", "training"},
    "achievements": {"achievements", "awards", "honors", "honours", "accomplishments",
                     "awards & achievements", "extracurricular", "extracurricular activities",
                     "leadership", "activities"},
    "publications": {"publications", "papers", "research"},
}

_DEGREE_RE = re.compile(
    r"\b(ph\.?d|doctorate|m\.?tech|m\.?e\.?|m\.?s\.?c?|master'?s?|mba|b\.?tech|b\.?e\.?|"
    r"b\.?s\.?c?|bachelor'?s?|bca|mca|b\.?com|m\.?com|associate|diploma|high school|12th|"
    r"10th|secondary)\b",
    re.I,
)
_INSTITUTION_RE = re.compile(
    r"\b(university|college|institute|iit|nit|iiit|bits|school of|academy|polytechnic)\b", re.I
)
_FIELD_RE = re.compile(
    r"\b(computer science(?: and engineering)?|information technology|software engineering|"
    r"electronics(?: and communication)?|electrical engineering|mechanical engineering|"
    r"civil engineering|data science|artificial intelligence|mathematics|statistics|physics|"
    r"chemistry|economics|business administration|commerce|design|psychology)\b",
    re.I,
)

_BULLET_PREFIX = re.compile(r"^[\u2022\u25e6\u25aa\u25ab\u2023\u00b7\-–—*]\s*")

_TITLE_WORDS = (
    "engineer", "developer", "intern", "analyst", "scientist", "manager", "designer",
    "consultant", "architect", "lead", "associate", "specialist", "administrator",
    "researcher", "technician", "coordinator", "director", "founder", "president",
)


@dataclass
class ParsedItem:
    kind: str
    title: str | None = None
    organization: str | None = None
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False
    bullets: list[dict] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    url: str | None = None
    description: str | None = None
    sort_order: int = 0
    source_ref: dict = field(default_factory=dict)
    confidence: float = 0.7


@dataclass
class ParsedSkill:
    raw: str
    canonical: str
    category: str
    source_ref: dict = field(default_factory=dict)


@dataclass
class ParsedProfile:
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    headline: str | None = None
    summary: str | None = None
    current_location: str | None = None
    links: dict[str, str] = field(default_factory=dict)
    graduation_year: int | None = None
    degree_level: str = DegreeLevel.unknown.value
    field_of_study: str | None = None
    institution: str | None = None
    experience_months: int = 0
    items: list[ParsedItem] = field(default_factory=list)
    skills: list[ParsedSkill] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def confidence(self) -> float:
        score = 0.3
        if self.email:
            score += 0.1
        if self.items:
            score += 0.15
        if any(item.kind == ProfileItemKind.experience.value for item in self.items):
            score += 0.15
        if any(item.kind == ProfileItemKind.education.value for item in self.items):
            score += 0.15
        if self.skills:
            score += 0.1
        if self.graduation_year:
            score += 0.05
        return round(min(score, 0.95), 2)


def _normalize_heading(text: str) -> str:
    cleaned = re.sub(r"[^a-z& ]+", " ", text.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def _section_for(text: str) -> str | None:
    normalized = _normalize_heading(text)
    if not normalized or len(normalized) > 40:
        return None
    for section, aliases in _SECTION_ALIASES.items():
        if normalized in aliases:
            return section
    for section, aliases in _SECTION_ALIASES.items():
        if any(normalized == alias or normalized.startswith(alias + " ") for alias in aliases):
            return section
    return None


def detect_sections(blocks: list[Block]) -> tuple[dict[str, list[Block]], list[Block]]:
    sections: dict[str, list[Block]] = {"header": []}
    order: list[Block] = []
    current = "header"
    for block in blocks:
        if not block.text.strip():
            continue
        if block.kind in ("header", "footer"):
            continue
        section = _section_for(block.text)
        is_heading = block.kind == "heading" or (
            block.text.isupper() and len(block.text) <= 40
        )
        if section and (is_heading or len(block.text.split()) <= 4):
            current = section
            sections.setdefault(current, [])
            order.append(block)
            continue
        sections.setdefault(current, []).append(block)
    return sections, order


def _month_index(value: date) -> int:
    return value.year * 12 + value.month


def _last_day(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_date_range(text: str) -> tuple[date | None, date | None, bool]:
    match = _DATE_RANGE_RE.search(text)
    if not match:
        return None, None, False
    m1 = _MONTHS.get((match.group("m1") or "").lower())
    y1 = int(match.group("y1"))
    start = date(y1, m1, 1) if m1 else date(y1, 1, 1)

    end_raw = match.group("y2").lower()
    if end_raw in ("present", "current", "now", "ongoing"):
        return start, None, True
    m2 = _MONTHS.get((match.group("m2") or "").lower())
    y2 = int(match.group("y2"))
    end = _last_day(y2, m2) if m2 else date(y2, 12, 31)
    if end < start:
        end = _last_day(y2, 12) if m2 else date(y2, 12, 31)
    return start, end, False


def _strip_dates(text: str) -> str:
    cleaned = _DATE_RANGE_RE.sub(" ", text)
    cleaned = re.sub(r"\b(?:present|current|now|ongoing)\b", " ", cleaned, flags=re.I)
    return re.sub(r"\s{2,}", " ", cleaned).strip(" |,–—-·")


def _is_bullet(text: str) -> bool:
    return bool(_BULLET_PREFIX.match(text))


def _bullet_text(text: str) -> str:
    return _BULLET_PREFIX.sub("", text).strip()


def _looks_like_title(text: str) -> bool:
    lower = text.lower()
    return any(word in lower for word in _TITLE_WORDS)


def _split_entries(lines: list[Block]) -> list[list[Block]]:
    """Group lines into entries anchored on date ranges."""
    if not lines:
        return []
    anchors: list[int] = []
    for index, block in enumerate(lines):
        if parse_date_range(block.text)[0] is not None:
            anchors.append(index)
    if not anchors:
        return [lines]

    starts: list[int] = []
    for anchor in anchors:
        start = anchor
        if anchor > 0:
            previous = lines[anchor - 1]
            if (
                not parse_date_range(previous.text)[0]
                and not _is_bullet(previous.text)
                and len(previous.text) <= 100
            ):
                start = anchor - 1
        starts.append(max(0, start))

    # Ensure monotonic, non-overlapping starts.
    cleaned: list[int] = []
    for start in starts:
        if not cleaned or start > cleaned[-1]:
            cleaned.append(start)
    if cleaned and cleaned[0] > 0:
        cleaned[0] = 0

    entries: list[list[Block]] = []
    for index, start in enumerate(cleaned):
        end = cleaned[index + 1] if index + 1 < len(cleaned) else len(lines)
        entries.append(lines[start:end])
    return [entry for entry in entries if any(b.text.strip() for b in entry)]


def _split_title_org(header: str) -> tuple[str | None, str | None, str | None]:
    header = _strip_dates(header)
    for separator in (" at ", " @ ", " | ", " – ", " — ", " - ", " · "):
        if separator in header:
            left, right = header.split(separator, 1)
            left, right = left.strip(), right.strip()
            if _looks_like_title(left):
                return left, right or None, None
            return right or None, left or None, None
    if "," in header:
        left, right = [part.strip() for part in header.split(",", 1)]
        if _looks_like_title(left):
            return left, None, right or None
        if _looks_like_title(right):
            return right, None, left or None
    return (header or None), None, None


def _parse_experience_like(section: str, blocks: list[Block], start_order: int
                           ) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    for entry in _split_entries(blocks):
        header_block = entry[0]
        start, end, current = parse_date_range(header_block.text)
        title, organization, location = _split_title_org(header_block.text)

        rest = entry[1:]
        bullets: list[dict] = []
        description_parts: list[str] = []
        technologies: list[str] = []
        consumed_org = organization is not None

        for block in rest:
            text = block.text.strip()
            if not text:
                continue
            block_start, block_end, block_current = parse_date_range(text)
            if block_start and start is None:
                start, end, current = block_start, block_end, block_current
                continue
            if not consumed_org and len(text) <= 90 and (
                _INSTITUTION_RE.search(text) or re.search(r"\b(inc|ltd|llc|corp|technologies|"
                                                           r"labs|solutions|systems)\b", text, re.I)
            ):
                organization = text
                consumed_org = True
                continue
            if not location and len(text) <= 60 and re.search(
                r"\b(remote|hybrid|onsite|india|bangalore|bengaluru|mumbai|delhi|pune|"
                r"hyderabad|chennai|usa|united states|london|berlin|singapore)\b", text, re.I
            ) and not _looks_like_title(text):
                location = text
                continue
            if _is_bullet(text) or len(text) > 70:
                bullets.append({"text": _bullet_text(text), "block_id": block.id})
            else:
                description_parts.append(text)

        combined = " ".join([header_block.text] + [b["text"] for b in bullets]
                            + description_parts)
        for hit in extract_skills(combined, limit=15):
            if hit.canonical not in technologies:
                technologies.append(hit.canonical)

        if not bullets and description_parts:
            bullets = [{"text": part, "block_id": header_block.id}
                       for part in description_parts[:3]]
            description_parts = []

        kind = ProfileItemKind.internship.value if (
            section == "internships" or (title and "intern" in title.lower())
        ) else ProfileItemKind.experience.value

        items.append(ParsedItem(
            kind=kind,
            title=title,
            organization=organization,
            location=location,
            start_date=start,
            end_date=end,
            is_current=current,
            bullets=bullets,
            technologies=technologies,
            description=" ".join(description_parts) or None,
            sort_order=start_order + len(items),
            source_ref={"block_id": header_block.id, "page": header_block.page},
            confidence=0.8 if start else 0.6,
        ))
    return items


def _parse_projects(blocks: list[Block], start_order: int) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    for entry in _split_entries(blocks):
        header = entry[0]
        title = _strip_dates(header.text)
        title = re.split(r"\s[|–—-]\s", title)[0].strip() or None
        bullets: list[dict] = []
        combined = header.text
        for block in entry[1:]:
            text = block.text.strip()
            if not text:
                continue
            if _is_bullet(text) or len(text) > 60 or bullets:
                bullets.append({"text": _bullet_text(text), "block_id": block.id})
                combined += " " + text
            elif title is None:
                title = text
            else:
                bullets.append({"text": text, "block_id": block.id})
                combined += " " + text
        technologies = [hit.canonical for hit in extract_skills(combined, limit=12)]
        items.append(ParsedItem(
            kind=ProfileItemKind.project.value,
            title=title,
            bullets=bullets,
            technologies=technologies,
            sort_order=start_order + len(items),
            source_ref={"block_id": header.id, "page": header.page},
            confidence=0.65,
        ))
    return items


def _degree_level(text: str) -> str:
    lower = text.lower()
    if re.search(r"\b(ph\.?d|doctorate|doctoral)\b", lower):
        return DegreeLevel.doctorate.value
    if re.search(r"\b(m\.?tech|m\.?e\.?|m\.?s\.?c?|master'?s?|mba|mca|m\.?com)\b", lower):
        return DegreeLevel.master.value
    if re.search(r"\b(b\.?tech|b\.?e\.?|b\.?s\.?c?|bachelor'?s?|bca|b\.?com|b\.?a\.?)\b", lower):
        return DegreeLevel.bachelor.value
    if "associate" in lower or "diploma" in lower:
        return DegreeLevel.associate.value
    if re.search(r"\b(high school|12th|10th|secondary)\b", lower):
        return DegreeLevel.high_school.value
    return DegreeLevel.unknown.value


def _parse_education(blocks: list[Block], start_order: int
                     ) -> tuple[list[ParsedItem], int | None, str, str | None, str | None]:
    items: list[ParsedItem] = []
    graduation_year: int | None = None
    degree_level = DegreeLevel.unknown.value
    field_of_study: str | None = None
    institution: str | None = None

    lines = [b for b in blocks if b.text.strip()]
    for index, block in enumerate(lines):
        text = block.text.strip()
        degree_match = _DEGREE_RE.search(text)
        if not degree_match and not _INSTITUTION_RE.search(text):
            continue
        if degree_match and _degree_level(text) == DegreeLevel.unknown.value:
            continue

        window = [text]
        for offset in (-1, 1, 2):
            other = index + offset
            if 0 <= other < len(lines):
                window.append(lines[other].text.strip())

        start, end, _ = parse_date_range(text)
        if start is None:
            for candidate in window[1:]:
                candidate_start, candidate_end, _ = parse_date_range(candidate)
                if candidate_start:
                    start, end = candidate_start, candidate_end
                    break

        year_match = _SINGLE_DATE_RE.search(text)
        end_year = end.year if end else (int(year_match.group("y")) if year_match else None)

        if _degree_level(text) != DegreeLevel.unknown.value:
            degree_level = _degree_level(text)
        if field_of_study is None:
            field_match = _FIELD_RE.search(text) or next(
                (m for m in (_FIELD_RE.search(w) for w in window[1:]) if m), None
            )
            if field_match:
                field_of_study = field_match.group(1)
        if institution is None:
            for candidate in [text, *window[1:]]:
                if _INSTITUTION_RE.search(candidate):
                    institution = _strip_dates(candidate).strip(" ,|–—-") or None
                    break
        if end_year and (graduation_year is None or end_year > graduation_year):
            graduation_year = end_year

        items.append(ParsedItem(
            kind=ProfileItemKind.education.value,
            title=degree_match.group(0) if degree_match else text,
            organization=institution,
            start_date=start,
            end_date=end,
            sort_order=start_order + len(items),
            source_ref={"block_id": block.id, "page": block.page},
            confidence=0.75,
        ))
        if len(items) >= 4:
            break

    return items, graduation_year, degree_level, field_of_study, institution


def _parse_skills(blocks: list[Block]) -> list[ParsedSkill]:
    skills: dict[str, ParsedSkill] = {}
    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if len(text) > 400:
            continue
        tokens = re.split(r"[,|•·/;]|\s{2,}|\s-\s", text)
        for token in tokens:
            candidate = re.sub(r"\(.*?\)", "", token).strip(" .:-–—")
            if not candidate or len(candidate) > 40 or len(candidate.split()) > 5:
                continue
            canonical = canonicalize(candidate)
            key = canonical or candidate
            if key.lower() in skills:
                continue
            skills[key.lower()] = ParsedSkill(
                raw=candidate,
                canonical=key,
                category=category_of(key).value if canonical else "other",
                source_ref={"block_id": block.id, "page": block.page},
            )
        for hit in extract_skills(text, limit=25):
            key = hit.canonical
            if key.lower() not in skills:
                skills[key.lower()] = ParsedSkill(
                    raw=hit.alias or key, canonical=key,
                    category=category_of(key).value,
                    source_ref={"block_id": block.id, "page": block.page},
                )
    return list(skills.values())[:80]


def _experience_months(items: list[ParsedItem]) -> int:
    spans: list[tuple[int, int]] = []
    today = date.today()
    for item in items:
        if item.kind not in (ProfileItemKind.experience.value,
                             ProfileItemKind.internship.value):
            continue
        if item.start_date is None:
            continue
        end = item.end_date or today
        spans.append((_month_index(item.start_date), _month_index(end)))
    if not spans:
        return 0
    spans.sort()
    merged: list[list[int]] = [list(spans[0])]
    for start, end in spans[1:]:
        if start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return min(sum(end - start + 1 for start, end in merged), 600)


def _contact(blocks: list[Block], layout: DocumentLayout) -> tuple[str | None, str | None, dict]:
    full_text = layout.text
    email_match = _EMAIL_RE.search(full_text)
    phone = None
    for block in blocks:
        for match in _PHONE_RE.finditer(block.text):
            digits = re.sub(r"\D", "", match.group(0))
            if 10 <= len(digits) <= 15:
                phone = match.group(0).strip()
                break
        if phone:
            break
    links: dict[str, str] = {}
    for match in _LINK_RE.finditer(full_text):
        value = match.group(0).rstrip(".,;)")
        url = value if value.lower().startswith("http") else f"https://{value}"
        low = url.lower()
        if "linkedin" in low:
            links.setdefault("linkedin", url)
        elif "github" in low:
            links.setdefault("github", url)
        elif "leetcode" in low:
            links.setdefault("leetcode", url)
        else:
            links.setdefault("website", url)
    return (email_match.group(0) if email_match else None), phone, links


def _name_and_headline(header_blocks: list[Block]) -> tuple[str | None, str | None]:
    candidates = []
    for block in header_blocks:
        text = block.text.strip()
        if not text or _EMAIL_RE.search(text) or _LINK_RE.search(text):
            continue
        if re.search(r"\d{5,}", text) or len(text) > 90:
            continue
        candidates.append((block, text))
    if not candidates:
        return None, None
    name_block, name = candidates[0]
    name = re.sub(r"\s{2,}", " ", name).strip(" |,·–—-")
    headline = None
    for block, text in candidates[1:]:
        if block.kind == "heading" or len(text) <= 100:
            headline = text
            break
    return (name or None), headline


def build_profile(layout: DocumentLayout) -> ParsedProfile:
    blocks = layout.blocks
    sections, _ = detect_sections(blocks)
    profile = ParsedProfile()

    header = sections.get("header", [])[:6]
    profile.name, profile.headline = _name_and_headline(header)
    profile.email, profile.phone, profile.links = _contact(blocks, layout)

    summary_blocks = sections.get("summary", [])
    if summary_blocks:
        profile.summary = " ".join(b.text.strip() for b in summary_blocks)[:1200]

    experience_blocks = sections.get("experience", [])
    items: list[ParsedItem] = []
    if experience_blocks:
        items.extend(_parse_experience_like("experience", experience_blocks, 0))
    items.extend(_parse_projects(sections.get("projects", []), len(items)))

    education_items, graduation_year, degree_level, field_of_study, institution = \
        _parse_education(sections.get("education", []), len(items))
    items.extend(education_items)
    profile.graduation_year = graduation_year
    profile.degree_level = degree_level
    profile.field_of_study = field_of_study
    profile.institution = institution

    profile.items = items
    profile.skills = _parse_skills(
        sections.get("skills", []) or [b for b in blocks if b.kind not in ("header", "footer")]
    )
    profile.experience_months = _experience_months(items)

    if profile.graduation_year is None and any(
        item.kind == ProfileItemKind.education.value for item in items
    ):
        profile.warnings.append(
            "No graduation year was stated in the document, so eligibility that depends on "
            "it will be marked as unknown rather than guessed."
        )
    if not profile.items:
        profile.warnings.append(
            "No clear experience, project or education entries were detected. Review the "
            "parsed profile and correct it before relying on match scores."
        )
    return profile
