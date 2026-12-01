"""Shared SQL predicates for search and browse.

Both code paths must mean the same thing by "remote", "internship" or "salary
above X". Keeping the predicates here avoids the two drifting apart.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, or_
from sqlalchemy.sql.elements import ColumnElement

from app.models import Company, Job
from app.models.enums import EmploymentType
from app.services.jobs.families import role_family_clause
from app.services.jobs.locations import any_location_clause


def annual_salary_expr() -> ColumnElement:
    """Pay normalised to a yearly figure, using the job's own period."""
    amount = func.coalesce(Job.salary_max, Job.salary_min)
    period = func.lower(func.coalesce(Job.salary_period, "year"))
    factor = case(
        (period.in_(("month", "monthly")), 12),
        (period.in_(("week", "weekly")), 52),
        (period.in_(("day", "daily")), 260),
        (period.in_(("hour", "hourly")), 2080),
        else_=1,
    )
    return amount * factor


def salary_clause(minimum: float, currency: str | None = None) -> ColumnElement[bool]:
    # A currency mismatch makes the numbers incomparable, so a salary filter
    # only matches listings priced in the requested currency.
    clauses: list[ColumnElement[bool]] = [annual_salary_expr() >= minimum]
    if currency:
        clauses.append(func.upper(func.coalesce(Job.salary_currency, "")) == currency.upper())
    return and_(*clauses)


def apply_hard_filters(query, filters: dict):  # noqa: ANN001
    job_types = [t for t in (filters.get("job_types") or []) if t]
    if job_types:
        # "Internships only" is a hard intent: a listing whose type the board did
        # not state is not counted as an internship. A title that says "Intern"
        # still qualifies, and unknown types stay in scope for full-time searches.
        clauses = [Job.employment_type.in_(job_types)]
        if EmploymentType.internship.value in job_types:
            # Word-bounded: "%intern%" would match "International" and "Internal".
            clauses.append(Job.title.op("~*")(r"\mintern(ship)?s?\M"))
        if EmploymentType.full_time.value in job_types:
            clauses.append(Job.employment_type == "unknown")
        query = query.where(or_(*clauses))

    work_modes = [w for w in (filters.get("work_modes") or []) if w]
    if work_modes:
        # "Remote only" is a hard intent: an unlabelled listing cannot be assumed
        # remote. Losing recall here is preferable to showing on-site roles.
        query = query.where(Job.workplace_type.in_(work_modes))

    locations = [loc for loc in (filters.get("locations") or []) if isinstance(loc, dict)]
    location_clause = any_location_clause(Job.location_raw, Job.locations, locations)
    if location_clause is not None:
        query = query.where(location_clause)

    families = [f for f in (filters.get("role_families") or []) if f]
    family_clause = role_family_clause(Job.title_normalized, families)
    if family_clause is not None:
        query = query.where(family_clause)

    salary_min = filters.get("salary_min")
    if salary_min:
        query = query.where(salary_clause(float(salary_min), filters.get("salary_currency")))

    days = filters.get("posted_within_days")
    if days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=int(days))
        query = query.where(Job.posted_at.is_not(None), Job.posted_at >= cutoff)

    exclude = [c for c in (filters.get("exclude_companies") or []) if c]
    if exclude:
        for name in exclude:
            query = query.where(func.lower(Company.name).not_like(f"%{name.lower()}%"))

    keywords = [k for k in (filters.get("include_keywords") or []) if k]
    for keyword in keywords:
        query = query.where(or_(
            Job.title.ilike(f"%{keyword}%"), Job.description_text.ilike(f"%{keyword}%")
        ))

    return query


__all__ = ["annual_salary_expr", "salary_clause", "apply_hard_filters"]
