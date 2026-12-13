from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.assets import Asset
from app.db.models.directory import AdmissionType, AssetCategory, Employee
from app.db.models.events import Admission, Enrollment, Event, EventDepartment
from app.db.models.readiness import (
    EmployeeReadinessProfile,
    ReadinessProfile,
    ReadinessProfileAdmission,
    ReadinessProfileAssetCategory,
)


class ReadinessRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def profile(self, profile_id: UUID) -> ReadinessProfile | None:
        return await self.session.get(ReadinessProfile, profile_id)

    async def profiles(self) -> list[ReadinessProfile]:
        return list(
            await self.session.scalars(
                select(ReadinessProfile)
                .where(ReadinessProfile.is_active.is_(True))
                .order_by(ReadinessProfile.name)
            )
        )

    async def requirements(self, profile_id: UUID) -> tuple[list[UUID], list[UUID]]:
        admissions = list(
            await self.session.scalars(
                select(ReadinessProfileAdmission.admission_type_id).where(
                    ReadinessProfileAdmission.profile_id == profile_id
                )
            )
        )
        categories = list(
            await self.session.scalars(
                select(ReadinessProfileAssetCategory.category_id).where(
                    ReadinessProfileAssetCategory.profile_id == profile_id
                )
            )
        )
        return admissions, categories

    async def replace_requirements(
        self, profile_id: UUID, admissions: list[UUID], categories: list[UUID]
    ) -> None:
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
        self.session.add_all(
            ReadinessProfileAdmission(profile_id=profile_id, admission_type_id=item)
            for item in set(admissions)
        )
        self.session.add_all(
            ReadinessProfileAssetCategory(profile_id=profile_id, category_id=item)
            for item in set(categories)
        )

    async def assignments(
        self, employee_id: UUID | None = None
    ) -> list[EmployeeReadinessProfile]:
        statement = select(EmployeeReadinessProfile).where(
            EmployeeReadinessProfile.is_active.is_(True)
        )
        if employee_id:
            statement = statement.where(
                EmployeeReadinessProfile.employee_id == employee_id
            )
        return list(
            await self.session.scalars(
                statement.order_by(EmployeeReadinessProfile.created_at)
            )
        )

    async def employee(self, employee_id: UUID) -> Employee | None:
        return await self.session.get(Employee, employee_id)

    async def names(
        self, admission_ids: list[UUID], category_ids: list[UUID]
    ) -> tuple[dict[UUID, str], dict[UUID, str]]:
        admissions: dict[UUID, str] = {}
        if admission_ids:
            rows = (
                await self.session.execute(
                    select(AdmissionType.id, AdmissionType.name).where(
                        AdmissionType.id.in_(admission_ids)
                    )
                )
            ).all()
            admissions = {row[0]: row[1] for row in rows}
        categories: dict[UUID, str] = {}
        if category_ids:
            rows = (
                await self.session.execute(
                    select(AssetCategory.id, AssetCategory.name).where(
                        AssetCategory.id.in_(category_ids)
                    )
                )
            ).all()
            categories = {row[0]: row[1] for row in rows}
        return admissions, categories

    async def valid_admissions(
        self, employee_id: UUID, instant: datetime
    ) -> list[Admission]:
        return list(
            await self.session.scalars(
                select(Admission).where(
                    Admission.employee_id == employee_id,
                    Admission.valid_from <= instant,
                    Admission.valid_until > instant,
                    Admission.revoked_at.is_(None),
                    Admission.is_active.is_(True),
                )
            )
        )

    async def asset_for(self, employee: Employee, category_id: UUID) -> Asset | None:
        return (
            await self.session.scalars(
                select(Asset)
                .where(
                    Asset.category_id == category_id,
                    Asset.is_active.is_(True),
                    Asset.status.in_(("stored", "in_use")),
                    or_(
                        Asset.user_employee_id == employee.id,
                        (Asset.status == "stored")
                        & (Asset.department_id == employee.department_id),
                    ),
                )
                .order_by(Asset.user_employee_id.desc().nullslast(), Asset.created_at)
                .limit(1)
            )
        ).one_or_none()

    async def recommended_event(
        self, employee: Employee, admission_type_id: UUID, instant: datetime
    ) -> Event | None:
        enrolled = select(Enrollment.event_id).where(
            Enrollment.employee_id == employee.id, Enrollment.status == "enrolled"
        )
        statement = (
            select(Event)
            .join(EventDepartment)
            .where(
                Event.status == "published",
                Event.admission_type_id == admission_type_id,
                EventDepartment.department_id == employee.department_id,
                Event.enrollment_opens_at <= instant,
                Event.enrollment_closes_at > instant,
                Event.ends_at > instant,
                ~Event.id.in_(enrolled),
            )
            .order_by(Event.ends_at)
        )
        for event in await self.session.scalars(statement):
            count = (
                await self.session.scalar(
                    select(func.count(Enrollment.id)).where(
                        Enrollment.event_id == event.id, Enrollment.status == "enrolled"
                    )
                )
                or 0
            )
            overlap = await self.session.scalar(
                select(Enrollment.id)
                .join(Event, Event.id == Enrollment.event_id)
                .where(
                    Enrollment.employee_id == employee.id,
                    Enrollment.status == "enrolled",
                    Event.status == "published",
                    Event.starts_at < event.ends_at,
                    Event.ends_at > event.starts_at,
                )
                .limit(1)
            )
            if count < event.capacity and overlap is None:
                return event
        return None

    async def planned_event(
        self, employee_id: UUID, admission_type_id: UUID, instant: datetime
    ) -> Event | None:
        return (
            await self.session.scalars(
                select(Event)
                .join(Enrollment, Enrollment.event_id == Event.id)
                .where(
                    Enrollment.employee_id == employee_id,
                    Enrollment.status == "enrolled",
                    Event.status == "published",
                    Event.admission_type_id == admission_type_id,
                    Event.ends_at > instant,
                )
                .order_by(Event.ends_at)
                .limit(1)
            )
        ).one_or_none()
