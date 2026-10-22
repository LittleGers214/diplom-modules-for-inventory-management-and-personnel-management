from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.db.models.events import Admission, Event
from app.services.events import admission_status


def test_admission_expires_at_exact_boundary():
    instant = datetime.now(UTC)
    admission = Admission(
        valid_from=instant - timedelta(days=1),
        valid_until=instant,
        revoked_at=None,
    )
    assert admission_status(admission, instant) == "expired"


async def test_event_enrollment_result_and_admission(admin):
    users = (await admin.get("/api/v1/users", params={"q": "admin"})).json()
    user = users["items"][0]
    response = await admin.patch(
        f"/api/v1/users/{admin.admin_id}",
        json={
            "version": user["version"],
            "roles": ["administrator", "event_coordinator"],
            "scope": "organization",
            "department_ids": [],
        },
    )
    assert response.status_code == 200, response.text

    department = await admin.post(
        "/api/v1/departments", json={"code": "EVT", "name": "Учебный отдел"}
    )
    assert department.status_code == 201
    employee = await admin.post(
        "/api/v1/employees",
        json={
            "personnel_number": "E-1",
            "full_name": "Иванов Иван",
            "position": "Специалист",
            "department_id": department.json()["id"],
        },
    )
    assert employee.status_code == 201
    admission_type = await admin.post(
        "/api/v1/admission-types",
        json={"name": "Работа с оборудованием", "description": "Экзамен"},
    )
    assert admission_type.status_code == 201
    event_type = (await admin.get("/api/v1/event-types")).json()["items"][0]
    now = datetime.now(UTC)
    event = await admin.post(
        "/api/v1/events",
        json={
            "title": "Экзамен по оборудованию",
            "event_type_id": event_type["id"],
            "starts_at": (now + timedelta(days=2)).isoformat(),
            "ends_at": (now + timedelta(days=2, hours=1)).isoformat(),
            "venue": "Аудитория 201",
            "capacity": 1,
            "enrollment_opens_at": (now - timedelta(days=1)).isoformat(),
            "enrollment_closes_at": (now + timedelta(days=1)).isoformat(),
            "department_ids": [department.json()["id"]],
            "admission_type_id": admission_type.json()["id"],
            "admission_validity_days": 365,
        },
    )
    assert event.status_code == 201, event.text
    event_id = event.json()["id"]
    assert (await admin.post(f"/api/v1/events/{event_id}/publish")).status_code == 200

    enrollment = await admin.post(
        f"/api/v1/events/{event_id}/enrollments",
        json={"employee_id": employee.json()["id"]},
    )
    assert enrollment.status_code == 201, enrollment.text
    duplicate = await admin.post(
        f"/api/v1/events/{event_id}/enrollments",
        json={"employee_id": employee.json()["id"]},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "already_enrolled"

    async with admin.test_app.state.sessions() as session, session.begin():
        await session.execute(
            update(Event)
            .where(Event.id == event_id)
            .values(
                starts_at=now - timedelta(hours=2),
                ends_at=now - timedelta(hours=1),
                enrollment_opens_at=now - timedelta(days=2),
                enrollment_closes_at=now - timedelta(hours=3),
            )
        )
    result = await admin.post(
        f"/api/v1/events/{event_id}/results",
        json={
            "employee_id": employee.json()["id"],
            "outcome": "passed",
            "result_date": now.date().isoformat(),
            "score": 95,
        },
    )
    assert result.status_code == 201, result.text
    assert (await admin.post(f"/api/v1/events/{event_id}/complete")).status_code == 200

    admissions = (await admin.get("/api/v1/admissions")).json()["items"]
    assert len(admissions) == 1
    assert admissions[0]["status"] == "active"
    revoked = await admin.post(
        f"/api/v1/admissions/{admissions[0]['id']}/revoke",
        json={"reason": "Результат пересмотрен"},
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"


async def test_event_management_requires_coordinator(admin):
    response = await admin.post(
        "/api/v1/event-types", json={"name": "Недоступный тип", "description": ""}
    )
    assert response.status_code == 403
