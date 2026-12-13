import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.db.session import create_database
from app.main import create_app
from app.repositories.health import check_runtime_permissions
from tests.conftest import login


async def test_runtime_cannot_modify_audit(admin):
    url = os.environ.get("TEST_RUNTIME_DATABASE_URL")
    if not url:
        pytest.skip("TEST_RUNTIME_DATABASE_URL required to verify runtime grants")
    engine, sessions = create_database(url)
    try:
        await check_runtime_permissions(engine)
        for command in (
            "UPDATE audit_events SET result='tampered'",
            "DELETE FROM audit_events",
            "TRUNCATE audit_events",
        ):
            with pytest.raises(DBAPIError):
                async with sessions() as session, session.begin():
                    await session.execute(text(command))
    finally:
        await engine.dispose()
    assert (await admin.get("/api/v1/audit-events")).json()["total"] > 0


async def test_health_failure_and_error_contract():
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://unused@127.0.0.1:1/unavailable_test",
            local_test_mode=True,
        )
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/api/v1/health/live")).status_code == 200
        result = await client.get("/api/v1/health/ready")
        assert result.status_code == 503
        assert result.json()["code"] == "not_ready"
        assert "127.0.0.1" not in result.text
        assert result.headers["X-Trace-ID"] == result.json()["trace_id"]


async def test_production_cookie_and_https(admin):
    url = os.environ.get("TEST_RUNTIME_DATABASE_URL")
    if not url:
        pytest.skip("Runtime URL needed for production startup")
    app = create_app(
        Settings(
            database_url=url,
            allowed_origins=["https://test"],
            local_test_mode=False,
            _env_file=None,
        )
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app), base_url="https://test"
        ) as client,
    ):
        csrf = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
        response = await client.post(
            "/api/v1/auth/login",
            json={"login": "admin", "password": admin.admin_password},
            headers={"Origin": "https://test", "X-CSRF-Token": csrf},
        )
        assert response.status_code == 200
        cookie = response.headers.get_list("set-cookie")[0]
        assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
        assert (await client.get("http://test/api/v1/me")).status_code == 400


async def test_login_csrf_denial_is_audited(admin):
    result = await admin.post(
        "/api/v1/auth/login",
        json={"login": "admin", "password": "wrong"},
        headers={"Origin": "http://evil"},
    )
    assert result.status_code == 403
    audit = (await admin.get("/api/v1/audit-events")).json()["items"]
    assert any(row["trace_id"] == result.json()["trace_id"] for row in audit)


async def test_rate_limit_expires(client):
    from datetime import timedelta

    from sqlalchemy import select

    from app.db.base import utcnow
    from app.db.models.identity import LoginAttempt

    for _ in range(5):
        await login(client, "admin", "incorrect")
    assert (await login(client, "admin", client.admin_password)).status_code == 429
    async with client.test_app.state.sessions() as session, session.begin():
        for attempt in await session.scalars(select(LoginAttempt)):
            attempt.created_at = utcnow() - timedelta(minutes=16)
    assert (await login(client, "admin", client.admin_password)).status_code == 200
