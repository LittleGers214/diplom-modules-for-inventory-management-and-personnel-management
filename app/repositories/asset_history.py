from uuid import UUID

from sqlalchemy import case, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models.assets import Asset, AssetTransfer, TransferNotification
from app.db.models.directory import Department, Employee, Location
from app.db.models.identity import User, UserRole
from app.db.models.inventories import Inventory, InventoryObservation
from app.schemas.asset_history import ReceiptCard, RouteEntry, TransferChoice
from app.schemas.common import ListQuery


class AssetHistoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def choices(
        self, kind: str, query: ListQuery
    ) -> tuple[list[TransferChoice], int]:
        if kind == "departments":
            statement = select(Department.id, Department.name.label("label")).where(
                Department.is_active.is_(True),
                Department.name.icontains(query.q, autoescape=True),
            )
        elif kind == "locations":
            statement = select(Location.id, Location.name.label("label")).where(
                Location.is_active.is_(True),
                Location.department_id == query.department_id,
                Location.name.icontains(query.q, autoescape=True),
            )
        else:
            statement = (
                select(Employee.id, Employee.full_name.label("label"))
                .join(User, User.id == Employee.user_id)
                .join(UserRole, UserRole.user_id == User.id)
                .where(
                    Employee.is_active.is_(True),
                    User.is_active.is_(True),
                    UserRole.role == "employee",
                    Employee.department_id == query.department_id,
                    Employee.full_name.icontains(query.q, autoescape=True),
                )
            )
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = await self.session.execute(
            statement.order_by("label")
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return [
            TransferChoice.model_validate(dict(row)) for row in rows.mappings()
        ], total or 0

    async def receipt_cards(self, transfer_ids: list[UUID]) -> dict[UUID, ReceiptCard]:
        source, destination = aliased(Location), aliased(Location)
        destination_department = aliased(Department)
        custodian, recipient = aliased(Employee), aliased(Employee)
        rows = await self.session.execute(
            select(
                AssetTransfer.id,
                Asset.name.label("asset_name"),
                Asset.inventory_number,
                Asset.serial_number,
                Asset.barcode,
                source.name.label("source"),
                destination.name.label("destination"),
                Department.name.label("accounting_department"),
                destination_department.name.label("destination_department"),
                func.coalesce(custodian.full_name, "Не назначен").label("custodian"),
                recipient.full_name.label("recipient"),
            )
            .join(Asset, Asset.id == AssetTransfer.asset_id)
            .join(source, source.id == AssetTransfer.from_location_id)
            .join(destination, destination.id == AssetTransfer.to_location_id)
            .join(Department, Department.id == AssetTransfer.from_department_id)
            .join(
                destination_department,
                destination_department.id == AssetTransfer.to_department_id,
            )
            .outerjoin(custodian, custodian.id == AssetTransfer.from_employee_id)
            .join(recipient, recipient.id == AssetTransfer.to_employee_id)
            .where(AssetTransfer.id.in_(transfer_ids))
        )
        return {
            row["id"]: ReceiptCard.model_validate(dict(row)) for row in rows.mappings()
        }

    async def notifications(
        self, user_id: UUID, query: ListQuery
    ) -> tuple[list[TransferNotification], int, int]:
        base = select(TransferNotification).where(
            TransferNotification.user_id == user_id
        )
        total = await self.session.scalar(
            select(func.count()).select_from(base.subquery())
        )
        unread = await self.session.scalar(
            select(func.count()).select_from(
                base.where(TransferNotification.read_at.is_(None)).subquery()
            )
        )
        rows = await self.session.scalars(
            base.order_by(
                TransferNotification.created_at.desc(), TransferNotification.id
            )
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows), total or 0, unread or 0

    async def notification(
        self, user_id: UUID, notification_id: UUID
    ) -> TransferNotification | None:
        return (
            await self.session.scalars(
                select(TransferNotification)
                .where(
                    TransferNotification.id == notification_id,
                    TransferNotification.user_id == user_id,
                )
                .with_for_update()
            )
        ).one_or_none()

    async def route(
        self, asset: Asset, query: ListQuery
    ) -> tuple[list[RouteEntry], int]:
        source, destination = aliased(Location), aliased(Location)
        actor = aliased(Employee)
        registration = select(
            Asset.id.label("id"),
            Asset.created_at.label("occurred_at"),
            literal("Регистрация имущества").label("title"),
            (Asset.name + literal(" · №") + Asset.inventory_number).label("detail"),
        ).where(Asset.id == asset.id)
        base = (
            select(
                AssetTransfer.id.label("id"),
                AssetTransfer.created_at.label("occurred_at"),
                literal("Заявка на передачу").label("title"),
                (
                    AssetTransfer.request_number
                    + literal(" · ")
                    + source.name
                    + literal(" → ")
                    + destination.name
                    + literal(" · Получатель: ")
                    + actor.full_name
                ).label("detail"),
            )
            .join(source, source.id == AssetTransfer.from_location_id)
            .join(destination, destination.id == AssetTransfer.to_location_id)
            .join(actor, actor.id == AssetTransfer.to_employee_id)
            .where(AssetTransfer.asset_id == asset.id)
        )
        accepted = base.with_only_columns(
            AssetTransfer.id.label("id"),
            AssetTransfer.decided_at.label("occurred_at"),
            case(
                (
                    AssetTransfer.transfer_type == "relocation",
                    "Перемещение · МОЛ сохранён",
                ),
                (
                    AssetTransfer.transfer_type == "responsibility",
                    "Передача ответственности МОЛ",
                ),
                else_="Выдача в пользование",
            ).label("title"),
            (
                AssetTransfer.waybill_number
                + literal(" · ")
                + source.name
                + literal(" → ")
                + destination.name
                + literal(" · Принял: ")
                + actor.full_name
                + literal(" · ")
                + func.coalesce(AssetTransfer.decision_comment, "")
            ).label("detail"),
        ).where(AssetTransfer.status == "accepted")
        observations = (
            select(
                InventoryObservation.id.label("id"),
                InventoryObservation.observed_at.label("occurred_at"),
                literal("Инвентаризационное наблюдение").label("title"),
                (
                    Inventory.number
                    + literal(" · ")
                    + Location.name
                    + literal(" · ")
                    + func.coalesce(Employee.full_name, User.login)
                ).label("detail"),
            )
            .join(Inventory, Inventory.id == InventoryObservation.inventory_id)
            .join(Location, Location.id == InventoryObservation.actual_location_id)
            .join(User, User.id == InventoryObservation.operator_id)
            .outerjoin(Employee, Employee.user_id == User.id)
            .where(InventoryObservation.asset_id == asset.id)
        )
        timeline = union_all(registration, base, accepted, observations).subquery()
        total = await self.session.scalar(select(func.count()).select_from(timeline))
        rows = await self.session.execute(
            select(timeline)
            .order_by(timeline.c.occurred_at.desc(), timeline.c.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return [
            RouteEntry.model_validate(dict(row)) for row in rows.mappings()
        ], total or 0
