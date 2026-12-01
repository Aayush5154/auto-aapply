"""Salary parsing: explicit figures only, annualised honestly."""

from __future__ import annotations

from app.services.jobs.salary import annual_salary_floor, annualize, parse_salary_text


def test_lpa_range_parses_to_rupees_per_year():
    parsed = parse_salary_text("CTC: ₹12-18 LPA")
    assert parsed is not None
    assert (parsed.min, parsed.max) == (1_200_000, 1_800_000)
    assert parsed.currency == "INR"
    assert parsed.annualized_min() == 1_200_000


def test_foreign_range_uses_native_currency():
    parsed = parse_salary_text("€60.000 - €80.000 per year")
    assert parsed is not None
    assert (parsed.min, parsed.max) == (60_000, 80_000)
    assert parsed.currency == "EUR"


def test_hourly_pay_is_annualised_for_comparison():
    parsed = parse_salary_text("$45 per hour")
    assert parsed is not None
    assert parsed.period == "hour"
    assert parsed.annualized_min() == 45 * 2080


def test_unrelated_lakh_mention_is_not_salary():
    assert parse_salary_text("We serve 10 lakh users across India") is None


def test_no_figure_means_no_salary():
    assert parse_salary_text("Competitive compensation") is None


def test_annual_floor_returns_lower_bound():
    floor = annual_salary_floor("Salary: ₹15-20 LPA")
    assert floor == (1_500_000, "INR")


def test_annualize_handles_known_periods():
    assert annualize(50_000, "month") == 600_000
    assert annualize(1_000, "week") == 52_000
    assert annualize(1_200_000, "year") == 1_200_000
