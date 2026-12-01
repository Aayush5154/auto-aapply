"""Signup, login, refresh rotation and logout."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    REFRESH_COOKIE,
    current_user,
    optional_user,
)
from app.core.config import settings
from app.core.db import get_session
from app.core.errors import Conflict, Forbidden, Unauthorized
from app.core.ratelimit import client_key, enforce
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_csrf_token,
    new_refresh_token,
    refresh_expiry,
    verify_password,
)
from app.models import AuthSession, CandidateProfile, Resume, User
from app.schemas.auth import LoginIn, RegisterIn, SessionOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_PATH = "/api/v1/auth"


def _set_cookies(response: Response, access: str, refresh: str, csrf: str) -> None:
    common = {
        "secure": settings.secure_cookies,
        "samesite": "lax",
        "domain": settings.cookie_domain,
    }
    response.set_cookie(
        ACCESS_COOKIE, access, httponly=True, path="/",
        max_age=settings.access_token_minutes * 60, **common,
    )
    # The refresh token is only ever sent to the auth endpoints.
    response.set_cookie(
        REFRESH_COOKIE, refresh, httponly=True, path=REFRESH_PATH,
        max_age=settings.refresh_token_days * 86400, **common,
    )
    response.set_cookie(
        CSRF_COOKIE, csrf, httponly=False, path="/",
        max_age=settings.refresh_token_days * 86400, **common,
    )


def _clear_cookies(response: Response) -> None:
    for name, path in ((ACCESS_COOKIE, "/"), (REFRESH_COOKIE, REFRESH_PATH),
                       (CSRF_COOKIE, "/")):
        response.delete_cookie(name, path=path, domain=settings.cookie_domain)


async def _onboarding_complete(session: AsyncSession, user_id: uuid.UUID) -> bool:
    resume_count = await session.scalar(
        select(Resume.id).where(Resume.user_id == user_id, Resume.deleted_at.is_(None)).limit(1)
    )
    if resume_count:
        return True
    profile = await session.get(CandidateProfile, user_id)
    return bool(profile and (profile.headline or profile.graduation_year))


async def _start_session(session: AsyncSession, user: User, request: Request)-> tuple[str, str, str]:
    refresh = new_refresh_token()
    row = AuthSession(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh),
        family_id=uuid.uuid4(),
        user_agent=(request.headers.get("user-agent") or "")[:400] or None,
        expires_at=refresh_expiry(),
    )
    session.add(row)
    await session.flush()
    access = create_access_token(user.id, row.id)
    return access, refresh, new_csrf_token()


def _session_payload(user: User, csrf: str, onboarding: bool) -> SessionOut:
    return SessionOut(
        user=UserOut.model_validate(user),
        csrf_token=csrf,
        access_expires_at=(
            datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)
        ).replace(microsecond=0),
        onboarding_complete=onboarding,
    )


@router.post("/register", response_model=SessionOut, status_code=201)
async def register(payload: RegisterIn, request: Request, response: Response,
                   session: AsyncSession = Depends(get_session)) -> SessionOut:
    enforce(client_key(request, "register"), limit=8, window_seconds=3600)
    email = str(payload.email).lower()
    existing = await session.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise Conflict("An account with this email already exists.", code="email_taken")

    user = User(
        email=email,
        password_hash=await asyncio.to_thread(hash_password, payload.password),
        full_name=(payload.full_name or "").strip() or None,
        last_login_at=datetime.now(timezone.utc),
    )
    session.add(user)
    await session.flush()
    session.add(CandidateProfile(user_id=user.id))

    access, refresh, csrf = await _start_session(session, user, request)
    await session.commit()
    await session.refresh(user)
    _set_cookies(response, access, refresh, csrf)
    return _session_payload(user, csrf, False)


@router.post("/login", response_model=SessionOut)
async def login(payload: LoginIn, request: Request, response: Response,
                session: AsyncSession = Depends(get_session)) -> SessionOut:
    email = str(payload.email).lower()
    enforce(client_key(request, f"login:{email}"), limit=10, window_seconds=900)
    enforce(client_key(request, "login-ip"), limit=40, window_seconds=900)

    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        # Constant-ish work either way to avoid a timing oracle.
        await asyncio.to_thread(verify_password, payload.password, "$argon2id$v=19$m=65536,t=3,p=2$aaaaaaaaaaaaaaaa$aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        raise Unauthorized("Email or password is incorrect.", code="invalid_credentials")
    if not await asyncio.to_thread(verify_password, payload.password, user.password_hash):
        raise Unauthorized("Email or password is incorrect.", code="invalid_credentials")
    if not user.is_active:
        raise Forbidden("This account is disabled.", code="account_disabled")

    user.last_login_at = datetime.now(timezone.utc)
    access, refresh, csrf = await _start_session(session, user, request)
    onboarding = await _onboarding_complete(session, user.id)
    await session.commit()
    _set_cookies(response, access, refresh, csrf)
    return _session_payload(user, csrf, onboarding)


@router.post("/refresh", response_model=SessionOut)
async def refresh_tokens(request: Request, response: Response,
                         session: AsyncSession = Depends(get_session)) -> SessionOut:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        _clear_cookies(response)
        raise Unauthorized("Session expired. Please sign in again.", code="session_expired")

    row = await session.scalar(
        select(AuthSession).where(AuthSession.refresh_token_hash == hash_token(token))
    )
    if row is None:
        _clear_cookies(response)
        raise Unauthorized("Session expired. Please sign in again.", code="session_expired")

    if row.revoked_at is not None:
        # Reuse of a rotated token means the cookie leaked. Kill the whole family.
        await session.execute(
            update(AuthSession)
            .where(AuthSession.family_id == row.family_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
        await session.commit()
        _clear_cookies(response)
        raise Unauthorized(
            "This session was reused and has been revoked for safety. Please sign in again.",
            code="refresh_reuse_detected",
        )

    if row.expires_at < datetime.now(timezone.utc):
        _clear_cookies(response)
        raise Unauthorized("Session expired. Please sign in again.", code="session_expired")

    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        _clear_cookies(response)
        raise Unauthorized("Session expired. Please sign in again.", code="session_expired")

    refresh_value = new_refresh_token()
    new_row = AuthSession(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_value),
        family_id=row.family_id,
        user_agent=row.user_agent,
        ip_hash=row.ip_hash,
        expires_at=refresh_expiry(),
    )
    session.add(new_row)
    await session.flush()

    row.revoked_at = datetime.now(timezone.utc)
    row.replaced_by = new_row.id

    access = create_access_token(user.id, new_row.id)
    csrf = new_csrf_token()
    onboarding = await _onboarding_complete(session, user.id)
    await session.commit()
    _set_cookies(response, access, refresh_value, csrf)
    return _session_payload(user, csrf, onboarding)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response,
                 user: User = Depends(current_user),
                 session: AsyncSession = Depends(get_session)) -> Response:
    session_id = getattr(request.state, "session_id", None)
    if session_id:
        row = await session.get(AuthSession, session_id)
        if row is not None and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            await session.commit()
    _clear_cookies(response)
    response.status_code = 204
    return response


@router.get("/session", response_model=SessionOut)
async def read_session(response: Response,
                       user: User | None = Depends(optional_user),
                       session: AsyncSession = Depends(get_session)) -> SessionOut:
    if user is None:
        raise Unauthorized("Please sign in to continue.", code="not_authenticated")
    csrf = new_csrf_token()
    response.set_cookie(
        CSRF_COOKIE, csrf, httponly=False, path="/", samesite="lax",
        secure=settings.secure_cookies, domain=settings.cookie_domain,
        max_age=settings.refresh_token_days * 86400,
    )
    return _session_payload(user, csrf, await _onboarding_complete(session, user.id))


@router.delete("/account", status_code=204)
async def delete_account(response: Response, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> Response:
    """Soft-disable the account and revoke every session (data export lives in /me)."""
    user.is_active = False
    await session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await session.commit()
    _clear_cookies(response)
    response.status_code = 204
    return response
