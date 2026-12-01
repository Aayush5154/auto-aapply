"""Auth: cookies, CSRF, rotation, reuse detection and cross-user isolation."""

from __future__ import annotations

from tests.conftest import register


async def test_register_sets_cookies_and_returns_csrf(client, register_user):
    payload = await register_user("alice@example.com")
    assert payload["user"]["email"] == "alice@example.com"
    assert payload["csrf_token"]
    assert client.cookies.get("aa_access")
    assert client.cookies.get("aa_refresh")

    session = await client.get("/api/v1/auth/session")
    assert session.status_code == 200
    assert session.json()["user"]["email"] == "alice@example.com"


async def test_duplicate_email_is_rejected(client, register_user):
    await register_user("dup@example.com")
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.com", "password": "another password"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


async def test_login_rejects_wrong_password(client, register_user):
    await register_user("bob@example.com")
    other = client
    response = await other.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "definitely wrong"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_csrf_is_required_for_cookie_writes(client, register_user):
    await register_user("csrf@example.com")
    client.headers.pop("x-csrf-token", None)

    blocked = await client.post("/api/v1/conversations", json={})
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "csrf_failed"

    client.headers["x-csrf-token"] = client.cookies.get("aa_csrf")
    allowed = await client.post("/api/v1/conversations", json={"title": "Backend"})
    assert allowed.status_code == 201


async def test_cross_user_resources_are_404(client, register_user):
    import httpx

    from app.main import app

    await register_user("owner@example.com")
    created = await client.post("/api/v1/conversations", json={"title": "Private"})
    conversation_id = created.json()["id"]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as other:
        await register(other, "intruder@example.com")
        response = await other.get(f"/api/v1/conversations/{conversation_id}")
        assert response.status_code == 404

        messages = await other.get(f"/api/v1/conversations/{conversation_id}/messages")
        assert messages.status_code == 404


async def test_refresh_rotates_and_detects_reuse(client, register_user):
    await register_user("rotate@example.com")
    original = client.cookies.get("aa_refresh")

    first = await client.post("/api/v1/auth/refresh")
    assert first.status_code == 200
    rotated = client.cookies.get("aa_refresh")
    assert rotated and rotated != original

    # Replaying the old token must revoke the whole family.
    client.cookies.set("aa_refresh", original, path="/api/v1/auth")
    replay = await client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "refresh_reuse_detected"

    client.cookies.set("aa_refresh", rotated, path="/api/v1/auth")
    after = await client.post("/api/v1/auth/refresh")
    assert after.status_code == 401


async def test_logout_revokes_session(client, register_user):
    await register_user("logout@example.com")
    assert (await client.post("/api/v1/auth/logout")).status_code == 204

    client.cookies.clear()
    assert (await client.get("/api/v1/auth/session")).status_code == 401
