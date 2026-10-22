from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4

from PIL import Image

from tests.conftest import login


async def create_user(admin, login_name: str, role: str) -> tuple[str, str]:
    password = "Temporary-" + str(uuid4())
    response = await admin.post(
        "/api/v1/users",
        json={
            "login": login_name,
            "password": password,
            "roles": [role],
            "scope": "organization",
            "department_ids": [],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"], password


async def set_admin_roles(admin, roles: list[str]) -> None:
    users = (await admin.get("/api/v1/users", params={"q": "admin"})).json()
    user = users["items"][0]
    response = await admin.patch(
        f"/api/v1/users/{admin.admin_id}",
        json={
            "version": user["version"],
            "roles": roles,
            "scope": "organization",
            "department_ids": [],
        },
    )
    assert response.status_code == 200, response.text


async def activate_user(admin, login_name: str, temporary_password: str) -> str:
    assert (await login(admin, login_name, temporary_password)).status_code == 200
    permanent = "Permanent-" + str(uuid4())
    response = await admin.post(
        "/api/v1/auth/password",
        json={"current_password": temporary_password, "password": permanent},
    )
    assert response.status_code == 204, response.text
    assert (await login(admin, login_name, permanent)).status_code == 200
    return permanent


async def test_inventory_scan_review_approval_and_reports(admin):
    await set_admin_roles(
        admin,
        ["administrator", "asset_manager", "commission_chair", "approver"],
    )
    auditor_id, auditor_password = await create_user(
        admin, "inventory-auditor", "inventory_auditor"
    )
    _, approver_password = await create_user(admin, "inventory-approver", "approver")
    department = (
        await admin.post(
            "/api/v1/departments", json={"code": "INV", "name": "Проверяемый отдел"}
        )
    ).json()
    location = (
        await admin.post(
            "/api/v1/locations",
            json={
                "code": "INV-ROOM",
                "name": "Кабинет 1",
                "department_id": department["id"],
            },
        )
    ).json()
    category = (
        await admin.post(
            "/api/v1/asset-categories",
            json={"name": "Техника", "description": ""},
        )
    ).json()
    asset = (
        await admin.post(
            "/api/v1/assets",
            json={
                "name": "Ноутбук",
                "category_id": category["id"],
                "inventory_number": "INV-AUDIT-001",
                "registered_at": date.today().isoformat(),
                "department_id": department["id"],
                "location_id": location["id"],
            },
        )
    ).json()
    created = await admin.post(
        "/api/v1/inventories",
        json={
            "title": "Годовая проверка",
            "basis": "Приказ 1",
            "starts_on": date.today().isoformat(),
            "ends_on": (date.today() + timedelta(days=7)).isoformat(),
            "department_ids": [department["id"]],
            "location_ids": [location["id"]],
            "participant_user_ids": [auditor_id],
        },
    )
    assert created.status_code == 201, created.text
    inventory_id = created.json()["id"]
    assert (
        await admin.post(f"/api/v1/inventories/{inventory_id}/open")
    ).status_code == 200
    locked = await admin.post(
        "/api/v1/assets",
        json={
            "name": "Заблокированный объект",
            "category_id": category["id"],
            "inventory_number": "INV-AUDIT-LOCK",
            "registered_at": date.today().isoformat(),
            "department_id": department["id"],
            "location_id": location["id"],
        },
    )
    assert locked.status_code == 409

    await activate_user(admin, "inventory-auditor", auditor_password)
    offline = await admin.get(f"/api/v1/inventories/{inventory_id}/offline-package")
    assert offline.status_code == 200, offline.text
    assert offline.json()["snapshot"][0]["barcode"] == asset["barcode"]
    assert offline.json()["locations"][0]["id"] == location["id"]
    request_id = str(uuid4())
    payload = {
        "request_id": request_id,
        "barcode": asset["barcode"],
        "actual_location_id": location["id"],
        "actual_employee_id": None,
        "condition": None,
    }
    scan = await admin.post(
        f"/api/v1/inventories/{inventory_id}/observations", json=payload
    )
    assert scan.status_code == 201, scan.text
    assert scan.json()["result_kind"] == "found"
    assert scan.json()["photo_required"] is False
    image_stream = BytesIO()
    Image.new("RGB", (20, 10), "red").save(image_stream, format="JPEG")
    photo_id = str(uuid4())
    photo_url = f"/api/v1/observations/{scan.json()['id']}/photos?photo_id={photo_id}"
    uploaded = await admin.post(
        photo_url,
        content=image_stream.getvalue(),
        headers={"Content-Type": "image/jpeg"},
    )
    assert uploaded.status_code == 201, uploaded.text
    duplicate_photo = await admin.post(
        photo_url,
        content=image_stream.getvalue(),
        headers={"Content-Type": "image/jpeg"},
    )
    assert duplicate_photo.status_code == 201
    assert duplicate_photo.json()["id"] == uploaded.json()["id"]
    changed_photo = BytesIO()
    Image.new("RGB", (20, 10), "blue").save(changed_photo, format="JPEG")
    assert (
        await admin.post(
            photo_url,
            content=changed_photo.getvalue(),
            headers={"Content-Type": "image/jpeg"},
        )
    ).status_code == 409
    photo_content = await admin.get(
        f"/api/v1/observation-photos/{uploaded.json()['id']}/content"
    )
    assert photo_content.status_code == 200
    assert photo_content.headers["content-type"] == "image/jpeg"
    repeated = await admin.post(
        f"/api/v1/inventories/{inventory_id}/observations", json=payload
    )
    assert repeated.status_code == 201
    conflict = await admin.post(
        f"/api/v1/inventories/{inventory_id}/observations",
        json=payload | {"condition": "ok"},
    )
    assert conflict.status_code == 409

    assert (await login(admin, "admin", admin.admin_password)).status_code == 200
    assert (
        await admin.post(f"/api/v1/inventories/{inventory_id}/review")
    ).status_code == 200
    discrepancies = (
        await admin.get(f"/api/v1/inventories/{inventory_id}/discrepancies")
    ).json()
    assert {item["code"] for item in discrepancies["items"]} == {"D09"}
    decision = await admin.post(
        f"/api/v1/discrepancies/{discrepancies['items'][0]['id']}/decisions",
        json={"decision": "Повторно проверить ответственного", "comment": "Принято"},
    )
    assert decision.status_code == 200
    assert (
        await admin.post(f"/api/v1/inventories/{inventory_id}/submit")
    ).status_code == 200
    self_approval = await admin.post(f"/api/v1/inventories/{inventory_id}/approve")
    assert self_approval.status_code == 409

    await activate_user(admin, "inventory-approver", approver_password)
    approved = await admin.post(f"/api/v1/inventories/{inventory_id}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "closed"
    for format_name, signature in (("pdf", b"%PDF"), ("docx", b"PK")):
        report = await admin.get(
            f"/api/v1/inventories/{inventory_id}/reports/{format_name}"
        )
        assert report.status_code == 200, report.text
        assert report.content.startswith(signature)

    assert (await login(admin, "admin", admin.admin_password)).status_code == 200
    dashboard = await admin.get(
        "/api/v1/dashboards/inventory",
        params={"department_id": department["id"], "inventory_id": inventory_id},
    )
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["totals"]["inventories"] == 1
    assert dashboard.json()["totals"]["coverage_percent"] == 100


async def test_read_only_auditor_cannot_scan(admin):
    _, password = await create_user(admin, "read-only-auditor", "auditor")
    await activate_user(admin, "read-only-auditor", password)
    response = await admin.post(
        f"/api/v1/inventories/{uuid4()}/observations",
        json={
            "request_id": str(uuid4()),
            "barcode": "AST-0000000001",
            "actual_location_id": str(uuid4()),
        },
    )
    assert response.status_code == 403
