from uuid import UUID

from app.core.exceptions import DomainError
from app.db.base import utcnow
from app.db.models.assets import Asset, TransferNotification
from app.db.models.directory import Department, Employee, Location
from app.repositories.asset_history import AssetHistoryRepository
from app.schemas.asset_history import (
    NotificationPage,
    NotificationResponse,
    ReceiptCard,
    RouteEntry,
    TransferChoice,
)
from app.schemas.common import ListQuery, Page
from app.services.assets import AssetService


class AssetHistoryService(AssetService):
    async def choices(
        self, asset_id: UUID, kind: str, query: ListQuery
    ) -> Page[TransferChoice]:
        self.principal.require("transfers.manage")
        await self.get(asset_id)
        rows, total = await AssetHistoryRepository(self.session).choices(kind, query)
        return Page(items=rows, total=total, page=query.page, page_size=query.page_size)

    async def notifications(self, query: ListQuery) -> NotificationPage:
        rows, total, unread = await AssetHistoryRepository(self.session).notifications(
            self.principal.user_id, query
        )
        return NotificationPage(
            items=[NotificationResponse.model_validate(row) for row in rows],
            total=total,
            page=query.page,
            page_size=query.page_size,
            unread_count=unread,
        )

    async def read_notification(self, notification_id: UUID) -> TransferNotification:
        row = await AssetHistoryRepository(self.session).notification(
            self.principal.user_id, notification_id
        )
        if row is None:
            raise DomainError("not_found", "Уведомление не найдено", 404)
        if row.read_at is None:
            row.read_at = utcnow()
        return row

    async def route(self, asset_id: UUID, query: ListQuery) -> Page[RouteEntry]:
        asset = await self.get(asset_id)
        rows, total = await AssetHistoryRepository(self.session).route(asset, query)
        return Page(items=rows, total=total, page=query.page, page_size=query.page_size)

    async def receipt_card(self, transfer_id: UUID) -> ReceiptCard:
        transfer = await self.transfer(transfer_id)
        asset = await self.repo.reference(Asset, transfer.asset_id)
        assert asset is not None
        source = await self.repo.reference(Location, transfer.from_location_id)
        destination = await self.repo.reference(Location, transfer.to_location_id)
        department = await self.repo.reference(Department, transfer.from_department_id)
        destination_department = await self.repo.reference(
            Department, transfer.to_department_id
        )
        mol = (
            await self.repo.reference(Employee, transfer.from_employee_id)
            if transfer.from_employee_id
            else None
        )
        recipient = await self.repo.reference(Employee, transfer.to_employee_id)
        assert (
            source
            and destination
            and department
            and destination_department
            and recipient
        )
        return ReceiptCard(
            asset_name=asset.name,
            inventory_number=asset.inventory_number,
            serial_number=asset.serial_number,
            source=source.name,
            destination=destination.name,
            accounting_department=department.name,
            destination_department=destination_department.name,
            custodian=mol.full_name if mol else "Не назначен",
            recipient=recipient.full_name,
            barcode=asset.barcode,
        )
