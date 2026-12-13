from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update

from app.db.models.assets import Asset, AssetTransfer
from app.db.models.events import Admission
from app.db.models.inventories import Inventory, InventoryReport


async def readiness_references(admin):
    department = await admin.post(
        "/api/v1/departments", json={"code": "RDY", "name": "Испытательный цех"}
    )
    assert department.status_code == 201, department.text
    employee = await admin.post(
        "/api/v1/employees",
        json={
            "personnel_number": "RDY-001",
            "full_name": "Демонстрационный сотрудник",
            "position": "Оператор",
            "department_id": department.json()["id"],
        },
    )
    assert employee.status_code == 201, employee.text
    admission_type = await admin.post(
        "/api/v1/admission-types",
        json={"name": "Безопасная работа на стенде", "description": "Экзамен"},
    )
    assert admission_type.status_code == 201, admission_type.text
    profile = await admin.post(
        "/api/v1/readiness-profiles",
        json={
            "name": "Оператор испытательного стенда",
            "description": "Проверяемый профиль",
            "department_id": department.json()["id"],
            "expiry_warning_days": 30,
            "admission_type_ids": [admission_type.json()["id"]],
            "asset_category_ids": [],
        },
    )
    assert profile.status_code == 201, profile.text
    assigned = await admin.post(
        f"/api/v1/readiness-profiles/{profile.json()['id']}/assignments",
        json={"employee_ids": [employee.json()["id"]]},
    )
    assert assigned.status_code == 204, assigned.text
    return employee.json(), admission_type.json(), profile.json()


async def test_readiness_explains_block_warning_and_ready(admin):
    employee, admission_type, profile = await readiness_references(admin)
    url = f"/api/v1/employees/{employee['id']}/readiness"

    blocked = (await admin.get(url)).json()[0]
    assert blocked["status"] == "blocked"
    assert blocked["completion_percent"] == 0
    assert "отсутствует" in blocked["requirements"][0]["explanation"]

    now = datetime.now(UTC)
    async with admin.test_app.state.sessions() as session, session.begin():
        admission = Admission(
            employee_id=UUID(employee["id"]),
            admission_type_id=UUID(admission_type["id"]),
            basis="Тестовая проверка границы",
            valid_from=now - timedelta(days=1),
            valid_until=now,
            issued_by=UUID(admin.admin_id),
            is_active=True,
        )
        session.add(admission)
        await session.flush()
        admission_id = admission.id

    boundary = (await admin.get(url)).json()[0]
    assert boundary["status"] == "blocked"

    async with admin.test_app.state.sessions() as session, session.begin():
        await session.execute(
            update(Admission)
            .where(Admission.id == admission_id)
            .values(valid_until=now + timedelta(days=10))
        )
    warning = (await admin.get(url)).json()[0]
    assert warning["status"] == "warning"
    assert warning["completion_percent"] == 100

    async with admin.test_app.state.sessions() as session, session.begin():
        await session.execute(
            update(Admission)
            .where(Admission.id == admission_id)
            .values(valid_until=now + timedelta(days=60))
        )
    ready = (await admin.get(url)).json()[0]
    assert ready["status"] == "ready"
    assert ready["completion_percent"] == 100

    matrix = await admin.get(
        "/api/v1/readiness-dashboard", params={"profile_id": profile["id"]}
    )
    assert matrix.status_code == 200, matrix.text
    assert matrix.json()["ready"] == 1

    async with admin.test_app.state.sessions() as session, session.begin():
        await session.execute(delete(Admission).where(Admission.id == admission_id))


async def test_demo_steps_are_ordered_and_idempotent(admin):
    created = await admin.post("/api/v1/demo-runs", json={"scenario": "full"})
    assert created.status_code == 201, created.text
    run_id = created.json()["id"]

    out_of_order = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/1/execute")
    assert out_of_order.status_code == 409

    first = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/0/execute")
    repeated = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/0/execute")
    assert first.status_code == repeated.status_code == 200
    assert first.json()["title"] == repeated.json()["title"]
    assert repeated.json()["run"]["state"]["executed_steps"] == [0]

    second = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/1/execute")
    assert second.status_code == 200
    reset = await admin.post(f"/api/v1/demo-runs/{run_id}/reset")
    assert reset.status_code == 200
    assert reset.json()["state"]["resources"] == []


async def test_full_demo_creates_and_removes_real_scenario_data(admin):
    created = await admin.post("/api/v1/demo-runs", json={"scenario": "full"})
    assert created.status_code == 201, created.text
    run_id = created.json()["id"]
    last = None
    for step in range(20):
        last = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/{step}/execute")
        assert last.status_code == 200, last.text
    assert last is not None
    state = last.json()["run"]["state"]
    demo = state["demo_data"]

    async with admin.test_app.state.sessions() as session:
        asset = await session.get(Asset, UUID(demo["asset"]))
        inventory = await session.get(Inventory, UUID(demo["inventory"]))
        admission = await session.scalar(
            select(Admission).where(Admission.employee_id == UUID(demo["worker"]))
        )
        reports = list(
            await session.scalars(
                select(InventoryReport).where(
                    InventoryReport.inventory_id == UUID(demo["inventory"])
                )
            )
        )
        transfers = list(
            await session.scalars(
                select(AssetTransfer).where(
                    AssetTransfer.asset_id == UUID(demo["asset"])
                )
            )
        )
        assert asset is not None and asset.responsible_employee_id == UUID(demo["mol"])
        assert asset.user_employee_id == UUID(demo["worker"])
        assert inventory is not None and inventory.status == "closed"
        assert admission is not None
        assert {item.format for item in reports} == {"docx", "pdf"}
        assert {item.transfer_type for item in transfers} == {"responsibility", "usage"}

    reset = await admin.post(f"/api/v1/demo-runs/{run_id}/reset")
    assert reset.status_code == 200, reset.text
    async with admin.test_app.state.sessions() as session:
        assert await session.get(Asset, UUID(demo["asset"])) is None
        assert await session.get(Inventory, UUID(demo["inventory"])) is None


async def test_quick_inventory_reports_without_commission(admin):
    from app.db.models.inventories import InventoryDiscrepancy

    created = await admin.post(
        "/api/v1/demo-runs", json={"scenario": "inventory_quick"}
    )
    assert created.status_code == 201, created.text
    run_id = created.json()["id"]
    for step in range(5):
        response = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/{step}/execute")
        assert response.status_code == 200, response.text
    inventory_id = UUID(response.json()["run"]["state"]["demo_data"]["inventory"])
    repeated = await admin.post(f"/api/v1/demo-runs/{run_id}/steps/4/execute")
    assert repeated.status_code == 200
    async with admin.test_app.state.sessions() as session:
        inventory = await session.get(Inventory, inventory_id)
        assert inventory.status == "closed"
        assert inventory.approved_by is None
        assert inventory.approved_at is None
        discrepancy = await session.scalar(
            select(InventoryDiscrepancy).where(
                InventoryDiscrepancy.inventory_id == inventory_id
            )
        )
        assert discrepancy.decision is None
        assert discrepancy.resolved_at is None
        reports = list(
            await session.scalars(
                select(InventoryReport).where(
                    InventoryReport.inventory_id == inventory_id
                )
            )
        )
        assert {report.format for report in reports} == {"docx", "pdf"}
        for report in reports:
            assert report.values["demo_unapproved"] is True
            assert (
                "решение комиссии не принималось"
                in report.values["rows"][0]["decision"]
            )
    for fmt in ("docx", "pdf"):
        downloaded = await admin.get(
            f"/api/v1/inventories/{inventory_id}/reports/{fmt}"
        )
        assert downloaded.status_code == 200, downloaded.text
    reset = await admin.post(f"/api/v1/demo-runs/{run_id}/reset")
    assert reset.status_code == 200, reset.text


async def test_finish_preserves_data_and_cleanup_removes_printed_labels(admin):
    from app.db.base import utcnow
    from app.db.models.assets import AssetLabelPrint

    run = (await admin.post("/api/v1/demo-runs", json={"scenario": "assets"})).json()
    step = await admin.post(f"/api/v1/demo-runs/{run['id']}/steps/0/execute")
    assert step.status_code == 200, step.text
    asset_id = UUID(step.json()["run"]["state"]["demo_data"]["asset"])
    async with admin.test_app.state.sessions() as session, session.begin():
        session.add(
            AssetLabelPrint(
                asset_id=asset_id,
                printed_by=UUID(admin.admin_id),
                printed_at=utcnow(),
                format="a4",
            )
        )
    finished = await admin.post(f"/api/v1/demo-runs/{run['id']}/finish")
    assert finished.status_code == 200, finished.text
    async with admin.test_app.state.sessions() as session:
        assert await session.get(Asset, asset_id) is not None
    cleaned = await admin.post(f"/api/v1/demo-runs/{run['id']}/cleanup")
    assert cleaned.status_code == 200, cleaned.text
    assert (
        await admin.post(f"/api/v1/demo-runs/{run['id']}/steps/0/execute")
    ).status_code == 409
    assert (
        await admin.post(f"/api/v1/demo-runs/{run['id']}/cleanup")
    ).status_code == 200
    async with admin.test_app.state.sessions() as session:
        assert await session.get(Asset, asset_id) is None


async def test_relocation_demo_roundtrip_replay_and_cleanup(admin):
    import asyncio

    from app.db.models.assets import TransferNotification
    from app.db.models.identity import User

    run = (
        await admin.post("/api/v1/demo-runs", json={"scenario": "relocation"})
    ).json()
    endpoint = f"/api/v1/demo-runs/{run['id']}"
    assert (await admin.post(f"{endpoint}/steps/2/execute")).status_code == 409
    frames = []
    for step in range(10):
        responses = await asyncio.gather(
            *[admin.post(f"{endpoint}/steps/{step}/execute") for _ in range(2)]
        )
        for response in responses:
            assert response.status_code == 200, response.text
            assert response.json()["step_index"] == step
        assert responses[0].json()["context"] == responses[1].json()["context"]
        frames.append(responses[0].json()["context"])
    demo = response.json()["run"]["state"]["demo_data"]
    assert frames[0]["location"] == frames[2]["location"] == frames[9]["location"]
    assert frames[3]["location"] == frames[6]["location"] != frames[0]["location"]
    assert len({frame["custodian"] for frame in frames}) == 1
    assert len({frame["barcode"] for frame in frames}) == 1
    assert frames[1]["status"] == frames[2]["status"] == "pending"
    assert frames[3]["status"] == frames[7]["status"] == "accepted"
    assert frames[3]["waybill_number"] != frames[7]["waybill_number"]
    replay = await admin.post(f"{endpoint}/steps/2/execute")
    assert replay.json()["context"] == frames[2]
    assert replay.json()["step_index"] == 2
    async with admin.test_app.state.sessions() as session:
        asset = await session.get(Asset, UUID(demo["asset"]))
        assert asset.location_id == UUID(demo["workshop"])
        assert asset.responsible_employee_id == UUID(demo["mol"])
        transfers = list(
            await session.scalars(
                select(AssetTransfer).where(AssetTransfer.asset_id == asset.id)
            )
        )
        assert len(transfers) == 2
        assert all(row.verified_barcode == asset.barcode for row in transfers)
        notifications = list(
            await session.scalars(
                select(TransferNotification).where(
                    TransferNotification.transfer_id.in_([row.id for row in transfers])
                )
            )
        )
        assert len(notifications) == 4
        assert transfers[0].created_by != transfers[0].decided_by
    for frame in [frames[4], frames[8]]:
        document = await admin.get(
            f"/api/v1/asset-transfers/{frame['transfer_id']}/documents/waybill.pdf"
        )
        assert document.status_code == 200
        assert document.content.startswith(b"%PDF")
    other = (await admin.post("/api/v1/demo-runs", json={"scenario": "assets"})).json()
    other_step = (
        await admin.post(f"/api/v1/demo-runs/{other['id']}/steps/0/execute")
    ).json()
    other_asset = UUID(other_step["run"]["state"]["demo_data"]["asset"])
    reset = await admin.post(f"{endpoint}/reset")
    assert reset.status_code == 200, reset.text
    async with admin.test_app.state.sessions() as session:
        assert await session.get(Asset, UUID(demo["asset"])) is None
        assert await session.get(Asset, other_asset) is not None
        actor = await session.get(User, UUID(demo["mol_actor"]))
        assert actor is not None and not actor.is_active
    # A reset creates new fixture identities; retained audit actors cannot collide.
    restarted = await admin.post(f"{endpoint}/steps/0/execute")
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["run"]["state"]["demo_data"]["asset"] != demo["asset"]
    assert (await admin.post(f"{endpoint}/cleanup")).status_code == 200
