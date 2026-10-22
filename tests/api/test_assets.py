from datetime import date
from uuid import uuid4

from tests.conftest import login


async def grant_asset_manager(admin):
    users = (await admin.get("/api/v1/users", params={"q": "admin"})).json()
    user = users["items"][0]
    response = await admin.patch(
        f"/api/v1/users/{admin.admin_id}",
        json={
            "version": user["version"],
            "roles": ["administrator", "asset_manager"],
            "scope": "organization",
            "department_ids": [],
        },
    )
    assert response.status_code == 200


async def references(admin):
    department = await admin.post(
        "/api/v1/departments", json={"code": "AST", "name": "Имущество"}
    )
    location = await admin.post(
        "/api/v1/locations",
        json={
            "code": "AST-1",
            "name": "Склад",
            "department_id": department.json()["id"],
        },
    )
    category = await admin.post(
        "/api/v1/asset-categories",
        json={"name": "Оборудование", "description": ""},
    )
    return department.json(), location.json(), category.json()


async def create_asset(admin, number, refs):
    department, location, category = refs
    return await admin.post(
        "/api/v1/assets",
        json={
            "name": f"Ноутбук {number}",
            "category_id": category["id"],
            "inventory_number": number,
            "registered_at": date.today().isoformat(),
            "department_id": department["id"],
            "location_id": location["id"],
            "serial_number": f"SN-{number}",
            "purchase_cost": "45000.00",
        },
    )


async def test_asset_barcode_scan_print_and_annul(admin):
    await grant_asset_manager(admin)
    refs = await references(admin)
    first = await create_asset(admin, "INV-001", refs)
    second = await create_asset(admin, "INV-002", refs)
    assert first.status_code == second.status_code == 201
    assert first.json()["barcode"].startswith("AST-")
    assert int(second.json()["barcode"][4:]) == int(first.json()["barcode"][4:]) + 1

    duplicate = await create_asset(admin, "INV-001", refs)
    assert duplicate.status_code == 409

    asset_id = first.json()["id"]
    svg = await admin.get(f"/api/v1/assets/{asset_id}/barcode.svg")
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert first.json()["barcode"] in svg.text

    pdf = await admin.post(
        "/api/v1/assets/labels.pdf",
        json={"asset_ids": [asset_id, second.json()["id"]], "format": "a4"},
    )
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    card = (await admin.get(f"/api/v1/assets/{asset_id}")).json()
    assert card["label_print_count"] == 1
    scanned = await admin.get(
        f"/api/v1/assets/by-barcode/%20{first.json()['barcode']}%20"
    )
    assert scanned.status_code == 200
    assert scanned.json()["id"] == asset_id
    invalid = await admin.get("/api/v1/assets/by-barcode/123")
    assert invalid.status_code == 422

    active = await admin.get("/api/v1/assets", params={"status": "active"})
    assert active.status_code == 200
    assert active.json()["total"] == 2

    annulled = await admin.post(
        f"/api/v1/assets/{asset_id}/annul",
        json={"reason": "Ошибочная регистрация"},
    )
    assert annulled.status_code == 200
    assert annulled.json()["status"] == "annulled"
    assert annulled.json()["barcode"] == first.json()["barcode"]
    active = await admin.get("/api/v1/assets", params={"status": "active"})
    assert active.json()["total"] == 1


async def test_asset_management_requires_role(admin):
    refs = await references(admin)
    response = await create_asset(admin, "INV-FORBIDDEN", refs)
    assert response.status_code == 403


async def test_confirmed_transfer_and_rejected_transfer(admin):
    await grant_asset_manager(admin)
    source, source_location, category = await references(admin)
    target = (
        await admin.post(
            "/api/v1/departments", json={"code": "DST", "name": "Электроцех"}
        )
    ).json()
    target_location = (
        await admin.post(
            "/api/v1/locations",
            json={
                "code": "DST-1",
                "name": "Участок электриков",
                "department_id": target["id"],
            },
        )
    ).json()
    temporary = "Temporary-" + str(uuid4())
    recipient_user = await admin.post(
        "/api/v1/users",
        json={
            "login": "mol-recipient",
            "password": temporary,
            "roles": ["employee"],
            "scope": "own",
            "department_ids": [],
        },
    )
    assert recipient_user.status_code == 201, recipient_user.text
    recipient = await admin.post(
        "/api/v1/employees",
        json={
            "personnel_number": "MOL-001",
            "full_name": "Петров Пётр Петрович",
            "position": "Электромонтёр",
            "department_id": target["id"],
            "user_id": recipient_user.json()["id"],
        },
    )
    assert recipient.status_code == 201, recipient.text
    worker_temporary = "Temporary-" + str(uuid4())
    worker_user = await admin.post(
        "/api/v1/users",
        json={
            "login": "equipment-user",
            "password": worker_temporary,
            "roles": ["employee"],
            "scope": "own",
            "department_ids": [],
        },
    )
    worker = await admin.post(
        "/api/v1/employees",
        json={
            "personnel_number": "WORKER-001",
            "full_name": "Сидоров Сергей Сергеевич",
            "position": "Электрик",
            "department_id": target["id"],
            "user_id": worker_user.json()["id"],
        },
    )
    assert worker.status_code == 201, worker.text
    first = await create_asset(
        admin, "TRANSFER-ACCEPTED", (source, source_location, category)
    )
    second = await create_asset(
        admin, "TRANSFER-REJECTED", (source, source_location, category)
    )
    transfer = await admin.post(
        f"/api/v1/assets/{first.json()['id']}/transfers",
        json={
            "to_department_id": target["id"],
            "to_location_id": target_location["id"],
            "to_employee_id": recipient.json()["id"],
            "basis": "Заявка ЭЦ-001",
            "comment": "Ноутбук для диагностики оборудования",
        },
    )
    assert transfer.status_code == 201, transfer.text
    assert transfer.json()["transfer_type"] == "responsibility"
    assert transfer.json()["request_number"].startswith("ЗЯ-")
    assert transfer.json()["waybill_number"] is None
    request_pdf = await admin.get(
        f"/api/v1/asset-transfers/{transfer.json()['id']}/documents/request.pdf"
    )
    assert request_pdf.status_code == 200
    assert request_pdf.content.startswith(b"%PDF")
    unavailable_waybill = await admin.get(
        f"/api/v1/asset-transfers/{transfer.json()['id']}/documents/waybill.pdf"
    )
    assert unavailable_waybill.status_code == 409
    duplicate = await admin.post(
        f"/api/v1/assets/{first.json()['id']}/transfers",
        json={
            "to_department_id": target["id"],
            "to_location_id": target_location["id"],
            "to_employee_id": recipient.json()["id"],
            "basis": "Повторная заявка",
        },
    )
    assert duplicate.status_code == 409

    assert (await login(admin, "mol-recipient", temporary)).status_code == 200
    permanent = "Permanent-" + str(uuid4())
    assert (
        await admin.post(
            "/api/v1/auth/password",
            json={"current_password": temporary, "password": permanent},
        )
    ).status_code == 204
    assert (await login(admin, "mol-recipient", permanent)).status_code == 200
    accepted = await admin.post(
        f"/api/v1/asset-transfers/{transfer.json()['id']}/accept",
        json={"comment": "Получено лично, комплектность проверена"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["waybill_number"].startswith("НК-")
    waybill_pdf = await admin.get(
        f"/api/v1/asset-transfers/{transfer.json()['id']}/documents/waybill.pdf"
    )
    assert waybill_pdf.status_code == 200
    assert waybill_pdf.content.startswith(b"%PDF")
    own_asset = await admin.get(f"/api/v1/assets/{first.json()['id']}")
    assert own_asset.status_code == 200
    assert own_asset.json()["responsible_employee_id"] == recipient.json()["id"]
    assert own_asset.json()["user_employee_id"] is None
    assert own_asset.json()["status"] == "in_use"

    assert (await login(admin, "admin", admin.admin_password)).status_code == 200
    usage = await admin.post(
        f"/api/v1/assets/{first.json()['id']}/transfers",
        json={
            "transfer_type": "usage",
            "to_department_id": target["id"],
            "to_location_id": target_location["id"],
            "to_employee_id": worker.json()["id"],
            "basis": "Заявка на выполнение работ",
        },
    )
    assert usage.status_code == 201, usage.text
    assert (await login(admin, "equipment-user", worker_temporary)).status_code == 200
    worker_permanent = "Permanent-" + str(uuid4())
    assert (
        await admin.post(
            "/api/v1/auth/password",
            json={"current_password": worker_temporary, "password": worker_permanent},
        )
    ).status_code == 204
    assert (await login(admin, "equipment-user", worker_permanent)).status_code == 200
    accepted_usage = await admin.post(
        f"/api/v1/asset-transfers/{usage.json()['id']}/accept",
        json={"comment": "Оборудование получил для выполнения работ"},
    )
    assert accepted_usage.status_code == 200, accepted_usage.text
    used_asset = await admin.get(f"/api/v1/assets/{first.json()['id']}")
    assert used_asset.status_code == 200
    assert used_asset.json()["responsible_employee_id"] == recipient.json()["id"]
    assert used_asset.json()["user_employee_id"] == worker.json()["id"]

    assert (await login(admin, "admin", admin.admin_password)).status_code == 200
    rejected_transfer = await admin.post(
        f"/api/v1/assets/{second.json()['id']}/transfers",
        json={
            "to_department_id": target["id"],
            "to_location_id": target_location["id"],
            "to_employee_id": recipient.json()["id"],
            "basis": "Заявка ЭЦ-002",
            "comment": "Передача резервного ноутбука",
        },
    )
    assert rejected_transfer.status_code == 201
    assert (await login(admin, "mol-recipient", permanent)).status_code == 200
    rejected = await admin.post(
        f"/api/v1/asset-transfers/{rejected_transfer.json()['id']}/reject",
        json={"comment": "Повреждён корпус, требуется акт расхождения"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    hidden_asset = await admin.get(f"/api/v1/assets/{second.json()['id']}")
    assert hidden_asset.status_code == 404
