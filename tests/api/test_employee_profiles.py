import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.permissions import Principal, RoleName
from app.db.models.directory import Employee
from app.db.models.events import Admission
from app.db.models.identity import User, UserRole
from app.schemas.events import ResultCreate
from app.services.events import EventService
from app.services.profile_examples import create_profile_examples


def principal(admin) -> Principal:
    return Principal(
        UUID(admin.admin_id),
        "admin",
        frozenset({RoleName.ADMIN, RoleName.EVENT_COORDINATOR}),
        "organization",
        frozenset(),
        None,
        None,
        False,
        "",
        "",
    )


async def seed(admin):
    async with admin.test_app.state.sessions() as session, session.begin():
        return await create_profile_examples(session, principal(admin), str(uuid4()))


async def test_examples_concurrent_idempotent_and_normal_progression(
    admin, monkeypatch
):
    async with admin.test_app.state.sessions() as session, session.begin():
        session.add(
            UserRole(user_id=UUID(admin.admin_id), role=RoleName.EVENT_COORDINATOR)
        )
    first, second = await asyncio.gather(seed(admin), seed(admin))
    assert first == second
    anton_url = f"/api/v1/employees/{first['anton']}/profile"
    maria_url = f"/api/v1/employees/{first['maria']}/profile"
    anton = (await admin.get(anton_url)).json()
    maria = (await admin.get(maria_url)).json()
    assert anton["employee"]["portrait_key"] == "portrait_01"
    assert maria["employee"]["portrait_key"] == "portrait_02"
    assert anton["readiness"][0]["status"] == "blocked"
    assert anton["training"] == [] and anton["admissions"] == []
    assert maria["readiness"][0]["status"] == "ready"
    assert (
        maria["admissions"][0]["source_result_id"] == maria["training"][0]["result_id"]
    )
    assert maria["training"][0]["outcome"] == "passed"
    event_id = anton["recommendations"][0]["event_id"]
    response = await admin.post(
        f"/api/v1/events/{event_id}/enrollments",
        json={"employee_id": str(first["anton"])},
    )
    assert response.status_code == 201, response.text
    assert (await admin.get(anton_url)).json()["readiness"][0]["status"] == "planned"
    assert await seed(admin) == first
    async with admin.test_app.state.sessions() as session, session.begin():
        service = EventService(session, principal(admin), str(uuid4()))
        event = await service.repo.event(UUID(event_id))
        assert event is not None
        # Simulate the end of the class; no production scheduling rule is bypassed.
        after = EventService(
            session,
            principal(admin),
            str(uuid4()),
            clock=lambda: event.ends_at + timedelta(minutes=1),
        )
        await after.record_result(
            event.id,
            ResultCreate(
                employee_id=first["anton"],
                outcome="passed",
                result_date=event.starts_at.date(),
            ),
        )
        await after.transition(event.id, "complete")
    # A future-dated admission must not make an employee ready prematurely.
    assert (await admin.get(anton_url)).json()["admissions"][0]["status"] == "scheduled"
    async with admin.test_app.state.sessions() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(Admission)
            .where(Admission.employee_id == first["maria"])
        )
        assert count == 1
    monkeypatch.setattr(
        "app.services.readiness.utcnow", lambda: event.ends_at + timedelta(minutes=1)
    )
    monkeypatch.setattr(
        "app.services.employee_profile.utcnow",
        lambda: event.ends_at + timedelta(minutes=1),
    )
    assert (await admin.get(anton_url)).json()["readiness"][0]["status"] == "ready"
    assert await seed(admin) == first


async def test_portraits_validation_me_and_profile_scope(admin):
    ids = await seed(admin)
    employee = (await admin.get(f"/api/v1/employees/{ids['anton']}")).json()
    url = f"/api/v1/employees/{ids['anton']}"
    invalid = await admin.patch(
        url,
        json={
            "version": employee["version"],
            "portrait_key": "https://external/image.svg",
        },
    )
    assert invalid.status_code == 422
    linked = await admin.patch(
        url, json={"version": employee["version"], "user_id": admin.admin_id}
    )
    assert linked.status_code == 200
    assert (await admin.get("/api/v1/me")).json()["portrait_key"] == "portrait_01"
    cleared = await admin.patch(
        url, json={"version": linked.json()["version"], "portrait_key": None}
    )
    assert cleared.status_code == 200
    assert (await admin.get("/api/v1/me")).json()["portrait_key"] is None
    async with admin.test_app.state.sessions() as session, session.begin():
        user = await session.get(User, UUID(admin.admin_id))
        assert user is not None
        user.scope = "own"
    assert (await admin.get(f"{url}/profile")).status_code == 200
    assert (
        await admin.get(f"/api/v1/employees/{ids['maria']}/profile")
    ).status_code == 404
    async with AsyncClient(
        transport=ASGITransport(app=admin.test_app), base_url="http://test"
    ) as anonymous:
        assert (await anonymous.get(f"{url}/profile")).status_code == 401
    async with admin.test_app.state.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Employee)) == 2
