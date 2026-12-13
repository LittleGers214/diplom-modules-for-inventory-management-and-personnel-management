from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.base import utcnow
from app.db.models.assets import (
    Asset,
    AssetLabelPrint,
    AssetTransfer,
    TransferNotification,
)
from app.db.models.directory import (
    AdmissionType,
    AssetCategory,
    CategoryAdmissionRule,
    Department,
    Employee,
    Location,
)
from app.db.models.events import (
    Admission,
    Enrollment,
    Event,
    EventDepartment,
    EventResult,
    EventType,
)
from app.db.models.inventories import (
    Inventory,
    InventoryDepartment,
    InventoryDiscrepancy,
    InventoryLocation,
    InventoryObservation,
    InventoryReport,
    InventorySnapshot,
)
from app.db.models.readiness import (
    DemoRun,
    DemoRunResource,
    EmployeeReadinessProfile,
    ReadinessProfile,
    ReadinessProfileAdmission,
    ReadinessProfileAssetCategory,
)
from app.services.inventories import InventoryService


class DemoDataService:
    def __init__(
        self,
        session: AsyncSession,
        run: DemoRun,
        principal: Principal,
        trace_id: str,
    ) -> None:
        self.session = session
        self.run = run
        self.principal = principal
        self.trace_id = trace_id

    async def execute(self, action: str) -> None:
        await self.ensure_baseline()
        handler = getattr(self, f"action_{action}", None)
        if handler is not None:
            await handler()

    async def ensure_baseline(self) -> None:
        if self.run.state.get("demo_data"):
            return
        suffix = str(self.run.id).split("-")[0].upper()
        department = Department(code=f"DM-{suffix}", name=f"Демо-цех {suffix}")
        self.session.add(department)
        await self.session.flush()
        warehouse = Location(
            code=f"DW-{suffix}",
            name="Демонстрационный склад",
            department_id=department.id,
        )
        workshop = Location(
            code=f"DC-{suffix}",
            name="Участок демонстрационного цеха",
            department_id=department.id,
        )
        category = AssetCategory(
            name=f"Демо-оборудование {suffix}",
            description="Изолированные данные показа",
        )
        admission_type = AdmissionType(
            name=f"Допуск к стенду {suffix}", description="Демонстрационный допуск"
        )
        self.session.add_all([warehouse, workshop, category, admission_type])
        await self.session.flush()
        mol = Employee(
            personnel_number=f"DMOL-{suffix}",
            full_name="Смирнова Анна — МОЛ",
            position="Материально ответственное лицо",
            department_id=department.id,
        )
        worker = Employee(
            personnel_number=f"DWRK-{suffix}",
            full_name="Кузнецов Илья — пользователь",
            position="Оператор оборудования",
            department_id=department.id,
        )
        self.session.add_all([mol, worker])
        await self.session.flush()
        rule = CategoryAdmissionRule(
            category_id=category.id, admission_type_id=admission_type.id
        )
        barcode = f"AST-{self.run.id.int % 10_000_000_000:010d}"
        asset = Asset(
            name="Демонстрационный измерительный стенд",
            category_id=category.id,
            inventory_number=f"DEMO-{suffix}",
            barcode=barcode,
            registered_at=date.today(),
            department_id=department.id,
            location_id=warehouse.id,
            status="stored",
            serial_number=f"SN-{suffix}",
            purchase_cost=Decimal("125000.00"),
        )
        profile = ReadinessProfile(
            name=f"Оператор стенда {suffix}",
            description="Профиль для демонстрации связанного алгоритма",
            department_id=department.id,
        )
        self.session.add_all([rule, asset, profile])
        await self.session.flush()
        self.session.add_all(
            [
                ReadinessProfileAdmission(
                    profile_id=profile.id, admission_type_id=admission_type.id
                ),
                ReadinessProfileAssetCategory(
                    profile_id=profile.id, category_id=category.id
                ),
                EmployeeReadinessProfile(
                    employee_id=worker.id,
                    profile_id=profile.id,
                    assigned_by=self.run.started_by,
                ),
            ]
        )
        event_type = await self.session.scalar(
            select(EventType).where(EventType.is_active.is_(True)).limit(1)
        )
        if event_type is None:
            event_type = EventType(name=f"Экзамен {suffix}")
            self.session.add(event_type)
            await self.session.flush()
            await self.track("event_type", event_type.id)
        now = utcnow()
        event = Event(
            title=f"Экзамен для оператора стенда {suffix}",
            event_type_id=event_type.id,
            description="Демонстрационное мероприятие",
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=2, hours=1),
            venue="Учебный класс 101",
            organizer_id=self.run.started_by,
            capacity=10,
            enrollment_opens_at=now - timedelta(days=1),
            enrollment_closes_at=now + timedelta(days=1),
            admission_type_id=admission_type.id,
            admission_validity_days=365,
            status="draft",
        )
        inventory = Inventory(
            number=f"DINV-{suffix}",
            title=f"Демонстрационная проверка {suffix}",
            basis="Приказ о проведении демонстрационной инвентаризации",
            starts_on=date.today(),
            ends_on=date.today() + timedelta(days=1),
            status="draft",
            created_by=self.run.started_by,
        )
        self.session.add_all([event, inventory])
        await self.session.flush()
        self.session.add_all(
            [
                EventDepartment(event_id=event.id, department_id=department.id),
                InventoryDepartment(
                    inventory_id=inventory.id, department_id=department.id
                ),
                InventoryLocation(inventory_id=inventory.id, location_id=workshop.id),
            ]
        )
        ids = {
            "department": department.id,
            "warehouse": warehouse.id,
            "workshop": workshop.id,
            "category": category.id,
            "admission_type": admission_type.id,
            "rule": rule.id,
            "mol": mol.id,
            "worker": worker.id,
            "asset": asset.id,
            "profile": profile.id,
            "event": event.id,
            "inventory": inventory.id,
        }
        for resource_type, resource_id in ids.items():
            await self.track(resource_type, resource_id)
        self.run.state = {
            **self.run.state,
            "demo_data": {key: str(value) for key, value in ids.items()},
        }

    def id(self, key: str) -> UUID:
        data = self.run.state.get("demo_data", {})
        if not isinstance(data, dict) or key not in data:
            raise RuntimeError("Demo data is not initialized")
        return UUID(str(data[key]))

    async def action_transfer_request(self) -> None:
        if await self.resource("responsibility_transfer"):
            return
        transfer = AssetTransfer(
            transfer_type="responsibility",
            request_number=f"ДЗ-{str(self.run.id)[:8].upper()}",
            asset_id=self.id("asset"),
            from_department_id=self.id("department"),
            from_location_id=self.id("warehouse"),
            to_department_id=self.id("department"),
            to_location_id=self.id("workshop"),
            to_employee_id=self.id("mol"),
            basis="Заявка подразделения на демонстрационный стенд",
            comment="Передача материально ответственному лицу",
            created_by=self.run.started_by,
        )
        self.session.add(transfer)
        await self.session.flush()
        await self.track("responsibility_transfer", transfer.id)

    async def action_accept_responsibility(self) -> None:
        await self.action_transfer_request()
        transfer_id = await self.resource("responsibility_transfer")
        if transfer_id is None:
            return
        transfer = await self.session.get(AssetTransfer, transfer_id)
        asset = await self.session.get(Asset, self.id("asset"))
        if transfer and transfer.status == "pending" and asset:
            transfer.status = "accepted"
            transfer.waybill_number = f"ДН-{str(self.run.id)[:8].upper()}"
            transfer.decided_by = self.run.started_by
            transfer.decided_at = utcnow()
            asset.location_id = self.id("workshop")
            asset.responsible_employee_id = self.id("mol")
            asset.status = "in_use"

    async def action_assign_user(self) -> None:
        await self.action_accept_responsibility()
        if await self.resource("usage_transfer"):
            return
        asset = await self.session.get(Asset, self.id("asset"))
        if asset is None:
            return
        transfer = AssetTransfer(
            transfer_type="usage",
            request_number=f"ДП-{str(self.run.id)[:8].upper()}",
            waybill_number=f"ДА-{str(self.run.id)[:8].upper()}",
            asset_id=asset.id,
            from_department_id=asset.department_id,
            from_location_id=asset.location_id,
            from_employee_id=asset.responsible_employee_id,
            to_department_id=asset.department_id,
            to_location_id=asset.location_id,
            to_employee_id=self.id("worker"),
            basis="Назначение фактического пользователя",
            comment="Материальная ответственность остаётся за МОЛ",
            status="accepted",
            created_by=self.run.started_by,
            decided_by=self.run.started_by,
            decided_at=utcnow(),
        )
        self.session.add(transfer)
        asset.user_employee_id = self.id("worker")
        await self.session.flush()
        await self.track("usage_transfer", transfer.id)

    async def action_inventory_open(self) -> None:
        inventory = await self.session.get(Inventory, self.id("inventory"))
        asset = await self.session.get(Asset, self.id("asset"))
        if inventory is None or asset is None or inventory.status != "draft":
            return
        inventory.status = "open"
        inventory.opened_at = utcnow()
        snapshot = InventorySnapshot(
            inventory_id=inventory.id,
            asset_id=asset.id,
            asset_version=asset.version,
            barcode=asset.barcode,
            inventory_number=asset.inventory_number,
            name=asset.name,
            department_id=asset.department_id,
            location_id=asset.location_id,
            responsible_employee_id=asset.responsible_employee_id,
            asset_status=asset.status,
        )
        self.session.add(snapshot)
        await self.session.flush()
        await self.track("snapshot", snapshot.id)

    async def action_inventory_scan(self) -> None:
        await self.action_inventory_open()
        if await self.resource("observation"):
            return
        asset = await self.session.get(Asset, self.id("asset"))
        snapshot_id = await self.resource("snapshot")
        if asset is None or snapshot_id is None:
            return
        request_id = uuid4()
        observation = InventoryObservation(
            inventory_id=self.id("inventory"),
            request_id=request_id,
            request_hash=sha256(str(request_id).encode()).hexdigest(),
            barcode=asset.barcode,
            asset_id=asset.id,
            snapshot_id=snapshot_id,
            actual_location_id=self.id("workshop"),
            actual_employee_id=self.id("worker"),
            condition="ok",
            operator_id=self.run.started_by,
            observed_at=utcnow(),
            result_kind="found",
        )
        self.session.add(observation)
        await self.session.flush()
        await self.track("observation", observation.id)

    async def action_inventory_discrepancy(self) -> None:
        await self.action_inventory_scan()
        if await self.resource("discrepancy"):
            return
        observation_id = await self.resource("observation")
        snapshot_id = await self.resource("snapshot")
        discrepancy = InventoryDiscrepancy(
            inventory_id=self.id("inventory"),
            code="D09",
            snapshot_id=snapshot_id,
            observation_id=observation_id,
            asset_id=self.id("asset"),
            barcode=(await self.session.get(Asset, self.id("asset"))).barcode,  # type: ignore[union-attr]
            expected={"responsible": str(self.id("mol"))},
            actual={"user": str(self.id("worker"))},
        )
        self.session.add(discrepancy)
        inventory = await self.session.get(Inventory, self.id("inventory"))
        if inventory:
            inventory.status = "review"
            inventory.collection_finished_at = utcnow()
        await self.session.flush()
        await self.track("discrepancy", discrepancy.id)

    async def action_inventory_resolve(self) -> None:
        await self.action_inventory_discrepancy()
        discrepancy_id = await self.resource("discrepancy")
        discrepancy = (
            await self.session.get(InventoryDiscrepancy, discrepancy_id)
            if discrepancy_id
            else None
        )
        if discrepancy and discrepancy.decision is None:
            discrepancy.decision = "Подтвердить фактического пользователя"
            discrepancy.comment = "Ответственность остаётся за МОЛ"
            discrepancy.reviewed_by = self.run.started_by
            discrepancy.resolved_at = utcnow()

    async def action_inventory_quick_report(self) -> None:
        if (
            self.run.scenario != "inventory_quick"
            or "administrator" not in self.principal.roles
        ):
            from app.core.exceptions import DomainError

            raise DomainError("forbidden", "Только для упрощённой демонстрации", 403)
        await self.action_inventory_discrepancy()
        inventory = await self.session.get(Inventory, self.id("inventory"))
        if inventory is None:
            return
        service = InventoryService(self.session, self.principal, self.trace_id)
        snapshots, discrepancies = await service.repo.report_rows(inventory.id)
        values = await service.report_values(inventory, snapshots, discrepancies)
        values["demo_unapproved"] = True
        values["approver"] = "Утверждение не проводилось"
        values["approver_position"] = ""
        values["approved_at"] = ""
        for row in cast(list[dict[str, object]], values["rows"]):
            row["decision"] = (
                "Зафиксировано в демонстрационном режиме; "
                "решение комиссии не принималось"
            )
        inventory.status = "closed"
        inventory.closed_at = utcnow()
        for fmt in ("docx", "pdf"):
            if await self.resource(f"report_{fmt}"):
                continue
            content = (
                service.build_docx(values)
                if fmt == "docx"
                else service.build_pdf(values)
            )
            report = InventoryReport(
                inventory_id=inventory.id,
                format=fmt,
                result_version=inventory.version,
                template_version="inventory-neutral-v3",
                values=values,
                checksum=sha256(content).hexdigest(),
                content=content,
                generated_at=utcnow(),
            )
            self.session.add(report)
            await self.session.flush()
            await self.track(f"report_{fmt}", report.id)
        service.audit(
            "inventory.demo_completed_without_approval",
            inventory.id,
            {"demo_run_id": str(self.run.id)},
        )

    async def action_inventory_close(self) -> None:
        await self.action_inventory_resolve()
        inventory = await self.session.get(Inventory, self.id("inventory"))
        if inventory is None:
            return
        inventory.status = "closed"
        inventory.submitted_at = inventory.submitted_at or utcnow()
        inventory.approved_by = self.run.started_by
        inventory.approved_at = utcnow()
        inventory.closed_at = utcnow()
        if not await self.resource("report_pdf"):
            for fmt in ("pdf", "docx"):
                await InventoryService(
                    self.session, self.principal, self.trace_id
                ).report(inventory.id, fmt)
                report = await self.session.scalar(
                    select(InventoryReport).where(
                        InventoryReport.inventory_id == inventory.id,
                        InventoryReport.format == fmt,
                    )
                )
                if report is not None:
                    await self.track(f"report_{fmt}", report.id)

    async def action_event_publish(self) -> None:
        event = await self.session.get(Event, self.id("event"))
        if event and event.status == "draft":
            event.status = "published"

    async def action_enroll(self) -> None:
        await self.action_event_publish()
        if await self.resource("enrollment"):
            return
        enrollment = Enrollment(
            event_id=self.id("event"),
            employee_id=self.id("worker"),
            status="enrolled",
            enrolled_by=self.run.started_by,
        )
        self.session.add(enrollment)
        await self.session.flush()
        await self.track("enrollment", enrollment.id)

    async def action_result(self) -> None:
        await self.action_enroll()
        if await self.resource("result"):
            return
        enrollment_id = await self.resource("enrollment")
        if enrollment_id is None:
            return
        result = EventResult(
            enrollment_id=enrollment_id,
            outcome="passed",
            result_date=date.today(),
            score=Decimal("95"),
            comment="Демонстрационный успешный результат",
            recorded_by=self.run.started_by,
        )
        self.session.add(result)
        await self.session.flush()
        await self.track("result", result.id)

    async def action_admission(self) -> None:
        await self.action_result()
        if await self.resource("admission"):
            return
        result_id = await self.resource("result")
        now = utcnow()
        admission = Admission(
            employee_id=self.id("worker"),
            admission_type_id=self.id("admission_type"),
            source_result_id=result_id,
            basis="Успешный демонстрационный экзамен",
            valid_from=now,
            valid_until=now + timedelta(days=365),
            issued_by=self.run.started_by,
        )
        self.session.add(admission)
        await self.session.flush()
        await self.track("admission", admission.id)

    async def track(self, resource_type: str, resource_id: UUID) -> None:
        self.session.add(
            DemoRunResource(
                demo_run_id=self.run.id,
                resource_type=resource_type,
                resource_id=resource_id,
            )
        )

    async def resource(self, resource_type: str) -> UUID | None:
        result = await self.session.scalar(
            select(DemoRunResource.resource_id).where(
                DemoRunResource.demo_run_id == self.run.id,
                DemoRunResource.resource_type == resource_type,
            )
        )
        return result if isinstance(result, UUID) else None

    async def cleanup(self) -> None:
        inventory_id = await self.resource("inventory")
        event_id = await self.resource("event")
        profile_id = await self.resource("profile")
        ids = {
            row.resource_type: row.resource_id
            for row in await self.session.scalars(
                select(DemoRunResource).where(
                    DemoRunResource.demo_run_id == self.run.id
                )
            )
        }
        for inventory_model, key in (
            (InventoryReport, "report_pdf"),
            (InventoryReport, "report_docx"),
            (InventoryDiscrepancy, "discrepancy"),
            (InventoryObservation, "observation"),
            (InventorySnapshot, "snapshot"),
        ):
            if key in ids:
                await self.session.execute(
                    delete(inventory_model).where(inventory_model.id == ids[key])
                )
        if inventory_id:
            await self.session.execute(
                delete(InventoryLocation).where(
                    InventoryLocation.inventory_id == inventory_id
                )
            )
            await self.session.execute(
                delete(InventoryDepartment).where(
                    InventoryDepartment.inventory_id == inventory_id
                )
            )
            await self.session.execute(
                delete(Inventory).where(Inventory.id == inventory_id)
            )
        for process_model, key in (
            (Admission, "admission"),
            (EventResult, "result"),
            (Enrollment, "enrollment"),
        ):
            if key in ids:
                await self.session.execute(
                    delete(process_model).where(process_model.id == ids[key])
                )
        if event_id:
            await self.session.execute(
                delete(EventDepartment).where(EventDepartment.event_id == event_id)
            )
            await self.session.execute(delete(Event).where(Event.id == event_id))
        if profile_id:
            await self.session.execute(
                delete(EmployeeReadinessProfile).where(
                    EmployeeReadinessProfile.profile_id == profile_id
                )
            )
            await self.session.execute(
                delete(ReadinessProfileAdmission).where(
                    ReadinessProfileAdmission.profile_id == profile_id
                )
            )
            await self.session.execute(
                delete(ReadinessProfileAssetCategory).where(
                    ReadinessProfileAssetCategory.profile_id == profile_id
                )
            )
            await self.session.execute(
                delete(ReadinessProfile).where(ReadinessProfile.id == profile_id)
            )
        for key in (
            "usage_transfer",
            "responsibility_transfer",
            "outbound_transfer",
            "return_transfer",
        ):
            if key in ids:
                await self.session.execute(
                    delete(TransferNotification).where(
                        TransferNotification.transfer_id == ids[key]
                    )
                )
                await self.session.execute(
                    delete(AssetTransfer).where(AssetTransfer.id == ids[key])
                )
        if "asset" in ids:
            await self.session.execute(
                delete(AssetLabelPrint).where(AssetLabelPrint.asset_id == ids["asset"])
            )
        for directory_model, key in (
            (Asset, "asset"),
            (CategoryAdmissionRule, "rule"),
            (Employee, "worker"),
            (Employee, "mol"),
            (Location, "workshop"),
            (Location, "warehouse"),
            (AssetCategory, "category"),
            (AdmissionType, "admission_type"),
            (Department, "department"),
            (Department, "storage_department"),
            (EventType, "event_type"),
        ):
            if key in ids:
                await self.session.execute(
                    delete(directory_model).where(directory_model.id == ids[key])
                )
        await self.session.execute(
            delete(DemoRunResource).where(DemoRunResource.demo_run_id == self.run.id)
        )
