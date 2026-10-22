from datetime import datetime
from uuid import UUID

from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal, permissions
from app.db.models.directory import Employee
from app.db.models.events import (
    Admission,
    Enrollment,
    Event,
    EventDepartment,
    EventResult,
    EventType,
)


class EventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def flush(self) -> None:
        await self.session.flush()

    async def event_type(self, record_id: UUID) -> EventType | None:
        return await self.session.get(EventType, record_id)

    async def list_types(self) -> list[EventType]:
        return list(
            await self.session.scalars(
                select(EventType)
                .where(EventType.is_active.is_(True))
                .order_by(EventType.name)
            )
        )

    async def event(self, event_id: UUID, *, lock: bool = False) -> Event | None:
        statement = select(Event).where(Event.id == event_id)
        if lock:
            statement = statement.with_for_update()
        return (await self.session.scalars(statement)).one_or_none()

    async def event_departments(self, event_id: UUID) -> list[UUID]:
        return list(
            await self.session.scalars(
                select(EventDepartment.department_id).where(
                    EventDepartment.event_id == event_id
                )
            )
        )

    async def replace_departments(
        self, event_id: UUID, department_ids: list[UUID]
    ) -> None:
        self.session.add_all(
            EventDepartment(event_id=event_id, department_id=item)
            for item in set(department_ids)
        )
        await self.flush()

    async def count_enrolled(self, event_id: UUID) -> int:
        return (
            await self.session.scalar(
                select(func.count(Enrollment.id)).where(
                    Enrollment.event_id == event_id,
                    Enrollment.status == "enrolled",
                )
            )
            or 0
        )

    async def list_events(
        self,
        principal: Principal,
        page: int,
        page_size: int,
        status: str | None,
        starts_from: datetime | None,
        starts_to: datetime | None,
        mine: bool = False,
    ) -> tuple[list[Event], int]:
        statement = select(Event).distinct()
        if principal.scope != "organization":
            departments = (
                principal.departments
                if principal.scope == "departments"
                else frozenset(
                    [principal.own_department_id] if principal.own_department_id else []
                )
            )
            statement = statement.join(EventDepartment).where(
                EventDepartment.department_id.in_(departments)
            )
        if "events.manage" not in permissions(principal.roles):
            statement = statement.where(Event.status == "published")
        elif status:
            statement = statement.where(Event.status == status)
        if starts_from:
            statement = statement.where(Event.ends_at > starts_from)
        if starts_to:
            statement = statement.where(Event.starts_at < starts_to)
        if mine:
            if principal.employee_id is None:
                statement = statement.where(false())
            else:
                statement = statement.join(Enrollment).where(
                    Enrollment.employee_id == principal.employee_id,
                    Enrollment.status.in_(("enrolled", "attended", "absent")),
                )
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = await self.session.scalars(
            statement.order_by(Event.starts_at, Event.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(rows), total or 0

    async def employee(self, employee_id: UUID) -> Employee | None:
        return await self.session.get(Employee, employee_id)

    async def enrollment(
        self, event_id: UUID, employee_id: UUID, *, lock: bool = False
    ) -> Enrollment | None:
        statement = select(Enrollment).where(
            Enrollment.event_id == event_id, Enrollment.employee_id == employee_id
        )
        if lock:
            statement = statement.with_for_update()
        return (await self.session.scalars(statement)).one_or_none()

    async def enrollment_by_id(
        self, event_id: UUID, enrollment_id: UUID
    ) -> Enrollment | None:
        return (
            await self.session.scalars(
                select(Enrollment).where(
                    Enrollment.event_id == event_id, Enrollment.id == enrollment_id
                )
            )
        ).one_or_none()

    async def list_enrollments(self, event_id: UUID) -> list[Enrollment]:
        return list(
            await self.session.scalars(
                select(Enrollment)
                .where(Enrollment.event_id == event_id)
                .order_by(Enrollment.created_at)
            )
        )

    async def has_overlap(self, employee_id: UUID, event: Event) -> bool:
        return bool(
            await self.session.scalar(
                select(Enrollment.id)
                .join(Event, Event.id == Enrollment.event_id)
                .where(
                    Enrollment.employee_id == employee_id,
                    Enrollment.status == "enrolled",
                    Event.status == "published",
                    Event.id != event.id,
                    Event.starts_at < event.ends_at,
                    Event.ends_at > event.starts_at,
                )
                .limit(1)
            )
        )

    async def result(self, enrollment_id: UUID) -> EventResult | None:
        return (
            await self.session.scalars(
                select(EventResult).where(EventResult.enrollment_id == enrollment_id)
            )
        ).one_or_none()

    async def list_results(self, event_id: UUID) -> list[EventResult]:
        return list(
            await self.session.scalars(
                select(EventResult)
                .join(Enrollment, Enrollment.id == EventResult.enrollment_id)
                .where(Enrollment.event_id == event_id)
                .order_by(EventResult.created_at)
            )
        )

    async def list_admissions(
        self, principal: Principal, employee_id: UUID | None
    ) -> list[Admission]:
        statement = select(Admission).join(Employee)
        if principal.scope == "own":
            statement = statement.where(Admission.employee_id == principal.employee_id)
        elif principal.scope == "departments":
            statement = statement.where(
                Employee.department_id.in_(principal.departments)
            )
        if employee_id:
            statement = statement.where(Admission.employee_id == employee_id)
        return list(
            await self.session.scalars(statement.order_by(Admission.valid_until))
        )

    async def admission(
        self, admission_id: UUID, *, lock: bool = False
    ) -> Admission | None:
        statement = select(Admission).where(Admission.id == admission_id)
        if lock:
            statement = statement.with_for_update()
        return (await self.session.scalars(statement)).one_or_none()

    async def has_valid_admissions(
        self, employee_id: UUID, required: list[UUID], instant: datetime
    ) -> bool:
        if not required:
            return True
        found = set(
            await self.session.scalars(
                select(Admission.admission_type_id).where(
                    Admission.employee_id == employee_id,
                    Admission.admission_type_id.in_(required),
                    Admission.valid_from <= instant,
                    Admission.valid_until > instant,
                    Admission.revoked_at.is_(None),
                )
            )
        )
        return found == set(required)
