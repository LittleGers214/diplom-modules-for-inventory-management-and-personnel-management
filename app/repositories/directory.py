from typing import cast
from uuid import UUID

from sqlalchemy import ColumnElement, false, func, or_, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.models.assets import Asset
from app.db.models.directory import (
    AdmissionType,
    AssetCategory,
    CategoryAdmissionRule,
    Department,
    Employee,
    Location,
)
from app.schemas.common import ListQuery

type DirectoryRecord = (
    Department
    | Location
    | Employee
    | AssetCategory
    | AdmissionType
    | CategoryAdmissionRule
)
type DirectoryModel = (
    type[Department]
    | type[Location]
    | type[Employee]
    | type[AssetCategory]
    | type[AdmissionType]
    | type[CategoryAdmissionRule]
)


def visibility(model: DirectoryModel, principal: Principal) -> ColumnElement[bool]:
    if principal.scope == "organization":
        return true()
    if model in (AssetCategory, AdmissionType, CategoryAdmissionRule):
        return true()
    if principal.scope == "departments":
        if model is Department:
            return Department.id.in_(principal.departments)
        if model is Employee:
            return Employee.department_id.in_(principal.departments)
        if model is Location:
            return Location.department_id.in_(principal.departments)
    if model is Employee:
        return (
            Employee.id == principal.employee_id if principal.employee_id else false()
        )
    if model is Department:
        return (
            Department.id == principal.own_department_id
            if principal.own_department_id
            else false()
        )
    if model is Location:
        return (
            Location.department_id == principal.own_department_id
            if principal.own_department_id
            else false()
        )
    return false()


class DirectoryRepository:
    """Persistence for the six directory resources sharing scope and list rules."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, entity: DirectoryRecord) -> None:
        self.session.add(entity)
        await self.session.flush()

    async def flush(self) -> None:
        await self.session.flush()

    async def lock_changes(self) -> None:
        # Serializes rare directory edits, including hierarchy and archive checks.
        await self.session.execute(text("SELECT pg_advisory_xact_lock(481901)"))

    async def get(
        self, model: DirectoryModel, record_id: UUID, principal: Principal | None = None
    ) -> DirectoryRecord | None:
        statement = select(model).where(model.id == record_id)
        if principal:
            statement = statement.where(visibility(model, principal))
        return cast(DirectoryRecord | None, await self.session.scalar(statement))

    async def list(
        self, model: DirectoryModel, principal: Principal, query: ListQuery
    ) -> tuple[list[DirectoryRecord], int]:
        statement = select(model).where(visibility(model, principal))
        if query.is_active is not None:
            statement = statement.where(model.is_active == query.is_active)
        if query.department_id:
            if model is Employee:
                statement = statement.where(
                    Employee.department_id == query.department_id
                )
            elif model is Location:
                statement = statement.where(
                    Location.department_id == query.department_id
                )
            elif model is Department:
                statement = statement.where(Department.id == query.department_id)
        if model is CategoryAdmissionRule:
            if query.category_id:
                statement = statement.where(
                    CategoryAdmissionRule.category_id == query.category_id
                )
            if query.admission_type_id:
                statement = statement.where(
                    CategoryAdmissionRule.admission_type_id == query.admission_type_id
                )
        if query.q:
            columns = [
                getattr(model, key)
                for key in (
                    "name",
                    "code",
                    "full_name",
                    "personnel_number",
                    "position",
                    "description",
                )
                if hasattr(model, key)
            ]
            if columns:
                statement = statement.where(
                    or_(*(c.icontains(query.q, autoescape=True) for c in columns))
                )
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        column = model.created_at
        if query.sort.lstrip("-") == "name":
            column = getattr(
                model, "name", getattr(model, "full_name", model.created_at)
            )
        statement = statement.order_by(
            column.desc() if query.sort.startswith("-") else column, model.id
        )
        rows = await self.session.scalars(
            statement.offset((query.page - 1) * query.page_size).limit(query.page_size)
        )
        return [cast(DirectoryRecord, row) for row in rows], total or 0

    async def active_dependents(self, record: DirectoryRecord) -> bool:
        asset_check = None
        if isinstance(record, Department):
            asset_check = Asset.department_id == record.id
        elif isinstance(record, Location):
            asset_check = Asset.location_id == record.id
        elif isinstance(record, Employee):
            asset_check = Asset.responsible_employee_id == record.id
        elif isinstance(record, AssetCategory):
            asset_check = Asset.category_id == record.id
        if asset_check is not None and await self.session.scalar(
            select(Asset.id).where(asset_check, Asset.is_active.is_(True)).limit(1)
        ):
            return True
        checks: list[ColumnElement[bool]] = []
        if isinstance(record, Department):
            checks = [
                Department.parent_id == record.id,
                Location.department_id == record.id,
                Employee.department_id == record.id,
            ]
            models: list[DirectoryModel] = [Department, Location, Employee]
        elif isinstance(record, AssetCategory):
            checks, models = (
                [CategoryAdmissionRule.category_id == record.id],
                [CategoryAdmissionRule],
            )
        elif isinstance(record, AdmissionType):
            checks, models = (
                [CategoryAdmissionRule.admission_type_id == record.id],
                [CategoryAdmissionRule],
            )
        else:
            return False
        for model, check in zip(models, checks, strict=True):
            if await self.session.scalar(
                select(model.id).where(check, model.is_active.is_(True)).limit(1)
            ):
                return True
        return False
