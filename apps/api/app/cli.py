"""Operational CLI.

    python -m app.cli init
    python -m app.cli seed
    python -m app.cli ingest --source greenhouse,lever --limit 5
    python -m app.cli verify --days 7 --limit 300
    python -m app.cli canonicalize
    python -m app.cli backfill
    python -m app.cli stats
    python -m app.cli create-user you@example.com "a strong password"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import SessionLocal, engine, init_db
from app.core.security import hash_password
from app.models import (
    Company,
    Conversation,
    Job,
    JobSource,
    Match,
    Resume,
    SourceCompany,
    User,
)
from app.models.enums import JobStatus


def _print(data: dict | list) -> None:
    print(json.dumps(data, indent=2, default=str))


async def cmd_init(_: argparse.Namespace) -> None:
    await init_db()
    _print({"status": "ok", "message": "schema created (extensions + tables)"})


async def cmd_seed(_: argparse.Namespace) -> None:
    from app.services.jobs.ingest import ensure_sources

    async with SessionLocal() as session:
        sources = await ensure_sources(session)
        await session.commit()
        companies = await session.scalar(select(func.count()).select_from(SourceCompany))
        _print({
            "sources": sorted(sources),
            "companies": int(companies or 0),
            "note": "Registry is a coverage list, not a global job index.",
        })


async def cmd_ingest(args: argparse.Namespace) -> None:
    from app.services.jobs.ingest import canonicalize_duplicates, sync_all

    async with SessionLocal() as session:
        source_keys = [s.strip() for s in args.source.split(",")] if args.source else None
        tokens = [c.strip() for c in args.company.split(",")] if args.company else None
        summary = await sync_all(session, source_keys, company_limit=args.limit,
                                 company_tokens=tokens)
        collapsed = await canonicalize_duplicates(session)
        await session.commit()
        summary["duplicates_collapsed"] = collapsed
        _print(summary)


async def cmd_verify(args: argparse.Namespace) -> None:
    from app.services.jobs.verify import mark_stale_jobs, verify_many

    async with SessionLocal() as session:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
        query = select(Job).where(
            Job.is_indexed.is_(True), Job.status != JobStatus.closed.value,
        )
        if not args.force:
            query = query.where(
                (Job.status_verified_at.is_(None)) | (Job.status_verified_at < cutoff)
            )
        jobs = list((await session.scalars(
            query.order_by(Job.status_verified_at.asc().nullsfirst()).limit(args.limit)
        )).all())
        counts = await verify_many(session, jobs)
        stale = await mark_stale_jobs(session, days=args.stale_days)
        await session.commit()
        _print({"checked": len(jobs), **counts, "marked_stale": stale})


async def cmd_canonicalize(_: argparse.Namespace) -> None:
    from app.services.jobs.ingest import canonicalize_duplicates

    async with SessionLocal() as session:
        collapsed = await canonicalize_duplicates(session)
        await session.commit()
        _print({"collapsed": collapsed})


async def cmd_backfill(args: argparse.Namespace) -> None:
    from app.services.jobs.ingest import backfill_requirements

    async with SessionLocal() as session:
        count = await backfill_requirements(session, limit=args.limit)
        await session.commit()
        _print({"requirements_extracted": count})


async def cmd_stats(_: argparse.Namespace) -> None:
    async with SessionLocal() as session:
        async def count(model, *where) -> int:  # noqa: ANN001
            return int(await session.scalar(
                select(func.count()).select_from(model).where(*where)
            ) or 0)

        by_status = {}
        for status in JobStatus:
            by_status[status.value] = await count(Job, Job.status == status.value)

        sources = (await session.scalars(select(JobSource).order_by(JobSource.key))).all()
        source_rows = []
        for source in sources:
            source_rows.append({
                "key": source.key,
                "jobs": await count(Job, Job.source_id == source.id,
                                    Job.canonical_job_id.is_(None)),
                "last_sync_at": source.last_sync_at,
                "health": source.health,
            })

        _print({
            "users": await count(User),
            "resumes": await count(Resume, Resume.deleted_at.is_(None)),
            "companies": await count(Company),
            "tracked_boards": await count(SourceCompany, SourceCompany.enabled.is_(True)),
            "jobs_total": await count(Job, Job.canonical_job_id.is_(None)),
            "jobs_by_status": by_status,
            "conversations": await count(Conversation),
            "matches": await count(Match),
            "sources": source_rows,
            "llm_provider": settings.llm_provider,
        })


async def cmd_create_user(args: argparse.Namespace) -> None:
    email = args.email.lower()
    async with SessionLocal() as session:
        existing = await session.scalar(select(User.id).where(User.email == email))
        if existing is not None:
            print(f"user already exists: {email}", file=sys.stderr)
            raise SystemExit(1)
        user = User(
            email=email,
            password_hash=hash_password(args.password),
            full_name=args.name,
            last_login_at=datetime.now(timezone.utc),
        )
        session.add(user)
        await session.commit()
        _print({"created": str(user.id), "email": email})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="autoapply", description="AutoApply AI operations")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create extensions and tables").set_defaults(func=cmd_init)
    sub.add_parser("seed", help="seed sources and the company board registry").set_defaults(
        func=cmd_seed
    )
    sub.add_parser("canonicalize", help="collapse cross-board duplicates").set_defaults(
        func=cmd_canonicalize
    )
    sub.add_parser("stats", help="print database counts").set_defaults(func=cmd_stats)

    ingest = sub.add_parser("ingest", help="sync company boards")
    ingest.add_argument("--source", default=None, help="comma separated source keys")
    ingest.add_argument("--limit", type=int, default=None, help="max boards to sync")
    ingest.add_argument("--company", default=None,
                        help="comma separated board tokens (targeted retry)")
    ingest.set_defaults(func=cmd_ingest)

    verify = sub.add_parser("verify", help="re-verify indexed jobs")
    verify.add_argument("--days", type=int, default=1)
    verify.add_argument("--limit", type=int, default=300)
    verify.add_argument("--stale-days", type=int, default=45)
    verify.add_argument("--force", action="store_true", help="ignore the freshness window")
    verify.set_defaults(func=cmd_verify)

    backfill = sub.add_parser("backfill", help="extract missing job requirements")
    backfill.add_argument("--limit", type=int, default=None)
    backfill.set_defaults(func=cmd_backfill)

    create_user = sub.add_parser("create-user", help="create a local account")
    create_user.add_argument("email")
    create_user.add_argument("password")
    create_user.add_argument("--name", default=None)
    create_user.set_defaults(func=cmd_create_user)

    return parser


async def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        await args.func(args)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
