from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models.directory import AdmissionType, Department, Employee
from app.db.models.events import (
    Enrollment,
    Event,
    EventDepartment,
    EventResult,
    EventType,
)
from app.db.models.qualifications import Qualification, QualificationPrerequisite


class QualificationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def rules(
        self, departments: list[UUID] | None, offset: int = 0, limit: int = 100
    ) -> tuple[list[Qualification], int]:
        query = select(Qualification).where(Qualification.is_active.is_(True))
        if departments is not None:
            query = query.where(Qualification.department_id.in_(departments))
        total = (
            await self.session.scalar(
                select(func.count()).select_from(query.subquery())
            )
            or 0
        )
        rows = await self.session.scalars(
            query.order_by(Qualification.name, Qualification.id)
            .offset(offset)
            .limit(limit)
        )
        return list(rows), total

    async def get(self, record_id: UUID) -> Qualification | None:
        return await self.session.get(Qualification, record_id)

    async def prerequisites(self, record_id: UUID) -> list[Qualification]:
        return list(
            await self.session.scalars(
                select(Qualification)
                .join(
                    QualificationPrerequisite,
                    QualificationPrerequisite.prerequisite_id == Qualification.id,
                )
                .where(QualificationPrerequisite.qualification_id == record_id)
                .order_by(Qualification.name)
            )
        )

    async def add(
        self, values: dict[str, object], prerequisites: list[UUID]
    ) -> Qualification:
        row = Qualification(**values)
        self.session.add(row)
        await self.session.flush()
        self.session.add_all(
            QualificationPrerequisite(qualification_id=row.id, prerequisite_id=value)
            for value in prerequisites
        )
        await self.session.flush()
        return row

    async def has_dependents(self, record_id: UUID) -> bool:
        return bool(
            await self.session.scalar(
                select(QualificationPrerequisite.qualification_id)
                .join(
                    Qualification,
                    Qualification.id == QualificationPrerequisite.qualification_id,
                )
                .where(
                    QualificationPrerequisite.prerequisite_id == record_id,
                    Qualification.is_active.is_(True),
                )
                .limit(1)
            )
        )

    async def evidence(
        self, employee_id: UUID, rule: Qualification, instant: datetime
    ) -> tuple[EventResult, Event] | None:
        result = await self.session.execute(
            select(EventResult, Event)
            .join(Enrollment, Enrollment.id == EventResult.enrollment_id)
            .join(Event, Event.id == Enrollment.event_id)
            .where(
                Enrollment.employee_id == employee_id,
                Enrollment.status == "attended",
                EventResult.outcome == "passed",
                EventResult.is_active.is_(True),
                Event.status == "completed",
                Event.is_active.is_(True),
                Event.event_type_id == rule.event_type_id,
                Event.admission_type_id == rule.admission_type_id,
                Event.ends_at <= instant,
                EventResult.result_date <= instant.date(),
            )
            .order_by(Event.ends_at.desc(), EventResult.id)
            .limit(1)
        )
        row = result.tuples().one_or_none()
        return (row[0], row[1]) if row else None

    async def course(
        self, employee: Employee, rule: Qualification, instant: datetime
    ) -> tuple[Event, bool] | None:
        other_event = aliased(Event)
        own = (
            select(Enrollment.id)
            .where(
                Enrollment.event_id == Event.id,
                Enrollment.employee_id == employee.id,
                Enrollment.status == "enrolled",
            )
            .exists()
        )
        count = (
            select(func.count(Enrollment.id))
            .where(Enrollment.event_id == Event.id, Enrollment.status == "enrolled")
            .correlate(Event)
            .scalar_subquery()
        )
        overlap = (
            select(Enrollment.id)
            .join(other_event, other_event.id == Enrollment.event_id)
            .where(
                Enrollment.employee_id == employee.id,
                Enrollment.status == "enrolled",
                other_event.status == "published",
                other_event.id != Event.id,
                other_event.starts_at < Event.ends_at,
                other_event.ends_at > Event.starts_at,
            )
            .correlate(Event)
            .exists()
        )
        available = (
            (Event.enrollment_opens_at <= instant)
            & (Event.enrollment_closes_at > instant)
            & (count < Event.capacity)
            & ~overlap
        )
        rows = await self.session.execute(
            select(Event, own)
            .join(EventDepartment)
            .where(
                EventDepartment.department_id == employee.department_id,
                Event.is_active.is_(True),
                Event.status == "published",
                Event.starts_at > instant,
                Event.event_type_id == rule.event_type_id,
                Event.admission_type_id == rule.admission_type_id,
                own | available,
            )
            .order_by(own.desc(), Event.ends_at, Event.id)
            .limit(1)
        )
        row = rows.one_or_none()
        return (row[0], bool(row[1])) if row else None

    async def references_active(
        self, department_id: UUID, event_type_id: UUID, admission_type_id: UUID
    ) -> bool:
        department = await self.session.get(Department, department_id)
        event_type = await self.session.get(EventType, event_type_id)
        admission = await self.session.get(AdmissionType, admission_type_id)
        return bool(
            department
            and department.is_active
            and event_type
            and event_type.is_active
            and admission
            and admission.is_active
        )
