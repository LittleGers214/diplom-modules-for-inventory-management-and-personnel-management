import hashlib
from io import BytesIO
from pathlib import Path
from typing import cast
from uuid import UUID

from reportlab.graphics import renderSVG  # type: ignore[import-untyped]
from reportlab.graphics.barcode import (  # type: ignore[import-untyped]
    createBarcodeDrawing,
)
from reportlab.graphics.shapes import Drawing  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.units import mm  # type: ignore[import-untyped]
from reportlab.lib.utils import simpleSplit  # type: ignore[import-untyped]
from reportlab.pdfbase import pdfmetrics  # type: ignore[import-untyped]
from reportlab.pdfbase.ttfonts import TTFont  # type: ignore[import-untyped]
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.db.base import utcnow
from app.db.models.assets import (
    Asset,
    AssetLabelPrint,
    AssetTransfer,
    TransferNotification,
)
from app.db.models.directory import AssetCategory, Department, Employee, Location
from app.repositories.assets import AssetRepository
from app.repositories.inventories import InventoryRepository
from app.schemas.assets import AssetCreate, AssetTransferCreate, ConfirmReceipt
from app.services.audit import record


def _font() -> str:
    name = "AssetLabelFont"
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    candidates = (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    )
    for candidate in candidates:
        if candidate.exists():
            pdfmetrics.registerFont(TTFont(name, str(candidate)))
            return name
    return "Helvetica"


class AssetService:
    def __init__(
        self, session: AsyncSession, principal: Principal, trace_id: str
    ) -> None:
        self.session = session
        self.principal = principal
        self.trace = trace_id
        self.repo = AssetRepository(session)

    async def view(self, asset: Asset) -> dict[str, object]:
        values = {
            column.key: getattr(asset, column.key) for column in asset.__table__.columns
        }
        count, last = await self.repo.print_stats(asset.id)
        values["label_print_count"] = count
        values["last_label_printed_at"] = last
        values.update(await self.repo.labels(asset.id))
        return values

    async def create(self, data: AssetCreate) -> Asset:
        self.principal.require("assets.manage")
        category = await self.session.get(AssetCategory, data.category_id)
        department = (
            await self.session.scalars(
                select(Department)
                .where(Department.id == data.department_id)
                .with_for_update()
            )
        ).one_or_none()
        location = await self.session.get(Location, data.location_id)
        if (
            category is None
            or not category.is_active
            or department is None
            or not department.is_active
            or location is None
            or not location.is_active
        ):
            raise DomainError("invalid_reference", "Справочная запись недоступна", 409)
        if await InventoryRepository(self.session).area_locked(
            data.department_id, data.location_id
        ):
            raise DomainError(
                "inventory_area_locked",
                "В выбранной области проводится инвентаризация",
                409,
            )
        if location.department_id != department.id:
            raise DomainError(
                "location_department_mismatch",
                "Место не относится к выбранному подразделению",
                409,
            )
        if (
            self.principal.scope == "departments"
            and department.id not in self.principal.departments
        ):
            raise DomainError("forbidden", "Подразделение вне области доступа", 403)
        asset = Asset(
            **data.model_dump(),
            barcode=await self.repo.next_barcode(),
            status="stored",
        )
        await self.repo.save(asset)
        self.audit(
            "assets.created",
            asset.id,
            {
                "barcode": asset.barcode,
                "inventory_number": asset.inventory_number,
                "status": asset.status,
            },
        )
        return asset

    async def get(self, asset_id: UUID, *, lock: bool = False) -> Asset:
        if not self.permissions.intersection(
            {"assets.manage", "assets.read", "assets.own"}
        ):
            self.principal.require("assets.read")
        asset = await self.repo.get(asset_id, self.principal, lock=lock)
        if asset is None:
            raise DomainError("not_found", "Объект имущества не найден", 404)
        return asset

    async def scan(self, barcode: str) -> Asset:
        if not self.permissions.intersection(
            {"assets.manage", "assets.read", "assets.own"}
        ):
            self.principal.require("assets.read")
        normalized = barcode.strip()
        if (
            len(normalized) != 14
            or not normalized.startswith("AST-")
            or not normalized[4:].isdigit()
        ):
            raise DomainError("invalid_barcode", "Некорректный формат кода", 422)
        asset = await self.repo.by_barcode(normalized, self.principal)
        if asset is None:
            raise DomainError("unknown_barcode", "Метка не найдена", 404)
        self.audit("assets.scanned", asset.id, {"barcode": asset.barcode})
        return asset

    async def annul(self, asset_id: UUID, reason: str) -> Asset:
        self.principal.require("assets.manage")
        asset = await self.get(asset_id, lock=True)
        if asset.status != "stored" or asset.responsible_employee_id is not None:
            raise DomainError(
                "annulment_forbidden",
                "Аннулировать можно только объект на хранении без назначения",
                409,
            )
        asset.status = "annulled"
        asset.is_active = False
        asset.annulment_reason = reason
        asset.version += 1
        self.audit("assets.annulled", asset.id, {"reason": reason})
        return asset

    async def create_transfer(
        self, asset_id: UUID, data: AssetTransferCreate
    ) -> AssetTransfer:
        self.principal.require("transfers.manage")
        initial = await self.get(asset_id)
        initial_location_id = initial.location_id
        source_location = await self.session.get(Location, initial_location_id)
        assert source_location is not None
        await self.repo.lock_departments(
            {
                initial.department_id,
                source_location.department_id,
                data.to_department_id,
            }
        )
        asset = await self.get(asset_id, lock=True)
        if asset.location_id != initial_location_id:
            raise DomainError(
                "asset_changed", "Место изменилось. Повторите создание заявки", 409
            )
        if not asset.is_active or asset.status in {"written_off", "annulled"}:
            raise DomainError(
                "transfer_forbidden", "Неактивный объект нельзя передать", 409
            )
        if await self.repo.pending_transfer(asset.id):
            raise DomainError(
                "transfer_pending", "По объекту уже ожидается подтверждение", 409
            )
        department = await self.session.get(Department, data.to_department_id)
        location = await self.session.get(Location, data.to_location_id)
        employee = await self.session.get(Employee, data.to_employee_id)
        if not all(
            item is not None and item.is_active
            for item in (department, location, employee)
        ):
            raise DomainError(
                "invalid_reference", "Получатель или место недоступны", 409
            )
        assert department is not None
        assert location is not None
        assert employee is not None
        if (
            location.department_id != department.id
            or employee.department_id != department.id
        ):
            raise DomainError(
                "transfer_destination_mismatch",
                "Получатель и место должны относиться к подразделению назначения",
                409,
            )
        if data.transfer_type == "usage":
            if asset.responsible_employee_id is None:
                raise DomainError(
                    "custodian_required",
                    "Сначала назначьте материально ответственное лицо",
                    409,
                )
            if department.id != asset.department_id:
                raise DomainError(
                    "usage_department_mismatch",
                    "Пользователь оборудования должен относиться к подразделению МОЛ",
                    409,
                )
        if employee.user_id is None:
            raise DomainError(
                "recipient_without_account",
                "Получателю нужна учётная запись для подтверждения",
                409,
            )
        if (
            await InventoryRepository(self.session).area_locked(
                asset.department_id, asset.location_id
            )
            or await InventoryRepository(self.session).area_locked(
                department.id, location.id
            )
            or await InventoryRepository(self.session).area_locked(
                source_location.department_id, source_location.id
            )
        ):
            raise DomainError(
                "inventory_area_locked",
                "Передача недоступна во время инвентаризации",
                409,
            )
        transfer = AssetTransfer(
            to_storage=data.to_storage,
            transfer_type=data.transfer_type,
            request_number=await self.repo.next_request_number(),
            waybill_number=None,
            asset_id=asset.id,
            from_department_id=asset.department_id,
            from_location_id=asset.location_id,
            from_employee_id=asset.responsible_employee_id,
            from_user_employee_id=asset.user_employee_id,
            to_department_id=department.id,
            to_location_id=location.id,
            to_employee_id=employee.id,
            basis=data.basis,
            comment=data.comment,
            status="pending",
            created_by=self.principal.user_id,
        )
        await self.repo.save(transfer)
        self.audit(
            "asset_transfers.created",
            transfer.id,
            {
                "asset_id": str(asset.id),
                "transfer_type": data.transfer_type,
                "to_employee_id": str(employee.id),
            },
        )
        return transfer

    async def transfer(self, transfer_id: UUID, *, lock: bool = False) -> AssetTransfer:
        self.principal.require("transfers.read")
        transfer = await self.repo.transfer(transfer_id, self.principal, lock=lock)
        if transfer is None:
            raise DomainError("not_found", "Передача не найдена", 404)
        return transfer

    async def accept_transfer(self, transfer_id: UUID, comment: str) -> AssetTransfer:
        self.principal.require("transfers.receive")
        transfer = await self.transfer(transfer_id, lock=True)
        if transfer.transfer_type == "relocation":
            raise DomainError(
                "scan_required",
                "Для перемещения подтвердите получение по штрихкоду",
                409,
            )
        if transfer.status != "pending":
            raise DomainError("transfer_closed", "Передача уже обработана", 409)
        if self.principal.employee_id != transfer.to_employee_id:
            raise DomainError(
                "recipient_required",
                "Подтвердить может только указанный получатель",
                403,
            )
        asset = (
            await self.session.scalars(
                select(Asset).where(Asset.id == transfer.asset_id).with_for_update()
            )
        ).one_or_none()
        if asset is None:
            raise DomainError("not_found", "Объект имущества не найден", 404)
        if (
            asset.department_id != transfer.from_department_id
            or asset.location_id != transfer.from_location_id
            or asset.responsible_employee_id != transfer.from_employee_id
            or asset.user_employee_id != transfer.from_user_employee_id
        ):
            raise DomainError(
                "asset_changed", "Учётные сведения объекта изменились", 409
            )
        asset.location_id = transfer.to_location_id
        if transfer.transfer_type == "responsibility":
            asset.department_id = transfer.to_department_id
            asset.responsible_employee_id = transfer.to_employee_id
            asset.user_employee_id = None
        else:
            asset.user_employee_id = transfer.to_employee_id
        asset.status = "in_use"
        asset.version += 1
        transfer.status = "accepted"
        transfer.waybill_number = await self.repo.next_waybill_number()
        transfer.decided_by = self.principal.user_id
        transfer.decided_at = utcnow()
        transfer.decision_comment = comment or None
        transfer.version += 1
        self.audit(
            "asset_transfers.accepted",
            transfer.id,
            {
                "asset_id": str(asset.id),
                "transfer_type": transfer.transfer_type,
                "recipient": str(transfer.to_employee_id),
            },
        )
        return transfer

    async def confirm_receipt(
        self, transfer_id: UUID, data: ConfirmReceipt
    ) -> AssetTransfer:
        self.principal.require("transfers.receive")
        transfer = await self.transfer(transfer_id, lock=True)
        if transfer.to_employee_id != self.principal.employee_id:
            raise DomainError(
                "recipient_required",
                "Подтвердить может только назначенный получатель",
                403,
            )
        if transfer.transfer_type != "relocation":
            raise DomainError(
                "invalid_transfer_type", "Команда предназначена для перемещения", 409
            )
        digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
        if transfer.receipt_request_id == data.request_id:
            if transfer.receipt_hash != digest:
                raise DomainError(
                    "idempotency_conflict",
                    "Содержимое повторного запроса изменено",
                    409,
                )
            return transfer
        if transfer.status != "pending":
            raise DomainError("transfer_closed", "Передача уже обработана", 409)
        # Same ordered department locks as inventory opening, before locking the asset.
        source = await self.repo.reference(Location, transfer.from_location_id)
        assert source is not None
        await self.repo.lock_departments(
            {
                transfer.from_department_id,
                source.department_id,
                transfer.to_department_id,
            }
        )
        asset = await self.repo.get(transfer.asset_id, self.principal, lock=True)
        if asset is None:
            raise DomainError("not_found", "Объект не найден", 404)
        if asset.barcode != data.barcode:
            raise DomainError(
                "barcode_mismatch", "Метка не соответствует оборудованию в заявке", 409
            )
        if not asset.is_active or asset.status in {"written_off", "annulled"}:
            raise DomainError(
                "transfer_forbidden", "Объект больше недоступен для перемещения", 409
            )
        if (
            asset.department_id,
            asset.location_id,
            asset.responsible_employee_id,
            asset.user_employee_id,
        ) != (
            transfer.from_department_id,
            transfer.from_location_id,
            transfer.from_employee_id,
            transfer.from_user_employee_id,
        ):
            raise DomainError(
                "asset_changed",
                "Учётные сведения изменились. Оформите новую заявку",
                409,
            )
        inventory = InventoryRepository(self.session)
        for department_id, location_id in (
            (asset.department_id, asset.location_id),
            (source.department_id, source.id),
            (transfer.to_department_id, transfer.to_location_id),
        ):
            if await inventory.area_locked(department_id, location_id):
                raise DomainError(
                    "inventory_area_locked",
                    "Перемещение заблокировано инвентаризацией",
                    409,
                )
        destination = await self.repo.reference(Location, transfer.to_location_id)
        recipient = await self.repo.reference(Employee, transfer.to_employee_id)
        if (
            destination is None
            or not destination.is_active
            or recipient is None
            or not recipient.is_active
            or recipient.user_id != self.principal.user_id
            or destination.department_id != transfer.to_department_id
            or recipient.department_id != transfer.to_department_id
        ):
            raise DomainError(
                "invalid_reference", "Получатель или место недоступны", 409
            )
        asset.location_id = transfer.to_location_id
        if transfer.to_storage:
            asset.user_employee_id = None
            asset.status = "stored"
        asset.version += 1
        transfer.status = "accepted"
        transfer.waybill_number = await self.repo.next_waybill_number()
        transfer.decided_by = self.principal.user_id
        transfer.decided_at = utcnow()
        transfer.decision_comment = data.comment or None
        transfer.receipt_request_id = data.request_id
        transfer.receipt_hash = digest
        transfer.verified_barcode = data.barcode
        transfer.version += 1
        mol = (
            await self.repo.reference(Employee, asset.responsible_employee_id)
            if asset.responsible_employee_id
            else None
        )
        message = (
            f"Оборудование №{asset.inventory_number} «{asset.name}» "
            f"идентифицировано и принято: {source.name} → {destination.name}. "
            f"Принял: {recipient.full_name}, {transfer.decided_at:%d.%m.%Y %H:%M UTC}. "
            f"МОЛ: {mol.full_name if mol else 'не назначен'}. "
            "Ответственность сохранена."
        )
        recipients = {transfer.created_by, self.principal.user_id}
        if mol and mol.user_id:
            recipients.add(mol.user_id)
        notifications = [
            TransferNotification(
                user_id=user_id, transfer_id=transfer.id, message=message
            )
            for user_id in recipients
        ]
        self.audit(
            "asset_transfers.received",
            transfer.id,
            {"asset_id": str(asset.id), "barcode": asset.barcode, "message": message},
        )
        await self.repo.save_notifications(notifications)
        return transfer

    async def transfer_document(self, transfer: AssetTransfer, kind: str) -> bytes:
        if kind not in {"request", "waybill"}:
            raise DomainError("invalid_document", "Неизвестный вид документа", 404)
        if kind == "waybill" and not transfer.waybill_number:
            raise DomainError(
                "waybill_unavailable",
                "Накладная формируется после подтверждения получения",
                409,
            )
        asset = await self.session.get(Asset, transfer.asset_id)
        sender = (
            await self.session.get(Employee, transfer.from_employee_id)
            if transfer.from_employee_id
            else None
        )
        recipient = await self.session.get(Employee, transfer.to_employee_id)
        if asset is None or recipient is None:
            raise DomainError("not_found", "Данные документа недоступны", 404)
        source = await self.session.get(Location, transfer.from_location_id)
        destination = await self.session.get(Location, transfer.to_location_id)
        department = await self.session.get(Department, transfer.from_department_id)
        destination_department = await self.repo.reference(
            Department, transfer.to_department_id
        )
        relocation = transfer.transfer_type == "relocation"
        stream = BytesIO()
        canvas = Canvas(stream, pagesize=A4)
        canvas.setFont(_font(), 11)
        title = (
            "ЗАЯВКА НА ВЫДАЧУ ИМУЩЕСТВА"
            if kind == "request"
            else "НАКЛАДНАЯ НА ПЕРЕДАЧУ ИМУЩЕСТВА"
        )
        if relocation:
            title = (
                "ЗАЯВКА НА ПЕРЕМЕЩЕНИЕ ИМУЩЕСТВА"
                if kind == "request"
                else "НАКЛАДНАЯ НА ПЕРЕМЕЩЕНИЕ ИМУЩЕСТВА"
            )
        number = (
            transfer.request_number if kind == "request" else transfer.waybill_number
        )
        canvas.setFont(_font(), 15)
        canvas.drawCentredString(A4[0] / 2, 270 * mm, title)
        canvas.setFont(_font(), 11)
        operation = (
            "смена МОЛ"
            if transfer.transfer_type == "responsibility"
            else "выдача в пользование без ответственности"
        )
        if transfer.transfer_type == "relocation":
            operation = "перемещение без смены МОЛ (ответственность сохранена)"
        lines = [
            f"Номер: {number}",
            f"Дата: {transfer.created_at.astimezone().strftime('%d.%m.%Y')}",
            f"Имущество: {asset.name}",
            f"Инвентарный номер: {asset.inventory_number}",
            f"Штрихкод: {asset.barcode}",
            f"Серийный номер: {asset.serial_number or 'не указан'}",
            f"Откуда: {source.name if source else 'не указано'}",
            f"Куда: {destination.name if destination else 'не указано'}",
            f"{'МОЛ (сохраняется)' if relocation else 'Передающий МОЛ'}: "
            f"{sender.full_name if sender else 'не назначен'}",
            f"Получатель: {recipient.full_name}",
            f"Операция: {operation}",
            f"Основание и цель: {transfer.basis}",
        ]
        if transfer.transfer_type == "relocation":
            lines.extend(
                [
                    "Подразделение учёта: "
                    f"{department.name if department else 'не указано'}",
                    "Подразделение назначения: "
                    + (
                        destination_department.name
                        if destination_department
                        else "не указано"
                    ),
                    "МОЛ и подразделение учёта не изменяются.",
                ]
            )
            if transfer.to_storage:
                lines.append(
                    "Приём на хранение: назначение пользователя снято."
                    if transfer.status == "accepted"
                    else "При подтверждении приёма на хранение "
                    "назначение пользователя снимается."
                )
            if transfer.verified_barcode and transfer.decided_at:
                lines.append(f"Проверена метка: {transfer.verified_barcode}")
                lines.append(f"Принято: {transfer.decided_at:%d.%m.%Y %H:%M %Z}")
        if transfer.comment:
            lines.append(f"Комментарий: {transfer.comment}")
        if kind == "waybill" and transfer.decision_comment:
            lines.append(f"Подтверждение получателя: {transfer.decision_comment}")
        y = 250 * mm
        for line in lines:
            for fragment in simpleSplit(line, _font(), 11, A4[0] - 48 * mm):
                if y < 75 * mm:
                    canvas.showPage()
                    canvas.setFont(_font(), 11)
                    y = 270 * mm
                canvas.drawString(24 * mm, y, fragment)
                y -= 7 * mm
        canvas.drawString(
            24 * mm,
            55 * mm,
            f"{'Передал' if relocation else 'Передающий МОЛ'} "
            "__________________ / __________________",
        )
        canvas.drawString(
            24 * mm,
            42 * mm,
            f"{'Принял' if relocation else 'Получатель'} "
            "__________________ / __________________",
        )
        canvas.save()
        return stream.getvalue()

    async def reject_transfer(self, transfer_id: UUID, comment: str) -> AssetTransfer:
        self.principal.require("transfers.receive")
        if len(comment.strip()) < 3:
            raise DomainError(
                "rejection_reason_required", "Укажите причину отказа", 422
            )
        transfer = await self.transfer(transfer_id, lock=True)
        if transfer.status != "pending":
            raise DomainError("transfer_closed", "Передача уже обработана", 409)
        if self.principal.employee_id != transfer.to_employee_id:
            raise DomainError(
                "recipient_required", "Отклонить может только указанный получатель", 403
            )
        transfer.status = "rejected"
        transfer.decided_by = self.principal.user_id
        transfer.decided_at = utcnow()
        transfer.decision_comment = comment.strip()
        transfer.version += 1
        self.audit(
            "asset_transfers.rejected",
            transfer.id,
            {"asset_id": str(transfer.asset_id), "reason": comment.strip()},
        )
        return transfer

    @property
    def permissions(self) -> frozenset[str]:
        from app.core.permissions import permissions

        return permissions(self.principal.roles)

    def barcode_svg(self, asset: Asset) -> bytes:
        drawing = createBarcodeDrawing(
            "Code128",
            value=asset.barcode,
            barHeight=18 * mm,
            barWidth=0.32 * mm,
            humanReadable=True,
        )
        assert isinstance(drawing, Drawing)
        return cast(str, renderSVG.drawToString(drawing)).encode("utf-8")

    async def labels_pdf(self, assets: list[Asset], format_name: str) -> bytes:
        self.principal.require("assets.labels")
        stream = BytesIO()
        if format_name == "a4":
            canvas = Canvas(stream, pagesize=A4)
            width, height = 58 * mm, 30 * mm
            x_positions = [12 * mm, 76 * mm, 140 * mm]
            y_positions = [A4[1] - (14 + row * 35) * mm for row in range(8)]
            positions = [(x, y - height) for y in y_positions for x in x_positions]
            for index, asset in enumerate(assets):
                if index and index % len(positions) == 0:
                    canvas.showPage()
                x, y = positions[index % len(positions)]
                self._draw_label(canvas, asset, x, y, width, height)
            canvas.save()
        else:
            width, height = (
                (58 * mm, 30 * mm) if format_name == "58x30" else (40 * mm, 25 * mm)
            )
            canvas = Canvas(stream, pagesize=(width, height))
            for index, asset in enumerate(assets):
                if index:
                    canvas.showPage()
                self._draw_label(canvas, asset, 0, 0, width, height)
            canvas.save()
        now = utcnow()
        for asset in assets:
            await self.repo.save(
                AssetLabelPrint(
                    asset_id=asset.id,
                    printed_by=self.principal.user_id,
                    printed_at=now,
                    format=format_name,
                )
            )
            self.audit("asset_labels.printed", asset.id, {"format": format_name})
        return stream.getvalue()

    def _draw_label(
        self,
        canvas: Canvas,
        asset: Asset,
        x: float,
        y: float,
        width: float,
        height: float,
    ) -> None:
        canvas.setLineWidth(0.3)
        canvas.roundRect(x + mm, y + mm, width - 2 * mm, height - 2 * mm, 1.5 * mm)
        drawing = createBarcodeDrawing(
            "Code128",
            value=asset.barcode,
            barHeight=max(7 * mm, height * 0.38),
            barWidth=0.24 * mm,
            humanReadable=False,
        )
        scale = min((width - 6 * mm) / drawing.width, 1.0)
        canvas.saveState()
        canvas.translate(x + (width - drawing.width * scale) / 2, y + height * 0.40)
        canvas.scale(scale, 1)
        drawing.drawOn(canvas, 0, 0)
        canvas.restoreState()
        canvas.setFont(_font(), 7 if width >= 50 * mm else 6)
        canvas.drawCentredString(x + width / 2, y + height * 0.31, asset.barcode)
        canvas.setFont(_font(), 6 if width >= 50 * mm else 5)
        canvas.drawCentredString(
            x + width / 2, y + height * 0.20, asset.inventory_number[:32]
        )
        canvas.drawCentredString(x + width / 2, y + height * 0.09, asset.name[:36])

    def audit(self, action: str, object_id: UUID, after: dict[str, object]) -> None:
        record(
            self.session,
            actor=self.principal.user_id,
            action=action,
            trace_id=self.trace,
            object_type="assets",
            object_id=object_id,
            after=after,
        )
