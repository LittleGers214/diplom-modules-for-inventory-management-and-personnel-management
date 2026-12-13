from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.directory import AdmissionType, Department
from app.db.models.events import Admission, Enrollment, Event, EventResult


class EmployeeProfileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def department_name(self, department_id: UUID) -> str:
        return str(
            await self.session.scalar(
                select(Department.name).where(Department.id == department_id)
            )
            or "—"
        )

    async def training(
        self, employee_id: UUID
    ) -> list[tuple[Enrollment, Event, EventResult | None]]:
        rows = await self.session.execute(
            select(Enrollment, Event, EventResult)
            .join(Event, Event.id == Enrollment.event_id)
            .outerjoin(EventResult, EventResult.enrollment_id == Enrollment.id)
            .where(Enrollment.employee_id == employee_id)
            .order_by(Event.starts_at.desc(), Enrollment.id)
            .limit(100)
        )
        return list(rows.tuples().all())

    async def admissions(self, employee_id: UUID) -> list[tuple[Admission, str]]:
        rows = await self.session.execute(
            select(Admission, AdmissionType.name)
            .join(AdmissionType, AdmissionType.id == Admission.admission_type_id)
            .where(Admission.employee_id == employee_id)
            .order_by(Admission.valid_from.desc(), Admission.id)
            .limit(100)
        )
        return list(rows.tuples().all())

    async def events(self, ids: set[UUID]) -> list[Event]:
        if not ids:
            return []
        return list(
            await self.session.scalars(
                select(Event)
                .where(Event.id.in_(ids))
                .order_by(Event.starts_at, Event.id)
            )
        )
