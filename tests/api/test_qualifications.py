import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.core.permissions import Principal, RoleName
from app.db.models.events import Enrollment, Event, EventResult
from app.db.models.identity import User, UserRole
from app.schemas.events import ResultCreate
from app.services.events import EventService
from app.services.profile_examples import create_profile_examples
from app.services.qualification_examples import create_qualification_examples
from app.services.qualifications import qualification_status


def test_qualification_boundaries():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    assert qualification_status(None, 365, 30, start) == ("missing", None)
    assert qualification_status(start, 365, 30, start)[0] == "confirmed"
    assert (
        qualification_status(start, 365, 30, start + timedelta(days=335))[0]
        == "renewal_due"
    )
    assert (
        qualification_status(start, 365, 30, start + timedelta(days=365))[0]
        == "expired"
    )
    assert (
        qualification_status(start + timedelta(days=1), 365, 30, start)[0] == "missing"
    )


async def setup(admin):
    principal = Principal(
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
    async with admin.test_app.state.sessions() as session, session.begin():
        employees = await create_profile_examples(session, principal, str(uuid4()))
        rules = await create_qualification_examples(session, principal, str(uuid4()))
        assert rules == await create_qualification_examples(
            session, principal, str(uuid4())
        )
    return employees, rules


async def test_passport_evidence_prerequisites_and_retraining(admin, monkeypatch):
    employees, rules = await setup(admin)
    url = f"/api/v1/employees/{employees['maria']}/profile"
    response = await admin.get(url)
    assert response.status_code == 200, response.text
    states = {item["id"]: item for item in response.json()["qualifications"]}
    base = states[str(rules["base"])]
    advanced = states[str(rules["advanced"])]
    assert base["status"] == "renewal_due"
    assert base["source_result_id"] and base["renew_by"]
    assert base["recommended_event_id"]
    assert advanced["recommended_event_id"] == str(rules["course"])
    assert advanced["missing_prerequisites"] == []
    anton = (await admin.get(f"/api/v1/employees/{employees['anton']}/profile")).json()
    next_step = next(
        item for item in anton["qualifications"] if item["id"] == str(rules["advanced"])
    )
    assert next_step["missing_prerequisites"]
    assert next_step["recommended_event_id"] is None
    # Expired evidence stays visible but cannot satisfy a prerequisite.
    monkeypatch.setattr(
        "app.services.qualifications.utcnow",
        lambda: datetime.fromisoformat(base["renew_by"]),
    )
    expired = (await admin.get(url)).json()["qualifications"]
    assert (
        next(item for item in expired if item["id"] == str(rules["base"]))["status"]
        == "expired"
    )
    assert next(item for item in expired if item["id"] == str(rules["advanced"]))[
        "missing_prerequisites"
    ]


async def test_course_capacity_overlap_and_failed_evidence(admin):
    employees, rules = await setup(admin)
    url = f"/api/v1/employees/{employees['maria']}/profile"
    async with admin.test_app.state.sessions() as session, session.begin():
        course = await session.get(Event, rules["course"])
        assert course
        course.capacity = 1
        session.add(
            Enrollment(
                event_id=course.id,
                employee_id=employees["anton"],
                enrolled_by=UUID(admin.admin_id),
                status="enrolled",
            )
        )
    states = (await admin.get(url)).json()["qualifications"]
    assert (
        next(x for x in states if x["id"] == str(rules["advanced"]))[
            "recommended_event_id"
        ]
        is None
    )
    async with admin.test_app.state.sessions() as session, session.begin():
        from sqlalchemy import select

        course = await session.get(Event, rules["course"])
        assert course
        course.capacity = 2
        other = await session.scalar(
            select(Event).where(
                Event.title == "Обучение для получения допуска — пример анкет"
            )
        )
        assert other
        other.starts_at = course.starts_at
        other.ends_at = course.ends_at
        other.enrollment_closes_at = course.starts_at - timedelta(hours=1)
        session.add(
            Enrollment(
                event_id=other.id,
                employee_id=employees["maria"],
                enrolled_by=UUID(admin.admin_id),
                status="enrolled",
            )
        )
    states = (await admin.get(url)).json()["qualifications"]
    assert (
        next(x for x in states if x["id"] == str(rules["advanced"]))[
            "recommended_event_id"
        ]
        is None
    )
    async with admin.test_app.state.sessions() as session, session.begin():
        from sqlalchemy import select

        result = await session.scalar(select(EventResult))
        assert result
        result.outcome = "failed"
    states = (await admin.get(url)).json()["qualifications"]
    assert (
        next(x for x in states if x["id"] == str(rules["base"]))["status"] == "missing"
    )


async def test_qualification_api_validation_scope_and_archive(admin):
    employees, rules = await setup(admin)
    listed = await admin.get("/api/v1/qualifications")
    assert listed.status_code == 200
    base = next(
        row for row in listed.json()["items"] if row["id"] == str(rules["base"])
    )
    payload = {
        key: value
        for key, value in base.items()
        if key not in {"id", "version", "is_active"}
    }
    payload["name"] = "Новая квалификация"
    invalid = await admin.post(
        "/api/v1/qualifications", json=payload | {"warning_days": 999}
    )
    assert invalid.status_code == 422
    first, second = await asyncio.gather(
        admin.post("/api/v1/qualifications", json=payload),
        admin.post("/api/v1/qualifications", json=payload),
    )
    assert sorted([first.status_code, second.status_code]) == [201, 409]
    blocked = await admin.patch(
        f"/api/v1/qualifications/{base['id']}",
        json={"version": base["version"], "is_active": False},
    )
    assert blocked.status_code == 409
    advanced = next(
        row for row in listed.json()["items"] if row["id"] == str(rules["advanced"])
    )
    archived = await admin.patch(
        f"/api/v1/qualifications/{advanced['id']}",
        json={"version": advanced["version"], "is_active": False},
    )
    assert archived.status_code == 200
    async with admin.test_app.state.sessions() as session, session.begin():
        user = await session.get(User, UUID(admin.admin_id))
        assert user
        user.scope = "own"
    assert (await admin.post("/api/v1/qualifications", json=payload)).status_code == 403
    assert (
        await admin.get(f"/api/v1/employees/{employees['maria']}/profile")
    ).status_code == 404
    async with admin.test_app.state.sessions() as session, session.begin():
        from sqlalchemy import delete

        await session.execute(
            delete(UserRole).where(UserRole.user_id == UUID(admin.admin_id))
        )
        session.add(UserRole(user_id=UUID(admin.admin_id), role=RoleName.AUDITOR))
    assert (await admin.get("/api/v1/qualifications")).status_code == 403


async def test_successful_course_updates_qualification_without_manual_award(
    admin, monkeypatch
):
    employees, rules = await setup(admin)
    principal = Principal(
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
    async with admin.test_app.state.sessions() as session, session.begin():
        service = EventService(session, principal, str(uuid4()))
        await service.enroll(rules["course"], employees["maria"])
        event = await session.get(Event, rules["course"])
        assert event
        instant = event.ends_at + timedelta(minutes=1)
        future = EventService(session, principal, str(uuid4()), clock=lambda: instant)
        await future.record_result(
            event.id,
            ResultCreate(
                employee_id=employees["maria"],
                outcome="passed",
                result_date=event.starts_at.date(),
            ),
        )
        await future.transition(event.id, "complete")
    monkeypatch.setattr("app.services.qualifications.utcnow", lambda: instant)
    response = await admin.get(f"/api/v1/employees/{employees['maria']}/profile")
    states = response.json()["qualifications"]
    advanced = next(row for row in states if row["id"] == str(rules["advanced"]))
    assert advanced["status"] == "confirmed"
    assert advanced["source_result_id"]
    assert advanced["recommended_event_id"] is None
