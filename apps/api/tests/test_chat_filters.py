"""Natural-language preferences: roles, state/city, salary and chips."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.chat.agent import _fallback_reply
from app.services.chat.filters import (
    empty_filters,
    extract_filters,
    filter_chips,
    merge_filters,
    summarize,
)


def merged(text: str) -> dict:
    extraction = extract_filters(text)
    filters, _ = merge_filters(empty_filters(), extraction.updates, extraction.replace_keys)
    return filters


def test_finance_and_state_and_salary():
    filters = merged("finance roles in Karnataka paying at least 12 LPA")
    assert filters["role_families"] == ["finance_accounting"]
    assert filters["locations"] == [{"state": "Karnataka", "country": "IN"}]
    assert filters["salary_min"] == 1_200_000
    assert filters["salary_currency"] == "INR"


def test_ml_and_devops_are_distinct_families():
    filters = merged("ml or devops jobs in Bengaluru")
    assert "data_ml" in filters["role_families"]
    assert "devops_security" in filters["role_families"]
    assert filters["locations"] == [{"city": "Bengaluru", "country": "IN"}]


def test_accounting_city_search():
    filters = merged("accounting jobs in Pune")
    assert filters["role_families"] == ["finance_accounting"]
    assert filters["locations"] == [{"city": "Pune", "country": "IN"}]


def test_sales_marketing_roles():
    filters = merged("sales and marketing roles")
    assert filters["role_families"] == ["sales_marketing"]


def test_salary_is_not_invented_from_unrelated_numbers():
    filters = merged("we serve 10 lakh users")
    assert filters["salary_min"] is None
    assert filters["salary_currency"] is None


def test_remote_india_keeps_country_anchor():
    filters = merged("remote software engineer roles in India")
    assert filters["work_modes"] == ["remote"]
    assert filters["locations"] == [{"country": "IN"}]


def test_chips_and_summary_show_readable_labels():
    filters = merged("backend engineer in India with salary above 20 LPA")
    chips = filter_chips(filters)
    labels = {chip["label"] for chip in chips}
    assert "₹20 LPA+" in labels
    assert "India" in labels
    assert "India" in summarize(filters)


def test_empty_salary_search_explains_pay_coverage():
    filters = merged("finance roles in Karnataka paying at least 12 LPA")
    empty = SimpleNamespace(items=[], relaxed=[])
    text = _fallback_reply(filters, empty, [], has_resume=True)
    assert "₹12 LPA+" in text
    assert "unstated" in text

    no_salary = merged("finance roles in Karnataka")
    text = _fallback_reply(no_salary, empty, [], has_resume=True)
    assert "unstated" not in text
