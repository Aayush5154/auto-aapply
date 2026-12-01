"""Deterministic salary extraction from job descriptions.

Boards only rarely publish structured pay. Where a description states a figure
explicitly ("₹12-18 LPA", "$120,000 - $150,000", "€60k"), it is parsed here and
stored on the job. Nothing is inferred: no figure, no salary. All comparisons in
the search API annualise whatever period the posting used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_AMOUNT = r"\d[\d,]*(?:\.\d+)?"

_PERIOD = (
    r"(?P<p>\s*(?:per\s+annum|per\s+year|per\s+month|per\s+hour|a\s+year|"
    r"annually|monthly|hourly|p\.?\s?a\.?|/\s*(?:year|yr|month|hour|hr)))"
)

_INR_UNIT_RANGE = re.compile(
    rf"(?P<a>{_AMOUNT})\s*(?:-|–|to)\s*(?P<b>{_AMOUNT})\s*"
    rf"(?P<u>lpa|lakhs?|lacs?)\b{_PERIOD}?",
    re.I,
)
_INR_UNIT_SINGLE = re.compile(
    rf"(?<!\d)(?P<a>{_AMOUNT})\s*(?P<u>lpa|lakhs?|lacs?)\b{_PERIOD}?",
    re.I,
)
_INR_CURRENCY_RANGE = re.compile(
    rf"(?:₹|rs\.?\s*|inr\s*)(?P<a>{_AMOUNT})\s*(?:-|–|to)\s*(?:₹|rs\.?\s*|inr\s*)?"
    rf"(?P<b>{_AMOUNT})\s*(?P<k>k|thousand)?{_PERIOD}?",
    re.I,
)
_INR_CURRENCY_SINGLE = re.compile(
    rf"(?:₹|rs\.?\s*|inr\s*)(?P<a>{_AMOUNT})\s*(?P<k>k|thousand)?{_PERIOD}?",
    re.I,
)
_MONEY_RANGE = re.compile(
    rf"(?P<cs>\$|usd\s*|€|eur\s*|£|gbp\s*)(?P<a>{_AMOUNT})\s*(?P<ka>k|thousand)?\s*"
    rf"(?:-|–|to)\s*(?:\$|usd\s*|€|eur\s*|£|gbp\s*)?(?P<b>{_AMOUNT})\s*"
    rf"(?P<kb>k|thousand)?{_PERIOD}?",
    re.I,
)
_MONEY_SINGLE = re.compile(
    rf"(?P<cs>\$|usd\s*|€|eur\s*|£|gbp\s*)(?P<a>{_AMOUNT})\s*(?P<k>k|thousand)?{_PERIOD}?",
    re.I,
)

_CURRENCY_OF = {"$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP",
                "gbp": "GBP", "₹": "INR", "rs": "INR", "inr": "INR"}

_PERIOD_OF = {
    "per annum": "year", "per year": "year", "a year": "year", "annually": "year",
    "p.a": "year", "pa": "year", "/year": "year", "/yr": "year", "year": "year",
    "yr": "year", "per month": "month", "monthly": "month", "/month": "month",
    "month": "month", "per hour": "hour", "hourly": "hour", "/hour": "hour",
    "/hr": "hour", "hour": "hour", "hr": "hour",
}


@dataclass(frozen=True)
class SalaryRange:
    min: float | None
    max: float | None
    currency: str
    period: str

    def annualized_min(self) -> float | None:
        return annualize(self.min, self.period)

    def annualized_max(self) -> float | None:
        return annualize(self.max, self.period)


def annualize(amount: float | None, period: str | None) -> float | None:
    if amount is None:
        return None
    factor = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}.get(
        (period or "year").lower(), 1
    )
    return amount * factor


def _number(raw: str) -> float | None:
    cleaned = raw.replace(",", "").strip()
    # "€60.000" is European thousands notation, not sixty.
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _period(raw: str | None) -> str | None:
    if not raw:
        return None
    key = re.sub(r"\s+", " ", raw.strip().lower())
    for suffix in ("year", "yr", "month", "hour", "hr"):
        if key.endswith(suffix) or key.endswith(f"/{suffix}"):
            return {"yr": "year", "hr": "hour"}.get(suffix, suffix)
    if key.endswith("annum") or key.endswith("annually") or "a." in key:
        return "year"
    return _PERIOD_OF.get(key)


def _currency(raw: str | None) -> str:
    if not raw:
        return "INR"
    return _CURRENCY_OF.get(raw.strip().lower(), "USD")


_PAY_CONTEXT = re.compile(
    r"\b(salary|ctc|compensation|comp|pay|package|stipend|remuneration|per\s+annum|"
    r"annually|p\.?\s?a\.?)\b",
    re.I,
)


def _has_pay_context(text: str, match: re.Match[str]) -> bool:
    window = text[max(0, match.start() - 80): match.end() + 40]
    return bool(_PAY_CONTEXT.search(window))


def _inr_unit(match: re.Match[str]) -> SalaryRange | None:
    low, high = _number(match.group("a")), _number(match.group("b")) if "b" in match.groupdict() else None  # noqa: E501
    unit = match.group("u").lower()
    multiplier = 100_000
    if unit.startswith("lac") or unit.startswith("lakh"):
        multiplier = 100_000
    low = None if low is None else low * multiplier
    high = None if high is None else high * multiplier
    if low is None:
        return None
    period = _period(match.groupdict().get("p")) or "year"
    return SalaryRange(low, high, "INR", period)


def _money(match: re.Match[str], currency: str | None = None) -> SalaryRange | None:
    groups = match.groupdict()
    low, high = _number(groups["a"]), _number(groups.get("b") or "")
    if groups.get("ka"):
        low = None if low is None else low * 1000
    if groups.get("kb"):
        high = None if high is None else high * 1000
    if groups.get("k") and low is not None:
        low *= 1000
    if low is None:
        return None
    currency = currency or _currency(groups.get("cs"))
    explicit = _period(groups.get("p"))
    if explicit:
        period = explicit
    else:
        # Big undecorated figures are annual (the convention on job boards);
        # small ones are ambiguous between hourly and daily, so they are skipped.
        threshold = 100_000 if currency == "INR" else 10_000
        if (low or 0) < threshold and (high or low or 0) < threshold:
            return None
        period = "year"
    return SalaryRange(low, high, currency, period)


def _first_match(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    match = pattern.search(text)
    if match is None or not match.group(0).strip():
        return None
    return match


def parse_salary_text(text: str | None) -> SalaryRange | None:
    """Return the first explicit salary statement, or None. Never guesses."""
    if not text:
        return None
    haystack = text[:30_000]

    match = _first_match(_INR_UNIT_RANGE, haystack)
    if match:
        parsed = _inr_unit(match)
        if parsed and (match.group("u").lower() == "lpa" or _has_pay_context(haystack, match)):
            # A monthly LPA statement ("2.5 lakhs per month") is unusual but real.
            if parsed.period == "month" and parsed.min:
                return SalaryRange(parsed.min, parsed.max, "INR", "month")
            return parsed

    match = _first_match(_MONEY_RANGE, haystack)
    if match:
        parsed = _money(match)
        if parsed:
            return parsed

    match = _first_match(_INR_CURRENCY_RANGE, haystack)
    if match:
        parsed = _money(match, "INR")
        if parsed:
            return parsed

    match = _first_match(_INR_UNIT_SINGLE, haystack)
    if match:
        parsed = _inr_unit(match)
        if parsed and (match.group("u").lower() == "lpa" or _has_pay_context(haystack, match)):
            return parsed

    match = _first_match(_MONEY_SINGLE, haystack)
    if match:
        parsed = _money(match)
        if parsed:
            return parsed

    match = _first_match(_INR_CURRENCY_SINGLE, haystack)
    if match:
        parsed = _money(match, "INR")
        if parsed:
            return parsed
    return None


def annual_salary_floor(text: str | None) -> tuple[float, str] | None:
    """Lower bound of an explicit pay statement, annualised (used by chat)."""
    parsed = parse_salary_text(text)
    if parsed is None:
        return None
    lower = parsed.annualized_min()
    upper = parsed.annualized_max()
    value = lower if lower is not None else upper
    if value is None:
        return None
    return float(value), parsed.currency


__all__ = ["SalaryRange", "annualize", "parse_salary_text", "annual_salary_floor"]
