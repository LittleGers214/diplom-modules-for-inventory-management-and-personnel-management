import asyncio
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db.models.audit import AuditEvent
from app.db.models.directory import Department
from tests.conftest import ORIGIN, login


async def department(client, code, parent_id=None):
    response = await client.post(
        "/api/v1/departments",
        json={"code": code, "name": "Отдел " + code, "parent_id": parent_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_uniqueness_cycles_archive_and_references(admin):
    first = await department(admin, "A")
    child = await department(admin, "B", first["id"])
    assert (
        await admin.post("/api/v1/departments", json={"code": "A", "name": "duplicate"})
    ).status_code == 409
    response = await admin.patch(
        f"/api/v1/departments/{first['id']}",
        json={"version": 1, "parent_id": child["id"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "department_cycle"
    assert (
        await admin.patch(
            f"/api/v1/departments/{first['id']}",
            json={"version": 1, "is_active": False},
        )
    ).status_code == 409
    assert (
        await admin.patch(
            f"/api/v1/departments/{child['id']}",
            json={"version": 1, "is_active": False},
        )
    ).status_code == 200
    assert (
        await admin.post(
            "/api/v1/locations",
            json={"code": "L", "name": "Склад", "department_id": child["id"]},
        )
    ).status_code == 409
    assert (await admin.get(f"/api/v1/departments/{child['id']}")).json()[
        "is_active"
    ] is False
    assert (
        await admin.get("/api/v1/departments", params={"is_active": "true"})
    ).json()["total"] == 1
    assert (await admin.delete(f"/api/v1/departments/{child['id']}")).status_code == 405


async def test_version_concurrent_updates_and_safe_audit(admin):
    entity = await department(admin, "A")
    results = await asyncio.gather(
        *(
            admin.patch(
                f"/api/v1/departments/{entity['id']}", json={"version": 1, "name": name}
            )
            for name in ("Изменение 1", "Изменение 2")
        )
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert (await admin.get(f"/api/v1/departments/{entity['id']}")).json()[
        "version"
    ] == 2
    audit = (await admin.get("/api/v1/audit-events")).json()
    assert any(e["action"] == "departments.updated" for e in audit["items"])
    assert any(e["result"] == "version_conflict" for e in audit["items"])
    serialized = str(audit)
    assert admin.admin_password not in serialized
    assert admin.cookies.get("session") not in serialized
    assert "password_hash" not in serialized


async def test_scopes_filter_total_and_direct_id(admin):
    first = await department(admin, "A")
    second = await department(admin, "B")
    password = "Temporary-" + str(uuid4())
    response = await admin.post(
        "/api/v1/users",
        json={
            "login": "limited",
            "password": password,
            "roles": ["manager"],
            "scope": "departments",
            "department_ids": [first["id"]],
        },
    )
    assert response.status_code == 201, response.text
    user_id = response.json()["id"]
    employees = []
    for index, dep in enumerate((first, second)):
        result = await admin.post(
            "/api/v1/employees",
            json={
                "personnel_number": str(index),
                "full_name": f"Учебный Сотрудник {index}",
                "position": "Тест",
                "department_id": dep["id"],
                "user_id": user_id if index == 0 else None,
            },
        )
        assert result.status_code == 201, result.text
        employees.append(result.json())
    async with AsyncClient(
        transport=ASGITransport(app=admin.test_app), base_url=ORIGIN
    ) as other:
        await login(other, "limited", password)
        permanent = "Permanent-" + str(uuid4())
        await other.post(
            "/api/v1/auth/password",
            json={"current_password": password, "password": permanent},
        )
        await login(other, "limited", permanent)
        result = (await other.get("/api/v1/employees")).json()
        assert result["total"] == 1
        assert result["items"][0]["id"] == employees[0]["id"]
        assert (
            await other.get(f"/api/v1/employees/{employees[1]['id']}")
        ).status_code == 404
        assert (
            await other.get("/api/v1/employees", params={"department_id": second["id"]})
        ).json()["total"] == 0
        assert (
            await other.post("/api/v1/departments", json={"code": "X", "name": "X"})
        ).status_code == 403
        assert (
            await admin.patch(
                f"/api/v1/users/{user_id}",
                json={"version": 2, "scope": "own", "department_ids": []},
            )
        ).status_code == 200
        assert (await other.get("/api/v1/employees")).json()["total"] == 1


async def test_category_rules_and_archived_reference(admin):
    category = (
        await admin.post("/api/v1/asset-categories", json={"name": "Техника"})
    ).json()
    admission = (
        await admin.post("/api/v1/admission-types", json={"name": "Обучение"})
    ).json()
    body = {"category_id": category["id"], "admission_type_id": admission["id"]}
    rule = await admin.post("/api/v1/category-admission-rules", json=body)
    assert rule.status_code == 201, rule.text
    assert (
        await admin.post("/api/v1/category-admission-rules", json=body)
    ).status_code == 409
    assert (
        await admin.patch(
            f"/api/v1/admission-types/{admission['id']}",
            json={"version": 1, "is_active": False},
        )
    ).status_code == 409
    assert (
        await admin.patch(
            f"/api/v1/category-admission-rules/{rule.json()['id']}",
            json={"version": 1, "is_active": False},
        )
    ).status_code == 200
    assert (
        await admin.patch(
            f"/api/v1/admission-types/{admission['id']}",
            json={"version": 1, "is_active": False},
        )
    ).status_code == 200
    assert (
        await admin.patch(
            f"/api/v1/category-admission-rules/{rule.json()['id']}",
            json={"version": 2, "is_active": True},
        )
    ).status_code == 409


async def test_pagination_sort_validation_and_openapi(admin):
    await department(admin, "B")
    await department(admin, "A")
    result = (
        await admin.get("/api/v1/departments", params={"page_size": 1, "sort": "name"})
    ).json()
    assert result["total"] == 2 and len(result["items"]) == 1
    assert result["items"][0]["code"] == "A"
    for params in (
        {"page_size": 101},
        {"sort": "password_hash"},
        {"department_id": "bad"},
    ):
        assert (
            await admin.get("/api/v1/departments", params=params)
        ).status_code == 422
    schema = await admin.get("/api/v1/openapi.json")
    assert schema.status_code == 200
    assert "ErrorResponse" in schema.json()["components"]["schemas"]
    assert "SessionCookie" in schema.json()["components"]["securitySchemes"]


async def test_business_and_audit_rollback_together(admin):
    async with admin.test_app.state.sessions() as session:
        try:
            async with session.begin():
                entity = Department(code="rollback", name="Rollback")
                session.add(entity)
                await session.flush()
                session.add(
                    AuditEvent(
                        action="rollback",
                        object_type="departments",
                        object_id=entity.id,
                        result="success",
                        trace_id=str(uuid4()),
                    )
                )
                await session.flush()
                raise RuntimeError("simulated failure")
        except RuntimeError:
            pass
    async with admin.test_app.state.sessions() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(Department)
                .where(Department.code == "rollback")
            )
            == 0
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.action == "rollback")
            )
            == 0
        )
