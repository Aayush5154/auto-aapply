"""Test harness: isolated database, app client and auth helpers."""

from __future__ import annotations

import os
import uuid

os.environ["DATABASE_URL"] = (
    "postgresql+asyncpg://autoapply:autoapply@localhost:55432/autoapply_test"
)
os.environ["APP_ENV"] = "test"
os.environ["LLM_PROVIDER"] = "none"
os.environ["AUTO_INIT_DB"] = "false"
os.environ["SECURE_COOKIES"] = "false"
os.environ["CORS_ORIGINS"] = "http://test"

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.core.http import close_client  # noqa: E402
from app.core.ratelimit import _WINDOWS  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
async def schema():
    import app.models  # noqa: F401

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS unaccent"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    # The ASGI test transport does not run the app lifespan, so close the shared
    # HTTP client here; leaving it to the GC can crash the interpreter at exit.
    await close_client()
    await engine.dispose()


@pytest.fixture
async def clean(schema):
    _WINDOWS.clear()
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
async def session(clean):
    async with SessionLocal() as db:
        yield db


@pytest.fixture
async def client(clean):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
        yield api


async def register(client: httpx.AsyncClient, email: str | None = None,
                   password: str = "correct horse battery") -> dict:
    email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Test User"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    client.headers["x-csrf-token"] = payload["csrf_token"]
    return payload


@pytest.fixture
def register_user(client):
    async def _register(email: str | None = None) -> dict:
        return await register(client, email)

    return _register
