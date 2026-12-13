import asyncio
from contextlib import aclosing
from datetime import date
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db.models.assets import Asset, TransferNotification
from app.db.models.inventories import Inventory, InventoryDepartment
from app.repositories.inventories import InventoryRepository
from tests.api.test_assets import create_asset, grant_asset_manager, references
from tests.conftest import ORIGIN, login


async def actor(admin, name, department, scope):
    password = "Initial-" + str(uuid4())
    user = await admin.post(
        "/api/v1/users",
        json={
            "login": name,
            "password": password,
            "roles": ["employee", "asset_manager"],
            "scope": scope,
            "department_ids": [department["id"]] if scope == "departments" else [],
        },
    )
    assert user.status_code == 201, user.text
    employee = await admin.post(
        "/api/v1/employees",
        json={
            "personnel_number": name,
            "full_name": name,
            "position": "Ответственный",
            "department_id": department["id"],
            "user_id": user.json()["id"],
        },
    )
    assert employee.status_code == 201, employee.text
    client = AsyncClient(transport=ASGITransport(app=admin.test_app), base_url=ORIGIN)
    assert (await login(client, name, password)).status_code == 200
    permanent = "Permanent-" + str(uuid4())
    assert (
        await client.post(
            "/api/v1/auth/password",
            json={"current_password": password, "password": permanent},
        )
    ).status_code == 204
    assert (await login(client, name, permanent)).status_code == 200
    return client, employee.json()


async def setup(admin):
    await grant_asset_manager(admin)
    workshop, location, category = await references(admin)
    warehouse = (
        await admin.post(
            "/api/v1/departments", json={"code": "WH", "name": "Центральный склад"}
        )
    ).json()
    shelf = (
        await admin.post(
            "/api/v1/locations",
            json={
                "code": "WH1",
                "name": "Стеллаж склада",
                "department_id": warehouse["id"],
            },
        )
    ).json()
    mol, mol_employee = await actor(admin, "mol", workshop, "own")
    receiver, receiver_employee = await actor(
        admin, "warehouse", warehouse, "departments"
    )
    asset = (await create_asset(admin, "1234", (workshop, location, category))).json()
    async with admin.test_app.state.sessions() as session, session.begin():
        row = await session.get(Asset, UUID(asset["id"]))
        row.responsible_employee_id = UUID(mol_employee["id"])
        row.user_employee_id = UUID(mol_employee["id"])
        row.status = "in_use"
    return (
        mol,
        receiver,
        mol_employee,
        receiver_employee,
        asset,
        workshop,
        location,
        warehouse,
        shelf,
    )


async def request(client, asset, department, location, employee):
    response = await client.post(
        f"/api/v1/assets/{asset['id']}/transfers",
        json={
            "transfer_type": "relocation",
            "to_department_id": department["id"],
            "to_location_id": location["id"],
            "to_employee_id": employee["id"],
            "basis": "Приказ о перемещении на хранение",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_roundtrip_scan_scope_idempotency_and_notifications(admin, monkeypatch):
    (
        mol,
        receiver,
        mol_employee,
        employee,
        asset,
        workshop,
        location,
        warehouse,
        shelf,
    ) = await setup(admin)
    async with aclosing(mol), aclosing(receiver):
        choices = await mol.get(
            f"/api/v1/assets/{asset['id']}/transfer-options",
            params={"kind": "departments"},
        )
        assert choices.status_code == 200, choices.text
        assert warehouse["id"] in {item["id"] for item in choices.json()["items"]}
        recipients = await mol.get(
            f"/api/v1/assets/{asset['id']}/transfer-options",
            params={"kind": "employees", "department_id": warehouse["id"]},
        )
        assert recipients.json()["items"] == [
            {"id": employee["id"], "label": employee["full_name"]}
        ]
        assert (
            await receiver.get(
                f"/api/v1/assets/{asset['id']}/transfer-options",
                params={"kind": "departments"},
            )
        ).status_code == 404
        transfer = await request(mol, asset, warehouse, shelf, employee)
        details = (await mol.get("/api/v1/asset-transfers")).json()["items"][0][
            "details"
        ]
        assert details["destination_department"] == warehouse["name"]
        card = (
            await mol.get(f"/api/v1/asset-transfers/{transfer['id']}/receipt-card")
        ).json()
        assert card["destination_department"] == warehouse["name"]
        visible_departments = (await mol.get("/api/v1/departments")).json()["items"]
        assert warehouse["id"] not in {item["id"] for item in visible_departments}
        endpoint = f"/api/v1/asset-transfers/{transfer['id']}/confirm-receipt"
        body = {
            "request_id": str(uuid4()),
            "barcode": asset["barcode"],
            "comment": "Комплектность проверена",
        }
        assert (await mol.post(endpoint, json=body)).status_code == 403
        assert (
            await receiver.post(
                f"/api/v1/asset-transfers/{transfer['id']}/accept", json={}
            )
        ).status_code == 409
        assert (
            await receiver.post(endpoint, json={**body, "barcode": "AST-9999999999"})
        ).status_code == 409
        assert (
            await receiver.post(endpoint, json={**body, "barcode": "abc"})
        ).status_code == 422
        pending = await receiver.get("/api/v1/asset-transfers?awaiting_me=true")
        assert pending.json()["total"] == 1
        assert pending.json()["items"][0]["details"]["inventory_number"] == "1234"
        lookup = await receiver.get(f"/api/v1/assets/by-barcode/{asset['barcode']}")
        assert lookup.status_code == 200
        assert lookup.json()["location_id"] == location["id"]
        replies = await asyncio.gather(
            receiver.post(endpoint, json=body), receiver.post(endpoint, json=body)
        )
        assert [r.status_code for r in replies] == [200, 200], [r.text for r in replies]
        assert replies[0].json() == replies[1].json()
        assert replies[0].json()["verified_barcode"] == asset["barcode"]
        assert (
            await receiver.post(endpoint, json={**body, "comment": "Изменено"})
        ).status_code == 409
        assert (
            await receiver.post(endpoint, json={**body, "request_id": str(uuid4())})
        ).status_code == 409
        current = (await mol.get(f"/api/v1/assets/{asset['id']}")).json()
        assert current["department_id"] == workshop["id"]
        assert current["physical_department_id"] == warehouse["id"]
        assert current["location_id"] == shelf["id"]
        assert current["responsible_employee_id"] == mol_employee["id"]
        assert current["user_employee_id"] is None
        assert current["barcode"] == asset["barcode"]
        async with admin.test_app.state.sessions() as session, session.begin():
            inspection = Inventory(
                number="WAREHOUSE-SNAPSHOT",
                title="Проверка размещения",
                basis="Тест",
                starts_on=date.today(),
                ends_on=date.today(),
                status="cancelled",
                created_by=UUID(admin.admin_id),
            )
            session.add(inspection)
            await session.flush()
            assert (
                await InventoryRepository(session).create_snapshot(
                    inspection, [UUID(warehouse["id"])], [UUID(shelf["id"])]
                )
                == 1
            )
        for client in (mol, receiver):
            notifications = (await client.get("/api/v1/notifications")).json()
            assert notifications["unread_count"] == 1
            assert "1234" in notifications["items"][0]["message"]
        notification_id = notifications["items"][0]["id"]
        assert (
            await mol.post(f"/api/v1/notifications/{notification_id}/read")
        ).status_code == 404
        assert (
            await receiver.post(f"/api/v1/notifications/{notification_id}/read")
        ).status_code == 200
        assert (await receiver.get("/api/v1/notifications")).json()["unread_count"] == 0
        returning = await request(receiver, asset, workshop, location, mol_employee)
        details = (await receiver.get("/api/v1/asset-transfers")).json()["items"][0][
            "details"
        ]
        assert details["destination_department"] == workshop["name"]
        accepted = await mol.post(
            f"/api/v1/asset-transfers/{returning['id']}/confirm-receipt",
            json={"request_id": str(uuid4()), "barcode": asset["barcode"]},
        )
        assert accepted.status_code == 200, accepted.text
        current = (await mol.get(f"/api/v1/assets/{asset['id']}")).json()
        assert current["inventory_number"] == "1234"
        assert current["location_id"] == location["id"]
        assert current["responsible_employee_id"] == mol_employee["id"]
        assert (
            await receiver.get(f"/api/v1/assets/by-barcode/{asset['barcode']}")
        ).status_code == 404
        route = await mol.get(f"/api/v1/assets/{asset['id']}/route")
        assert route.status_code == 200, route.text
        assert route.json()["total"] == 5
        from reportlab.pdfgen.canvas import Canvas

        drawn = []
        original_draw = Canvas.drawString
        original_centered = Canvas.drawCentredString

        def capture(canvas, x, y, text, *args, **kwargs):
            drawn.append(text)
            return original_draw(canvas, x, y, text, *args, **kwargs)

        monkeypatch.setattr(Canvas, "drawString", capture)

        def capture_centered(canvas, x, y, text, *args, **kwargs):
            drawn.append(text)
            return original_centered(canvas, x, y, text, *args, **kwargs)

        monkeypatch.setattr(Canvas, "drawCentredString", capture_centered)
        assert (
            await mol.get(
                f"/api/v1/asset-transfers/{returning['id']}/documents/waybill.pdf"
            )
        ).content.startswith(b"%PDF")
        document_text = "\n".join(drawn)
        assert "НАКЛАДНАЯ НА ПЕРЕМЕЩЕНИЕ ИМУЩЕСТВА" in document_text
        assert "МОЛ (сохраняется): mol" in document_text
        assert "Передал ____" in document_text
        assert "Принял ____" in document_text
        assert "МОЛ склада" not in document_text
        assert f"Подразделение назначения: {workshop['name']}" in document_text
        async with admin.test_app.state.sessions() as session:
            assert (
                await session.scalar(
                    select(func.count()).select_from(TransferNotification)
                )
                == 4
            )


async def test_inventory_blocks_receipt_after_request(admin):
    mol, receiver, _, employee, asset, _, _, warehouse, shelf = await setup(admin)
    async with aclosing(mol), aclosing(receiver):
        transfer = await request(mol, asset, warehouse, shelf, employee)
        async with admin.test_app.state.sessions() as session, session.begin():
            inventory = Inventory(
                number="LOCK-1",
                title="Проверка склада",
                basis="Приказ",
                starts_on=date.today(),
                ends_on=date.today(),
                status="open",
                created_by=UUID(admin.admin_id),
            )
            session.add(inventory)
            await session.flush()
            session.add(
                InventoryDepartment(
                    inventory_id=inventory.id, department_id=UUID(warehouse["id"])
                )
            )
        reply = await receiver.post(
            f"/api/v1/asset-transfers/{transfer['id']}/confirm-receipt",
            json={"barcode": asset["barcode"], "request_id": str(uuid4())},
        )
        assert reply.status_code == 409
        assert reply.json()["code"] == "inventory_area_locked"
        assert (await receiver.get("/api/v1/notifications")).json()["total"] == 0
