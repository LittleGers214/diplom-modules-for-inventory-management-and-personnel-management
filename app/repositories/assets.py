import builtins
from datetime import datetime
from typing import TypeVar
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.permissions import Principal
from app.db.base import Entity
from app.db.models.assets import (
    Asset,
    AssetLabelPrint,
    AssetTransfer,
    TransferNotification,
)
from app.db.models.directory import Department, Employee, Location
from app.schemas.common import ListQuery

EntityType = TypeVar("EntityType", bound=Entity)


class AssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def reference(
        self, model: type[EntityType], entity_id: UUID
    ) -> EntityType | None:
        return await self.session.get(model, entity_id)

    async def save_notifications(self, rows: list[TransferNotification]) -> None:
        self.session.add_all(rows)
        await self.session.flush()

    async def labels(self, asset_id: UUID) -> dict[str, object]:
        accounting, physical = aliased(Department), aliased(Department)
        mol, user = aliased(Employee), aliased(Employee)
        row = (
            (
                await self.session.execute(
                    select(
                        accounting.name.label("accounting_department_name"),
                        physical.name.label("physical_department_name"),
                        physical.id.label("physical_department_id"),
                        Location.name.label("location_name"),
                        mol.full_name.label("responsible_name"),
                        user.full_name.label("user_name"),
                    )
                    .select_from(Asset)
                    .join(accounting, accounting.id == Asset.department_id)
                    .join(Location, Location.id == Asset.location_id)
                    .join(physical, physical.id == Location.department_id)
                    .outerjoin(mol, mol.id == Asset.responsible_employee_id)
                    .outerjoin(user, user.id == Asset.user_employee_id)
                    .where(Asset.id == asset_id)
                )
            )
            .mappings()
            .one()
        )
        return dict(row)

    def visible(self, principal: Principal) -> ColumnElement[bool]:
        if principal.scope == "organization":
            return true()
        if principal.scope == "departments":
            return or_(
                Asset.department_id.in_(principal.departments),
                Asset.location_id.in_(
                    select(Location.id).where(
                        Location.department_id.in_(principal.departments)
                    )
                ),
                Asset.id.in_(
                    select(AssetTransfer.asset_id).where(
                        AssetTransfer.status == "pending",
                        AssetTransfer.to_department_id.in_(principal.departments),
                    )
                ),
            )
        if principal.employee_id:
            return or_(
                Asset.responsible_employee_id == principal.employee_id,
                Asset.user_employee_id == principal.employee_id,
                Asset.id.in_(
                    select(AssetTransfer.asset_id).where(
                        AssetTransfer.status == "pending",
                        AssetTransfer.transfer_type == "relocation",
                        AssetTransfer.to_employee_id == principal.employee_id,
                    )
                ),
            )
        return Asset.id.is_(None)

    async def next_barcode(self) -> str:
        number = await self.session.scalar(text("SELECT nextval('asset_barcode_seq')"))
        return f"AST-{int(number):010d}"

    async def next_request_number(self) -> str:
        number = await self.session.scalar(
            text("SELECT nextval('warehouse_request_seq')")
        )
        return f"ЗЯ-{datetime.now().year}-{int(number):06d}"

    async def next_waybill_number(self) -> str:
        number = await self.session.scalar(
            text("SELECT nextval('warehouse_waybill_seq')")
        )
        return f"НК-{datetime.now().year}-{int(number):06d}"

    async def save(self, entity: Asset | AssetLabelPrint | AssetTransfer) -> None:
        self.session.add(entity)
        await self.session.flush()

    async def get(
        self, asset_id: UUID, principal: Principal, *, lock: bool = False
    ) -> Asset | None:
        statement = select(Asset).where(Asset.id == asset_id, self.visible(principal))
        if lock:
            statement = statement.with_for_update().execution_options(
                populate_existing=True
            )
        return (await self.session.scalars(statement)).one_or_none()

    async def by_barcode(self, barcode: str, principal: Principal) -> Asset | None:
        return (
            await self.session.scalars(
                select(Asset).where(Asset.barcode == barcode, self.visible(principal))
            )
        ).one_or_none()

    async def list(
        self,
        principal: Principal,
        query: ListQuery,
        status: str | None,
        location_id: UUID | None,
    ) -> tuple[list[Asset], int]:
        statement = select(Asset).where(self.visible(principal))
        if query.q:
            statement = statement.where(
                or_(
                    Asset.name.icontains(query.q, autoescape=True),
                    Asset.inventory_number.icontains(query.q, autoescape=True),
                    Asset.barcode.icontains(query.q, autoescape=True),
                    Asset.serial_number.icontains(query.q, autoescape=True),
                )
            )
        if query.category_id:
            statement = statement.where(Asset.category_id == query.category_id)
        if query.department_id:
            statement = statement.where(Asset.department_id == query.department_id)
        if location_id:
            statement = statement.where(Asset.location_id == location_id)
        if status == "active":
            statement = statement.where(Asset.is_active.is_(True))
        elif status:
            statement = statement.where(Asset.status == status)
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = await self.session.scalars(
            statement.order_by(Asset.created_at.desc(), Asset.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows), total or 0

    async def print_stats(self, asset_id: UUID) -> tuple[int, datetime | None]:
        row = (
            await self.session.execute(
                select(
                    func.count(AssetLabelPrint.id),
                    func.max(AssetLabelPrint.printed_at),
                ).where(AssetLabelPrint.asset_id == asset_id)
            )
        ).one()
        return int(row[0]), row[1] if isinstance(row[1], datetime) else None

    def transfer_visible(self, principal: Principal) -> ColumnElement[bool]:
        if principal.scope == "organization":
            return true()
        if principal.scope == "departments":
            return or_(
                AssetTransfer.from_department_id.in_(principal.departments),
                AssetTransfer.to_department_id.in_(principal.departments),
                AssetTransfer.from_location_id.in_(
                    select(Location.id).where(
                        Location.department_id.in_(principal.departments)
                    )
                ),
                AssetTransfer.created_by == principal.user_id,
            )
        if principal.employee_id:
            return or_(
                AssetTransfer.from_employee_id == principal.employee_id,
                AssetTransfer.to_employee_id == principal.employee_id,
                AssetTransfer.created_by == principal.user_id,
            )
        return AssetTransfer.id.is_(None)

    async def pending_transfer(self, asset_id: UUID) -> AssetTransfer | None:
        return (
            await self.session.scalars(
                select(AssetTransfer).where(
                    AssetTransfer.asset_id == asset_id,
                    AssetTransfer.status == "pending",
                )
            )
        ).one_or_none()

    async def transfer(
        self, transfer_id: UUID, principal: Principal, *, lock: bool = False
    ) -> AssetTransfer | None:
        statement = select(AssetTransfer).where(
            AssetTransfer.id == transfer_id,
            self.transfer_visible(principal),
        )
        if lock:
            statement = statement.with_for_update()
        return (await self.session.scalars(statement)).one_or_none()

    async def list_transfers(
        self,
        principal: Principal,
        query: ListQuery,
        status: str | None,
        asset_id: UUID | None,
        awaiting_me: bool = False,
    ) -> tuple[builtins.list[AssetTransfer], int]:
        statement = select(AssetTransfer).where(self.transfer_visible(principal))
        if awaiting_me:
            statement = statement.where(
                AssetTransfer.status == "pending",
                AssetTransfer.to_employee_id == principal.employee_id,
            )
        if status:
            statement = statement.where(AssetTransfer.status == status)
        if asset_id:
            statement = statement.where(AssetTransfer.asset_id == asset_id)
        if query.department_id:
            statement = statement.where(
                or_(
                    AssetTransfer.from_department_id == query.department_id,
                    AssetTransfer.to_department_id == query.department_id,
                )
            )
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = await self.session.scalars(
            statement.order_by(AssetTransfer.created_at.desc(), AssetTransfer.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows), total or 0

    async def lock_departments(self, ids: set[UUID]) -> None:
        await self.session.scalars(
            select(Department)
            .where(Department.id.in_(ids))
            .order_by(Department.id)
            .with_for_update()
        )
