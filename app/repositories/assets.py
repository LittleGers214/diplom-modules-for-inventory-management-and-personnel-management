import builtins
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.models.assets import Asset, AssetLabelPrint, AssetTransfer
from app.schemas.common import ListQuery


class AssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def visible(self, principal: Principal) -> ColumnElement[bool]:
        if principal.scope == "organization":
            return true()
        if principal.scope == "departments":
            return Asset.department_id.in_(principal.departments)
        if principal.employee_id:
            return or_(
                Asset.responsible_employee_id == principal.employee_id,
                Asset.user_employee_id == principal.employee_id,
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
            statement = statement.with_for_update()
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
            )
        if principal.employee_id:
            return or_(
                AssetTransfer.from_employee_id == principal.employee_id,
                AssetTransfer.to_employee_id == principal.employee_id,
            )
        return AssetTransfer.id.is_(None)

    async def pending_transfer(self, asset_id: UUID) -> AssetTransfer | None:
        return (
            await self.session.scalars(
                select(AssetTransfer)
                .where(
                    AssetTransfer.asset_id == asset_id,
                    AssetTransfer.status == "pending",
                )
                .with_for_update()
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
    ) -> tuple[builtins.list[AssetTransfer], int]:
        statement = select(AssetTransfer).where(self.transfer_visible(principal))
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
