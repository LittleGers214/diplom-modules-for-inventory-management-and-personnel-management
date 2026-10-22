import asyncio
import os
import sys
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.permissions import RoleName
from app.db.session import create_database
from app.main import create_app
from app.schemas.identity import UserCreate
from app.services.identity import IdentityService

ORIGIN = "http://test"


@pytest.fixture(scope="session")
def event_loop_policy():
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL required: isolated PostgreSQL only")
    parsed = make_url(url)
    if parsed.drivername != "postgresql+psycopg" or not (
        parsed.database or ""
    ).endswith("_test"):
        pytest.fail("Test database must be PostgreSQL with a name ending in _test")
    app = create_app(
        Settings(
            database_url=os.environ.get("TEST_RUNTIME_DATABASE_URL", url),
            local_test_mode=True,
            allowed_origins=[ORIGIN],
        )
    )
    async with app.router.lifespan_context(app):
        owner_engine, owner_sessions = create_database(url)
        async with owner_sessions() as session, session.begin():
            await session.execute(
                text(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                    "IN SCHEMA public TO app_runtime"
                )
            )
            await session.execute(
                text(
                    "GRANT USAGE, SELECT ON ALL SEQUENCES "
                    "IN SCHEMA public TO app_runtime"
                )
            )
            await session.execute(text("REVOKE ALL ON audit_events FROM app_runtime"))
            await session.execute(
                text("GRANT SELECT, INSERT ON audit_events TO app_runtime")
            )
            await session.execute(
                text(
                    "TRUNCATE inventory_observation_photos, "
                    "inventory_discrepancies, inventory_observations, "
                    "inventory_snapshots, inventory_reports, inventory_participants, "
                    "inventory_locations, inventory_departments, inventories, "
                    "asset_transfers, asset_label_prints, assets, admissions, "
                    "event_results, event_enrollments, "
                    "event_departments, events, event_types, audit_events, "
                    "sessions, login_attempts, user_roles, "
                    "user_scopes, employees, locations, category_admission_rules, "
                    "users, departments, asset_categories, admission_types CASCADE"
                )
            )
            await session.execute(
                text(
                    "INSERT INTO event_types "
                    "(id, name, description, is_active, version, "
                    "created_at, updated_at) "
                    "VALUES ('00000000-0000-4000-8000-000000000101', "
                    "'Экзамен', '', true, 1, now(), now())"
                )
            )
            password = "Temporary-" + str(uuid4())
            user = await IdentityService(session, str(uuid4())).create(
                UserCreate(
                    login="admin",
                    password=password,
                    roles=[RoleName.ADMIN],
                    scope="organization",
                ),
                None,
            )
        await owner_engine.dispose()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url=ORIGIN
        ) as http:
            http.test_app = app
            http.admin_password = password
            http.admin_id = str(user.id)
            yield http


async def login(client: AsyncClient, name: str, password: str):
    response = await client.get("/api/v1/auth/csrf")
    csrf = response.json()["csrf_token"]
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": name, "password": password},
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    if response.status_code == 200:
        client.headers.update(
            {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}
        )
    return response


@pytest.fixture
async def admin(client: AsyncClient) -> AsyncClient:
    assert (await login(client, "admin", client.admin_password)).status_code == 200
    password = "Permanent-" + str(uuid4())
    response = await client.post(
        "/api/v1/auth/password",
        json={"current_password": client.admin_password, "password": password},
    )
    assert response.status_code == 204, response.text
    client.admin_password = password
    assert (await login(client, "admin", password)).status_code == 200
    return client
