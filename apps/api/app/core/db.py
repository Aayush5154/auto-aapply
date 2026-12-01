"""Database engine, session factory and the declarative base."""

from collections.abc import AsyncIterator

from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    echo=False,
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    """Create extensions and tables. Alembic owns production migrations."""
    from app import models  # noqa: F401  (register metadata)

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS unaccent"))
        await conn.run_sync(Base.metadata.create_all)
        await apply_schema_upgrades(conn)


# `create_all` only adds missing objects; it never widens existing columns. Until
# Alembic is wired up, these idempotent statements keep already-populated
# databases in step with the model. Each one is safe to run repeatedly.
_SCHEMA_UPGRADES: tuple[str, ...] = (
    # Boards such as Databricks publish multi-city location strings well past the
    # original varchar(300) limit ("Alabama; Chicago, Illinois; ...").
    "ALTER TABLE jobs ALTER COLUMN location_raw TYPE TEXT",
)


async def apply_schema_upgrades(conn) -> None:
    for statement in _SCHEMA_UPGRADES:
        await conn.execute(text(statement))
