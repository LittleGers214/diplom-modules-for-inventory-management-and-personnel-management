from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.models.assets import Asset
from app.db.models.directory import Location
from app.db.models.inventories import (
    Inventory,
    InventoryDepartment,
    InventoryDiscrepancy,
    InventoryLocation,
    InventoryObservation,
    InventoryObservationPhoto,
    InventoryParticipant,
    InventoryReport,
    InventorySnapshot,
)
from app.schemas.common import ListQuery


class InventoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def next_number(self) -> str:
        value = await self.session.scalar(
            text("SELECT nextval('inventory_number_seq')")
        )
        return f"INV-{date.today().year}-{int(value):05d}"

    async def save(self, entity: object) -> None:
        self.session.add(entity)
        await self.session.flush()

    def access_clause(self, principal: Principal):  # type: ignore[no-untyped-def]
        if principal.scope == "organization":
            return Inventory.id.is_not(None)
        if principal.scope == "departments":
            return Inventory.id.in_(
                select(InventoryDepartment.inventory_id).where(
                    InventoryDepartment.department_id.in_(principal.departments)
                )
            )
        return Inventory.id.in_(
            select(InventoryParticipant.inventory_id).where(
                InventoryParticipant.user_id == principal.user_id
            )
        )

    async def get(
        self, inventory_id: UUID, principal: Principal, *, lock: bool = False
    ) -> Inventory | None:
        statement = select(Inventory).where(
            Inventory.id == inventory_id, self.access_clause(principal)
        )
        if lock:
            statement = statement.with_for_update()
        return (await self.session.scalars(statement)).one_or_none()

    async def list_items(
        self, principal: Principal, query: ListQuery, status: str | None
    ) -> tuple[list[Inventory], int]:
        statement = select(Inventory).where(self.access_clause(principal))
        if query.q:
            statement = statement.where(
                or_(
                    Inventory.number.icontains(query.q, autoescape=True),
                    Inventory.title.icontains(query.q, autoescape=True),
                )
            )
        if status:
            statement = statement.where(Inventory.status == status)
        if query.department_id:
            statement = statement.where(
                Inventory.id.in_(
                    select(InventoryDepartment.inventory_id).where(
                        InventoryDepartment.department_id == query.department_id
                    )
                )
            )
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = await self.session.scalars(
            statement.order_by(Inventory.created_at.desc())
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows), total or 0

    async def relations(
        self, inventory_id: UUID
    ) -> tuple[list[UUID], list[UUID], list[UUID]]:
        departments = list(
            await self.session.scalars(
                select(InventoryDepartment.department_id).where(
                    InventoryDepartment.inventory_id == inventory_id
                )
            )
        )
        locations = list(
            await self.session.scalars(
                select(InventoryLocation.location_id).where(
                    InventoryLocation.inventory_id == inventory_id
                )
            )
        )
        participants = list(
            await self.session.scalars(
                select(InventoryParticipant.user_id).where(
                    InventoryParticipant.inventory_id == inventory_id
                )
            )
        )
        return departments, locations, participants

    async def is_participant(self, inventory_id: UUID, user_id: UUID) -> bool:
        return bool(
            await self.session.scalar(
                select(func.count())
                .select_from(InventoryParticipant)
                .where(
                    InventoryParticipant.inventory_id == inventory_id,
                    InventoryParticipant.user_id == user_id,
                )
            )
        )

    async def active_overlap(
        self, inventory_id: UUID, departments: Sequence[UUID], locations: Sequence[UUID]
    ) -> bool:
        active = select(Inventory.id).where(
            Inventory.id != inventory_id,
            Inventory.status.in_(("open", "review", "approval")),
        )
        by_department = InventoryDepartment.inventory_id.in_(active) & (
            InventoryDepartment.department_id.in_(departments)
        )
        if await self.session.scalar(
            select(func.count()).select_from(InventoryDepartment).where(by_department)
        ):
            return True
        if locations and await self.session.scalar(
            select(func.count())
            .select_from(InventoryLocation)
            .where(
                InventoryLocation.inventory_id.in_(active),
                InventoryLocation.location_id.in_(locations),
            )
        ):
            return True
        return False

    async def area_locked(self, department_id: UUID, location_id: UUID) -> bool:
        active = select(Inventory.id).where(
            Inventory.status.in_(("open", "review", "approval"))
        )
        department_lock = await self.session.scalar(
            select(func.count())
            .select_from(InventoryDepartment)
            .where(
                InventoryDepartment.inventory_id.in_(active),
                InventoryDepartment.department_id == department_id,
            )
        )
        location_lock = await self.session.scalar(
            select(func.count())
            .select_from(InventoryLocation)
            .where(
                InventoryLocation.inventory_id.in_(active),
                InventoryLocation.location_id == location_id,
            )
        )
        return bool(department_lock or location_lock)

    async def create_snapshot(
        self, inventory: Inventory, departments: list[UUID], locations: list[UUID]
    ) -> int:
        statement = select(Asset).where(
            Asset.is_active.is_(True),
            Asset.location_id.in_(
                select(Location.id).where(Location.department_id.in_(departments))
            ),
        )
        if locations:
            statement = statement.where(Asset.location_id.in_(locations))
        assets = list(
            await self.session.scalars(statement.order_by(Asset.id).with_for_update())
        )
        for asset in assets:
            self.session.add(
                InventorySnapshot(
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
            )
        await self.session.flush()
        return len(assets)

    async def snapshot_by_barcode(
        self, inventory_id: UUID, barcode: str
    ) -> InventorySnapshot | None:
        return (
            await self.session.scalars(
                select(InventorySnapshot).where(
                    InventorySnapshot.inventory_id == inventory_id,
                    InventorySnapshot.barcode == barcode,
                )
            )
        ).one_or_none()

    async def observation_by_request(
        self, inventory_id: UUID, request_id: UUID
    ) -> InventoryObservation | None:
        return (
            await self.session.scalars(
                select(InventoryObservation).where(
                    InventoryObservation.inventory_id == inventory_id,
                    InventoryObservation.request_id == request_id,
                )
            )
        ).one_or_none()

    async def observations_for_asset(
        self, inventory_id: UUID, asset_id: UUID
    ) -> list[InventoryObservation]:
        return list(
            await self.session.scalars(
                select(InventoryObservation)
                .where(
                    InventoryObservation.inventory_id == inventory_id,
                    InventoryObservation.asset_id == asset_id,
                    InventoryObservation.excluded.is_(False),
                    InventoryObservation.result_kind.in_(
                        ("found", "location_conflict")
                    ),
                )
                .order_by(InventoryObservation.observed_at)
            )
        )

    async def snapshots(self, inventory_id: UUID) -> list[InventorySnapshot]:
        return list(
            await self.session.scalars(
                select(InventorySnapshot)
                .where(InventorySnapshot.inventory_id == inventory_id)
                .order_by(InventorySnapshot.name)
            )
        )

    async def observations(self, inventory_id: UUID) -> list[InventoryObservation]:
        return list(
            await self.session.scalars(
                select(InventoryObservation)
                .where(InventoryObservation.inventory_id == inventory_id)
                .order_by(InventoryObservation.observed_at.desc())
            )
        )

    async def observation(self, observation_id: UUID) -> InventoryObservation | None:
        return await self.session.get(InventoryObservation, observation_id)

    async def photo_by_client_id(
        self, client_id: UUID
    ) -> InventoryObservationPhoto | None:
        return (
            await self.session.scalars(
                select(InventoryObservationPhoto).where(
                    InventoryObservationPhoto.client_id == client_id
                )
            )
        ).one_or_none()

    async def photo(self, photo_id: UUID) -> InventoryObservationPhoto | None:
        return await self.session.get(InventoryObservationPhoto, photo_id)

    async def photos(self, observation_id: UUID) -> list[InventoryObservationPhoto]:
        return list(
            await self.session.scalars(
                select(InventoryObservationPhoto)
                .where(InventoryObservationPhoto.observation_id == observation_id)
                .order_by(InventoryObservationPhoto.created_at)
            )
        )

    async def photo_counts(self, inventory_id: UUID) -> dict[UUID, int]:
        rows = (
            await self.session.execute(
                select(
                    InventoryObservationPhoto.observation_id,
                    func.count(InventoryObservationPhoto.id),
                )
                .join(
                    InventoryObservation,
                    InventoryObservation.id == InventoryObservationPhoto.observation_id,
                )
                .where(InventoryObservation.inventory_id == inventory_id)
                .group_by(InventoryObservationPhoto.observation_id)
            )
        ).all()
        return {row[0]: int(row[1]) for row in rows}

    async def discrepancies(self, inventory_id: UUID) -> list[InventoryDiscrepancy]:
        return list(
            await self.session.scalars(
                select(InventoryDiscrepancy)
                .where(InventoryDiscrepancy.inventory_id == inventory_id)
                .order_by(InventoryDiscrepancy.code, InventoryDiscrepancy.created_at)
            )
        )

    async def clear_discrepancies(self, inventory_id: UUID) -> None:
        await self.session.execute(
            delete(InventoryDiscrepancy).where(
                InventoryDiscrepancy.inventory_id == inventory_id
            )
        )

    async def progress(self, inventory_id: UUID) -> tuple[int, int, int]:
        total = await self.session.scalar(
            select(func.count())
            .select_from(InventorySnapshot)
            .where(InventorySnapshot.inventory_id == inventory_id)
        )
        found = await self.session.scalar(
            select(func.count(func.distinct(InventoryObservation.asset_id))).where(
                InventoryObservation.inventory_id == inventory_id,
                InventoryObservation.snapshot_id.is_not(None),
                InventoryObservation.excluded.is_(False),
            )
        )
        problems = await self.session.scalar(
            select(func.count(func.distinct(InventoryDiscrepancy.asset_id))).where(
                InventoryDiscrepancy.inventory_id == inventory_id
            )
        )
        return total or 0, found or 0, problems or 0

    async def report(
        self, inventory_id: UUID, format_name: str, result_version: int
    ) -> InventoryReport | None:
        return (
            await self.session.scalars(
                select(InventoryReport).where(
                    InventoryReport.inventory_id == inventory_id,
                    InventoryReport.format == format_name,
                    InventoryReport.result_version == result_version,
                )
            )
        ).one_or_none()

    async def dashboard_counts(
        self,
        principal: Principal,
        date_from: date | None = None,
        date_to: date | None = None,
        department_id: UUID | None = None,
        location_id: UUID | None = None,
        status: str | None = None,
        inventory_id: UUID | None = None,
    ) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
        filters = self.dashboard_filters(
            principal,
            date_from,
            date_to,
            department_id,
            location_id,
            status,
            inventory_id,
        )
        status_rows = (
            await self.session.execute(
                select(Inventory.status, func.count())
                .where(*filters)
                .group_by(Inventory.status)
            )
        ).all()
        code_rows = (
            await self.session.execute(
                select(InventoryDiscrepancy.code, func.count())
                .join(Inventory, Inventory.id == InventoryDiscrepancy.inventory_id)
                .where(*filters)
                .group_by(InventoryDiscrepancy.code)
            )
        ).all()
        statuses = [(str(row[0]), int(row[1])) for row in status_rows]
        codes = [(str(row[0]), int(row[1])) for row in code_rows]
        return statuses, codes

    def dashboard_filters(
        self,
        principal: Principal,
        date_from: date | None,
        date_to: date | None,
        department_id: UUID | None,
        location_id: UUID | None,
        status: str | None,
        inventory_id: UUID | None,
    ) -> list[ColumnElement[bool]]:
        filters = [self.access_clause(principal)]
        if date_from:
            filters.append(Inventory.ends_on >= date_from)
        if date_to:
            filters.append(Inventory.starts_on <= date_to)
        if department_id:
            filters.append(
                Inventory.id.in_(
                    select(InventoryDepartment.inventory_id).where(
                        InventoryDepartment.department_id == department_id
                    )
                )
            )
        if location_id:
            filters.append(
                Inventory.id.in_(
                    select(InventoryLocation.inventory_id).where(
                        InventoryLocation.location_id == location_id
                    )
                )
            )
        if status:
            filters.append(Inventory.status == status)
        if inventory_id:
            filters.append(Inventory.id == inventory_id)
        return filters

    async def report_rows(
        self, inventory_id: UUID
    ) -> tuple[list[InventorySnapshot], list[InventoryDiscrepancy]]:
        return await self.snapshots(inventory_id), await self.discrepancies(
            inventory_id
        )
