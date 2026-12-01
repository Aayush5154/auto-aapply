"""Role families used by scoring, facets, browse filters and chat extraction.

Families are deliberately broad ("engineering" is a family, not a seniority
level). A title can only belong to one family for scoring; filters match every
requested family independently.
"""

from __future__ import annotations

import re

from sqlalchemy import or_
from sqlalchemy.sql.elements import ColumnElement

ROLE_FAMILIES: dict[str, tuple[str, ...]] = {
    "software_engineering": (
        "software", "backend", "back-end", "frontend", "front-end", "full stack", "fullstack",
        "sde", "developer", "engineer", "web", "api", "platform", "mobile", "android", "ios",
        "embedded", "game developer",
    ),
    "data_ml": (
        "data scientist", "machine learning", "ml ", " ai ", "ai/", "data engineer",
        "data analyst", "analytics", "nlp", "computer vision", "research scientist",
        "applied scientist", "llm", "business analyst", "bi ", "deep learning",
    ),
    "devops_security": (
        "devops", "sre", "site reliability", "infrastructure", "cloud", "security",
        "cyber", "platform engineer",
    ),
    "product": ("product manager", "product owner", "product lead", " pm ", "product management"),
    "design": ("designer", "design", "ux", " ui ", "user experience", "brand design"),
    "qa": ("qa", "quality", "test engineer", "sdet", "automation engineer", "manual tester"),
    "finance_accounting": (
        "finance", "financial", "accounting", "accountant", "accounts payable",
        "accounts receivable", "bookkeep", "audit", "taxation", "tax analyst", "treasury",
        "fp&a", "controller", "investment", "equity research", "credit analyst",
        "risk analyst", "underwriting", "actuar",
    ),
    "sales_marketing": (
        "sales", "marketing", "growth", "seo", "social media", "content", "brand",
        "demand generation", "business development", "partnership", "account executive",
        "go-to-market", "gtm", "communications", "public relations",
    ),
    "operations": (
        "operations", "supply chain", "logistics", "procurement", "warehouse",
        "program manager", "project manager", "chief of staff",
    ),
    "people_hr": (
        "recruit", "talent", "human resources", " hr ", "people partner", "people ops",
        "compensation", "payroll",
    ),
    "customer_support": (
        "customer support", "customer service", "customer success", "helpdesk",
        "technical support", "support specialist",
    ),
    "legal": ("legal", "counsel", "compliance", "paralegal", "company secretary"),
}

ROLE_FAMILY_LABELS: dict[str, str] = {
    "software_engineering": "Software Engineering",
    "data_ml": "Data & ML",
    "devops_security": "DevOps & Security",
    "product": "Product",
    "design": "Design",
    "qa": "QA & Testing",
    "finance_accounting": "Finance & Accounting",
    "sales_marketing": "Sales & Marketing",
    "operations": "Operations",
    "people_hr": "People & HR",
    "customer_support": "Customer Support",
    "legal": "Legal & Compliance",
}

_SHORT_TERM = re.compile(r"^[a-z0-9]{1,3}$|/")


def role_family_for(title: str) -> str:
    haystack = f" {title.lower()} "
    for family, keywords in ROLE_FAMILIES.items():
        if any(keyword in haystack for keyword in keywords):
            return family
    return "other"


def _term_clause(column, term: str) -> ColumnElement[bool]:  # noqa: ANN001
    cleaned = term.strip()
    if _SHORT_TERM.search(cleaned):
        return column.op("~*")(rf"\m{re.escape(cleaned)}\M")
    return column.ilike(f"%{cleaned}%")


def role_family_clause(column, families: list[str]) -> ColumnElement[bool] | None:  # noqa: ANN001
    """Match a title column against one or more role families.

    Only titles are matched: descriptions mention "finance" in company blurbs
    often enough that description matching would flood the result.
    """
    clauses: list[ColumnElement[bool]] = []
    for family in families:
        keywords = ROLE_FAMILIES.get(family)
        if not keywords:
            continue
        clauses.extend(_term_clause(column, keyword) for keyword in keywords)
    if not clauses:
        return None
    return or_(*clauses)


__all__ = ["ROLE_FAMILIES", "ROLE_FAMILY_LABELS", "role_family_for", "role_family_clause"]
