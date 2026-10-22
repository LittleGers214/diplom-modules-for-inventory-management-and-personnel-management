from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.base import utcnow
from app.db.models.identity import Session
from tests.conftest import ORIGIN, login


async def test_temporary_password_logout_and_revocation(client):
    assert (await client.get("/api/v1/me")).status_code == 401
    assert (await login(client, "admin", client.admin_password)).status_code == 200
    assert (await client.get("/api/v1/me")).json()["must_change_password"]
    refreshed = await client.get("/api/v1/auth/session-csrf")
    assert refreshed.status_code == 200
    client.headers["X-CSRF-Token"] = refreshed.json()["csrf_token"]
    assert (await client.get("/api/v1/departments")).status_code == 403
    token = client.cookies.get("session")
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    client.cookies.set("session", token)
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_account_rate_limit_and_unknown_login(client):
    for _ in range(5):
        response = await login(client, "missing", "wrong")
        assert response.status_code == 401
    response = await login(client, "missing", "wrong")
    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= 900
    assert (await login(client, "admin", "wrong")).json()[
        "message"
    ] == "Неверный логин или пароль"


async def test_ip_rate_limit(client):
    for index in range(30):
        assert (await login(client, f"missing{index}", "wrong")).status_code == 401
    assert (await login(client, "admin", client.admin_password)).status_code == 429


@pytest.mark.parametrize(
    "field,age",
    [("last_seen_at", timedelta(minutes=30)), ("created_at", timedelta(hours=12))],
)
async def test_session_expiry(admin, field, age):
    async with admin.test_app.state.sessions() as session, session.begin():
        rows = list(await session.scalars(select(Session)))
        for row in rows:
            setattr(row, field, utcnow() - age)
    assert (await admin.get("/api/v1/me")).status_code == 401


async def test_csrf_origin_validation_and_secret_redaction(admin):
    body = {"code": "A", "name": "First"}
    assert (
        await admin.post(
            "/api/v1/departments", json=body, headers={"X-CSRF-Token": "wrong"}
        )
    ).status_code == 403
    assert (
        await admin.post(
            "/api/v1/departments", json=body, headers={"Origin": "http://evil"}
        )
    ).status_code == 403
    response = await admin.post(
        "/api/v1/users",
        json={"login": "new", "password": "secret", "roles": ["employee"]},
    )
    assert response.status_code == 422
    assert "secret" not in response.text
    assert set(response.json()) == {"code", "message", "field_errors", "trace_id"}


async def test_block_reset_and_immediate_roles(admin):
    from httpx import ASGITransport, AsyncClient

    password = "Temporary-" + str(uuid4())
    response = await admin.post(
        "/api/v1/users",
        json={"login": "worker", "password": password, "roles": ["employee"]},
    )
    assert response.status_code == 201, response.text
    user = response.json()
    async with AsyncClient(
        transport=ASGITransport(app=admin.test_app), base_url=ORIGIN
    ) as other:
        await login(other, "worker", password)
        new_password = "Permanent-" + str(uuid4())
        assert (
            await other.post(
                "/api/v1/auth/password",
                json={"current_password": password, "password": new_password},
            )
        ).status_code == 204
        await login(other, "worker", new_password)
        assert (await other.get("/api/v1/users")).status_code == 403
        response = await admin.patch(
            f"/api/v1/users/{user['id']}",
            json={"version": 2, "roles": ["employee", "auditor"]},
        )
        assert response.status_code == 200, response.text
        assert "auditor" in (await other.get("/api/v1/me")).json()["roles"]
        response = await admin.post(
            f"/api/v1/users/{user['id']}/password-reset", json={"password": password}
        )
        assert response.status_code == 204
        assert (await other.get("/api/v1/me")).status_code == 401
        await login(other, "worker", password)
        assert (await other.get("/api/v1/me")).json()["must_change_password"]
        assert (
            await admin.patch(
                f"/api/v1/users/{user['id']}", json={"version": 4, "is_active": False}
            )
        ).status_code == 200
        assert (await other.get("/api/v1/me")).status_code == 401
        assert (await login(other, "worker", password)).status_code == 401


async def test_admin_not_approver_and_duplicate_login(admin):
    assert (
        "workflow.decide" not in (await admin.get("/api/v1/me")).json()["permissions"]
    )
    result = await admin.post(
        "/api/v1/users",
        json={
            "login": "ADMIN",
            "password": "Temporary-" + str(uuid4()),
            "roles": ["employee"],
        },
    )
    assert result.status_code == 409
    assert "password_hash" not in result.text
