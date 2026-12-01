"""FastAPI application: middleware, error envelope and routers."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.deps import ACCESS_COOKIE, CSRF_COOKIE, CSRF_HEADER
from app.api.routers import (
    auth,
    chat,
    jobs,
    meta,
    profile,
    resumes,
    saved,
    sources,
    tailoring,
)
from app.core.config import settings
from app.core.db import engine, init_db
from app.core.errors import ApiError, api_error_handler, error_payload
from app.core.http import close_client

logging.basicConfig(
    level=logging.INFO if not settings.is_production else logging.WARNING,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("autoapply")

CSRF_EXEMPT = {
    f"{settings.api_prefix}/auth/login",
    f"{settings.api_prefix}/auth/register",
    f"{settings.api_prefix}/auth/refresh",
}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    if settings.auto_init_db:
        try:
            await init_db()
            log.info("database schema ready")
        except Exception:  # noqa: BLE001 - /health explains the real state
            log.exception("database initialisation failed; the API will report degraded health")
    yield
    await close_client()
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Phase 1 job discovery. Real listings only, verification states are explicit, and "
        "nothing is ever submitted on the candidate's behalf."
    ),
    default_response_class=ORJSONResponse,
    docs_url=f"{settings.api_prefix}/docs",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    lifespan=lifespan,
)


async def csrf_guard(request: Request, call_next):  # noqa: ANN001, ANN201
    """Double-submit CSRF for cookie-authenticated state changes."""
    if (
        request.method not in SAFE_METHODS
        and request.url.path not in CSRF_EXEMPT
        and ACCESS_COOKIE in request.cookies
        and not request.headers.get("authorization")
    ):
        cookie = request.cookies.get(CSRF_COOKIE)
        header = request.headers.get(CSRF_HEADER)
        if not cookie or not header or cookie != header:
            return ORJSONResponse(
                status_code=403,
                content=error_payload(
                    "csrf_failed",
                    "Your session security token is missing or expired. Refresh the page.",
                    getattr(request.state, "request_id", "-"),
                ),
            )
    return await call_next(request)


async def request_context(request: Request, call_next):  # noqa: ANN001, ANN201
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["X-Process-Time-Ms"] = str(int((time.perf_counter() - started) * 1000))
    return response


app.middleware("http")(csrf_guard)
app.middleware("http")(request_context)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
    max_age=600,
)

app.add_exception_handler(ApiError, api_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError) -> ORJSONResponse:
    fields = [
        {"field": ".".join(str(part) for part in error.get("loc", [])[1:]) or "body",
         "message": error.get("msg", "Invalid value")}
        for error in exc.errors()[:10]
    ]
    return ORJSONResponse(
        status_code=422,
        content=error_payload(
            "validation_failed", "Some fields need attention.",
            getattr(request.state, "request_id", "-"), {"fields": fields},
        ),
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> ORJSONResponse:
    code = {404: "not_found", 405: "method_not_allowed", 401: "unauthorized",
            403: "forbidden"}.get(exc.status_code, "http_error")
    return ORJSONResponse(
        status_code=exc.status_code,
        content=error_payload(code, str(exc.detail), getattr(request.state, "request_id", "-")),
    )


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception) -> ORJSONResponse:
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return ORJSONResponse(
        status_code=500,
        content=error_payload(
            "internal_error",
            "Something went wrong on our side. The failed operation did not change your data.",
            getattr(request.state, "request_id", "-"),
            {"type": type(exc).__name__} if not settings.is_production else {},
        ),
    )


for router in (
    auth.router, profile.router, resumes.router, tailoring.router, chat.router,
    jobs.router, saved.router, sources.router, meta.router,
):
    app.include_router(router, prefix=settings.api_prefix)


@app.get("/", include_in_schema=False)
async def root() -> dict:
    return {
        "name": settings.app_name,
        "api": settings.api_prefix,
        "docs": f"{settings.api_prefix}/docs",
        "health": f"{settings.api_prefix}/health",
    }
