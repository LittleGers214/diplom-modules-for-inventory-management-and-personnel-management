"""Isolated actors execute the normal relocation commands during an admin demo."""

from dataclasses import replace
from datetime import date
from uuid import uuid4, uuid5

from app.core.security import hash_password, random_token
from app.db.models.assets import Asset, AssetTransfer
from app.db.models.directory import AssetCategory, Department, Employee, Location
from app.db.models.identity import User
from app.schemas.assets import AssetTransferCreate, ConfirmReceipt
from app.services.assets import AssetService
from app.services.demo_data import DemoDataService


class RelocationDemoData(DemoDataService):
    async def ensure_baseline(self) -> None:
        if self.run.state.get("demo_data"):
            return
        suffix = f"{str(self.run.id)[:8]}-{uuid4().hex[:6]}"
        department = Department(code=f"RC-{suffix}", name=f"Демо-электроцех {suffix}")
        storage_department = Department(
            code=f"RW-{suffix}", name=f"Демо-склад {suffix}"
        )
        category = AssetCategory(name=f"Стенд для перемещения {suffix}")
        # These actors cannot sign in; their identities remain for immutable audit.
        mol_user = User(
            login=f"demo-mol-{suffix}",
            password_hash=hash_password(random_token()),
            is_active=False,
        )
        receiver_user = User(
            login=f"demo-store-{suffix}",
            password_hash=hash_password(random_token()),
            is_active=False,
        )
        self.session.add_all(
            [department, storage_department, category, mol_user, receiver_user]
        )
        await self.session.flush()
        workshop = Location(
            code=f"RC-{suffix}",
            name="Участок диагностики (демо)",
            department_id=department.id,
        )
        warehouse = Location(
            code=f"RW-{suffix}",
            name="Зона приёмки склада (демо)",
            department_id=storage_department.id,
        )
        mol = Employee(
            personnel_number=f"RM-{suffix}",
            full_name="Петров Пётр — МОЛ цеха (демо)",
            position="МОЛ",
            department_id=department.id,
            user_id=mol_user.id,
        )
        worker = Employee(
            personnel_number=f"RS-{suffix}",
            full_name="Иванов Иван — кладовщик (демо)",
            position="Кладовщик",
            department_id=storage_department.id,
            user_id=receiver_user.id,
        )
        self.session.add_all([workshop, warehouse, mol, worker])
        await self.session.flush()
        asset = Asset(
            name="Стенд: цех → склад → цех (демо)",
            inventory_number=f"DEMO-1234-{suffix}",
            barcode=f"AST-{uuid4().int % 10_000_000_000:010d}",
            registered_at=date.today(),
            category_id=category.id,
            department_id=department.id,
            location_id=workshop.id,
            responsible_employee_id=mol.id,
            status="stored",
        )
        self.session.add(asset)
        await self.session.flush()
        objects = {
            "department": department,
            "storage_department": storage_department,
            "category": category,
            "warehouse": warehouse,
            "workshop": workshop,
            "mol": mol,
            "worker": worker,
            "asset": asset,
            "mol_actor": mol_user,
            "storage_actor": receiver_user,
        }
        for key, obj in objects.items():
            await self.track(key, obj.id)
        self.run.state = {
            **self.run.state,
            "demo_data": {key: str(obj.id) for key, obj in objects.items()},
        }

    async def actor_service(self, returning: bool, receiving: bool) -> AssetService:
        employee_key = "mol" if returning == receiving else "worker"
        employee = await self.session.get(Employee, self.id(employee_key))
        assert employee is not None and employee.user_id is not None
        principal = replace(
            self.principal,
            user_id=employee.user_id,
            login=employee.full_name,
            roles=frozenset({"employee", "asset_manager"}),
            scope="departments",
            departments=frozenset({employee.department_id}),
            employee_id=employee.id,
            own_department_id=employee.department_id,
        )
        return AssetService(self.session, principal, self.trace_id)

    async def request_move(self, returning: bool) -> None:
        key = "return_transfer" if returning else "outbound_transfer"
        if await self.resource(key):
            return
        service = await self.actor_service(returning, False)
        transfer = await service.create_transfer(
            self.id("asset"),
            AssetTransferCreate(
                transfer_type="relocation",
                to_department_id=self.id(
                    "department" if returning else "storage_department"
                ),
                to_location_id=self.id("workshop" if returning else "warehouse"),
                to_employee_id=self.id("mol" if returning else "worker"),
                basis="Демонстрация: возврат в цех"
                if returning
                else "Демонстрация: передача на склад",
                comment="Перемещение без смены МОЛ",
            ),
        )
        await self.track(key, transfer.id)

    async def receive_move(self, returning: bool) -> None:
        key = "return_transfer" if returning else "outbound_transfer"
        transfer_id = await self.resource(key)
        assert transfer_id is not None
        asset = await self.session.get(Asset, self.id("asset"))
        assert asset is not None
        service = await self.actor_service(returning, True)
        await service.confirm_receipt(
            transfer_id,
            ConfirmReceipt(
                barcode=asset.barcode,
                request_id=uuid5(transfer_id, "demo-receipt"),
                comment="Демонстрационная сверка метки выполнена. МОЛ сохранён.",
            ),
        )

    async def scan_move(self, returning: bool) -> None:
        asset = await self.session.get(Asset, self.id("asset"))
        assert asset is not None
        service = await self.actor_service(returning, True)
        await service.scan(asset.barcode)

    async def action_relocation_scan(self) -> None:
        await self.scan_move(False)

    async def action_relocation_return_scan(self) -> None:
        await self.scan_move(True)

    async def action_relocation_request(self) -> None:
        await self.request_move(False)

    async def action_relocation_receive(self) -> None:
        await self.receive_move(False)

    async def action_relocation_return_request(self) -> None:
        await self.request_move(True)

    async def action_relocation_return_receive(self) -> None:
        await self.receive_move(True)

    async def snapshot(self, step: int) -> dict[str, str]:
        asset = await self.session.get(Asset, self.id("asset"))
        assert asset is not None
        location = await self.session.get(Location, asset.location_id)
        mol = await self.session.get(Employee, self.id("mol"))
        receiver = await self.session.get(Employee, self.id("worker"))
        assert location and mol and receiver
        returning = step >= 5
        transfer_id = await self.resource(
            "return_transfer" if returning else "outbound_transfer"
        )
        transfer = (
            await self.session.get(AssetTransfer, transfer_id) if transfer_id else None
        )
        return {
            "inventory_number": asset.inventory_number,
            "barcode": asset.barcode,
            "location": location.name,
            "custodian": mol.full_name,
            "sender": receiver.full_name if returning else mol.full_name,
            "recipient": mol.full_name if returning else receiver.full_name,
            "status": transfer.status if transfer else "initial",
            "transfer_id": str(transfer.id) if transfer else "",
            "request_number": transfer.request_number if transfer else "",
            "waybill_number": transfer.waybill_number or "" if transfer else "",
        }
