"""The fact ledger and the deterministic validator with final veto.

The model may propose language. This module decides what is allowed to reach the
candidate's document. Every hard rule from the fidelity spec lives here, and the
same rules run in tests — prompt wording is never the safeguard.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.services.skills import extract_skills

_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?\s*%?")
_MONTHS = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DATE_RE = re.compile(
    rf"\b{_MONTHS}\.?\s*(?:19|20)\d{{2}}\b|\b(?:19|20)\d{{2}}\b", re.IGNORECASE
)
_ENTITY_RE = re.compile(r"\b[A-Z][\w&.'+-]*(?:\s+[A-Z][\w&.'+-]*){1,5}\b")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)

# Wording that raises the strength of a claim. If it is new to the block and does
# not already appear anywhere in the resume, it is a fabrication of seniority.
_ESCALATIONS = (
    "expert", "expertise", "mastery", "architected", "spearheaded", "principal",
    "staff engineer", "tech lead", "team lead", "head of",
)

_EDITABLE_KINDS = {"paragraph", "bullet", "table_cell"}
_NEVER_EDIT_KINDS = {"header", "footer", "heading", "contact"}

_MAX_GROWTH = 1.25
_MAX_EXTRA_CHARS = 200


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def numbers(text: str) -> list[str]:
    return [re.sub(r"\s+", "", token).replace(",", "") for token in _NUMBER_RE.findall(text or "")]


def dates(text: str) -> list[str]:
    return [normalize_space(match.group(0)).rstrip(".").lower()
            for match in _DATE_RE.finditer(text or "")]


def _entity_key(value: str) -> str:
    return normalize_space(value).lower()


def has_contact(text: str) -> bool:
    return bool(_EMAIL_RE.search(text) or _URL_RE.search(text))


@dataclass(slots=True)
class FactLedger:
    """Everything the candidate is allowed to claim."""

    numbers: set[str] = field(default_factory=set)
    skills: set[str] = field(default_factory=set)
    dates: set[str] = field(default_factory=set)
    entities: set[str] = field(default_factory=set)
    text: str = ""
    text_lower: str = ""

    @classmethod
    def build(
        cls,
        block_texts: Iterable[str],
        skills: Iterable[str],
        *,
        profile_items: Iterable[Any] = (),
        extra_text: str = "",
    ) -> FactLedger:
        text = "\n".join(part for part in block_texts if part)
        if extra_text:
            text = f"{text}\n{extra_text}"

        canonical = {skill for skill in skills if skill}
        canonical |= {hit.canonical for hit in extract_skills(text)}

        entities: set[str] = set()
        for item in profile_items:
            for value in (
                getattr(item, "organization", None),
                getattr(item, "title", None),
                getattr(item, "location", None),
            ):
                if value:
                    entities.add(_entity_key(str(value)))
        entities |= {_entity_key(match.group(0)) for match in _ENTITY_RE.finditer(text)}

        return cls(
            numbers=set(numbers(text)),
            skills=canonical,
            dates=set(dates(text)),
            entities=entities,
            text=text,
            text_lower=text.lower(),
        )

    def mentions(self, value: str) -> bool:
        return _entity_key(value) in self.text_lower


@dataclass
class ValidationResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)

    def add(self, reason: str) -> None:
        self.ok = False
        self.reasons.append(reason)


def max_chars_for(before: str) -> int:
    base = len(before.strip())
    return max(int(base * _MAX_GROWTH) + 24, base + 40) if base else 80


def is_editable_block(block: dict[str, Any]) -> bool:
    kind = str(block.get("kind") or "paragraph")
    text = str(block.get("text") or "").strip()
    if kind in _NEVER_EDIT_KINDS or kind not in _EDITABLE_KINDS:
        return False
    if len(text) < 12:
        return False
    if has_contact(text):
        # Contact lines are never rewritten; a real rewrite here risks the one
        # part of the resume the user cannot afford to lose.
        return False
    if _DATE_RE.search(text) and not re.search(r"[A-Za-z]{3,}", _DATE_RE.sub(" ", text)):
        return False
    return True


def validate_edit(
    before: str,
    after: str,
    *,
    block: dict[str, Any] | None,
    ledger: FactLedger,
    limit: int | None = None,
) -> ValidationResult:
    """Run every hard rule. An empty result means the edit is safe to apply."""
    result = ValidationResult(ok=True)
    clean_before = normalize_space(before)
    clean_after = normalize_space(after)

    if not clean_after:
        result.add("The rewritten text was empty, so it was not used.")
        return result
    if clean_after == clean_before:
        result.add("The edit did not change anything.")
        return result

    if block is not None and not is_editable_block(block):
        result.add("This block is structural (heading, contact or header), so it is never rewritten.")
        return result

    allowed = limit or max_chars_for(clean_before)
    if len(clean_after) > allowed:
        result.add(
            "The rewritten text is too long for the original line, so it was refused rather "
            "than allowed to overflow the layout."
        )

    before_numbers = set(numbers(clean_before))
    new_numbers = set(numbers(clean_after)) - before_numbers - ledger.numbers
    if new_numbers:
        result.add(
            "New numeric claim(s) not found anywhere in your resume: "
            + ", ".join(sorted(new_numbers))
            + "."
        )

    before_dates = set(dates(clean_before))
    after_dates = set(dates(clean_after))
    if after_dates - before_dates:
        result.add(
            "Dates were changed. Dates must stay exactly as they appear in your resume."
        )

    before_skills = {hit.canonical for hit in extract_skills(clean_before)}
    new_skills = {hit.canonical for hit in extract_skills(clean_after)} - before_skills
    unsupported = sorted(skill for skill in new_skills if skill not in ledger.skills)
    if unsupported:
        result.add(
            "Skill(s) not present anywhere in your resume were not added: "
            + ", ".join(unsupported)
            + ". Align your resume honestly instead."
        )

    lowered_after = clean_after.lower()
    lowered_before = clean_before.lower()
    for term in _ESCALATIONS:
        if term in lowered_after and term not in lowered_before and term not in ledger.text_lower:
            result.add(
                f"“{term.title()}” raises the strength of your experience beyond what the "
                "resume states, so it was not used."
            )

    for match in _ENTITY_RE.finditer(clean_after):
        value = match.group(0)
        if value.lower() in clean_before.lower() or _entity_key(value) in ledger.entities:
            continue
        if ledger.mentions(value):
            continue
        # An expansion of a technology already on the resume ("AWS" → "Amazon Web
        # Services") is the same claim, not a new one.
        if {hit.canonical for hit in extract_skills(value)} & ledger.skills:
            continue
        result.add(
            f"“{value}” does not appear anywhere in your resume, so it was not introduced."
        )

    if has_contact(clean_before):
        before_contacts = set(_EMAIL_RE.findall(clean_before)) | set(_URL_RE.findall(clean_before))
        after_contacts = set(_EMAIL_RE.findall(clean_after)) | set(_URL_RE.findall(clean_after))
        if before_contacts != after_contacts:
            result.add("Contact details and links are never rewritten.")

    return result
