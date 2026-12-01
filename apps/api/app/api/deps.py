"""Request dependencies: session, identity and CSRF."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_token
from app.models import AuthSession, User

ACCESS_COOKIE = "aa_access"
REFRESH_COOKIE = "aa_refresh"
CSRF_COOKIE = "aa_csrf"
CSRF_HEADER = "x-csrf-token"


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


def access_token_from(request: Request) -> str | None:
    return _bearer_token(request) or request.cookies.get(ACCESS_COOKIE)


async def optional_user(
    request: Request, session: AsyncSession = Depends(get_session),
) -> User | None:
    token = access_token_from(request)
    if not token:
        return None
    payload = decode_token(token)
    if not payload or payload.get("typ") != "access":
        return None
    try:
        user_id = payload["sub"]
        session_id = payload["sid"]
    except KeyError:
        return None

    auth_session = await session.get(AuthSession, session_id)
    if auth_session is None or auth_session.revoked_at is not None:
        return None
    if str(auth_session.user_id) != str(user_id):
        return None
    if auth_session.expires_at and auth_session.expires_at < datetime.now(timezone.utc):
        return None

    user = await session.get(User, auth_session.user_id)
    if user is None or not user.is_active:
        return None
    request.state.user_id = user.id
    request.state.session_id = auth_session.id
    return user


async def current_user(
    request: Request, session: AsyncSession = Depends(get_session),
) -> User:
    user = await optional_user(request, session)
    if user is None:
        raise Unauthorized("Please sign in to continue.", code="not_authenticated")
    return user


def require_csrf(request: Request) -> None:
    """Double-submit check for cookie-authenticated state changes.

    Bearer-token clients (tests, scripts) are exempt: a browser never sends the
    Authorization header on its own, so they are not exposed to CSRF.
    """
    if _bearer_token(request):
        return
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or cookie != header:
        raise Forbidden(
            "Your session security token is missing or expired. Refresh the page and retry.",
            code="csrf_failed",
        )


__all__ = [
    "ACCESS_COOKIE", "REFRESH_COOKIE", "CSRF_COOKIE", "CSRF_HEADER",
    "access_token_from", "current_user", "optional_user", "require_csrf",
]
