from collections.abc import Callable
from datetime import datetime, time, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal, permissions
from app.db.base import utcnow
from app.db.models.directory import AdmissionType, Department
from app.db.models.events import Admission, Enrollment, Event, EventResult, EventType
from app.repositories.events import EventRepository
from app.schemas.events import EventCreate, ResultCreate
from app.services.audit import record


class EventService:
    def __init__(
        self,
        session: AsyncSession,
        principal: Principal,
        trace_id: str,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.clock = clock
        self.session = session
        self.principal = principal
        self.trace = trace_id
        self.repo = EventRepository(session)

    def require_manager(self) -> None:
        self.principal.require("events.manage")

    async def event_view(self, event: Event) -> dict[str, object]:
        data = {
            column.key: getattr(event, column.key) for column in event.__table__.columns
        }
        data["department_ids"] = await self.repo.event_departments(event.id)
        data["enrolled_count"] = await self.repo.count_enrolled(event.id)
        return data

    async def create_type(self, name: str, description: str) -> EventType:
        self.require_manager()
        entity = EventType(name=name, description=description)
        self.session.add(entity)
        await self.repo.flush()
        self.audit("event_types.created", entity.id, {"name": name})
        return entity

    async def create_event(self, data: EventCreate) -> Event:
        self.require_manager()
        event_type = await self.repo.event_type(data.event_type_id)
        if event_type is None or not event_type.is_active:
            raise DomainError("invalid_reference", "Вид мероприятия недоступен", 409)
        if data.admission_type_id:
            admission_type = await self.session.get(
                AdmissionType, data.admission_type_id
            )
            if admission_type is None or not admission_type.is_active:
                raise DomainError("invalid_reference", "Тип допуска недоступен", 409)
        for department_id in set(data.department_ids):
            department = await self.session.get(Department, department_id)
            if department is None or not department.is_active:
                raise DomainError("invalid_reference", "Подразделение недоступно", 409)
            if (
                self.principal.scope == "departments"
                and department_id not in self.principal.departments
            ):
                raise DomainError("forbidden", "Подразделение вне области доступа", 403)
        values = data.model_dump(exclude={"department_ids"})
        event = Event(**values, organizer_id=self.principal.user_id, status="draft")
        self.session.add(event)
        await self.repo.flush()
        await self.repo.replace_departments(event.id, data.department_ids)
        self.audit(
            "events.created",
            event.id,
            {
                "title": event.title,
                "status": event.status,
                "starts_at": event.starts_at.isoformat(),
                "ends_at": event.ends_at.isoformat(),
                "department_ids": [str(item) for item in data.department_ids],
            },
        )
        return event

    async def get_event(self, event_id: UUID, *, lock: bool = False) -> Event:
        event = await self.repo.event(event_id, lock=lock)
        if event is None:
            raise DomainError("not_found", "Мероприятие не найдено", 404)
        departments = set(await self.repo.event_departments(event.id))
        if self.principal.scope == "own":
            allowed = self.principal.own_department_id in departments
        elif self.principal.scope == "departments":
            allowed = bool(departments & self.principal.departments)
        else:
            allowed = True
        if not allowed or (
            event.status != "published"
            and "events.manage" not in permissions(self.principal.roles)
        ):
            raise DomainError("not_found", "Мероприятие не найдено", 404)
        return event

    async def transition(
        self, event_id: UUID, action: str, reason: str | None = None
    ) -> Event:
        self.require_manager()
        event = await self.get_event(event_id, lock=True)
        now = self.clock()
        if action == "publish" and event.status == "draft":
            event.status = "published"
        elif action == "cancel" and event.status in ("draft", "published") and reason:
            event.status, event.cancellation_reason = "cancelled", reason
            for enrollment in await self.repo.list_enrollments(event.id):
                if enrollment.status == "enrolled":
                    enrollment.status = "cancelled"
                    enrollment.cancellation_reason = "Мероприятие отменено"
        elif action == "complete" and event.status == "published":
            if now < event.ends_at:
                raise DomainError(
                    "event_not_finished", "Мероприятие ещё не завершилось", 409
                )
            active = [
                item
                for item in await self.repo.list_enrollments(event.id)
                if item.status == "enrolled"
            ]
            for item in active:
                if await self.repo.result(item.id) is None:
                    raise DomainError(
                        "results_required", "Внесите результаты всех участников", 409
                    )
            event.status = "completed"
        else:
            raise DomainError("invalid_transition", "Переход состояния недоступен", 409)
        event.version += 1
        await self.repo.flush()
        self.audit(f"events.{action}", event.id, {"reason": reason or ""})
        return event

    async def enroll(self, event_id: UUID, employee_id: UUID | None) -> Enrollment:
        event = await self.get_event(event_id, lock=True)
        can_manage = "events.manage" in permissions(self.principal.roles)
        target = (
            employee_id if can_manage and employee_id else self.principal.employee_id
        )
        if target is None:
            raise DomainError(
                "employee_required", "Учётная запись не связана с сотрудником", 409
            )
        if not can_manage:
            self.principal.require("events.enroll")
        employee = await self.repo.employee(target)
        if employee is None or not employee.is_active:
            raise DomainError("invalid_reference", "Сотрудник недоступен", 409)
        if employee.department_id not in set(
            await self.repo.event_departments(event.id)
        ):
            raise DomainError(
                "event_unavailable", "Мероприятие недоступно подразделению", 403
            )
        now = self.clock()
        if (
            event.status != "published"
            or not event.enrollment_opens_at <= now < event.enrollment_closes_at
        ):
            raise DomainError("enrollment_closed", "Запись сейчас недоступна", 409)
        existing = await self.repo.enrollment(event.id, target, lock=True)
        if existing and existing.status != "cancelled":
            raise DomainError("already_enrolled", "Сотрудник уже записан", 409)
        if await self.repo.count_enrolled(event.id) >= event.capacity:
            raise DomainError("capacity_reached", "Свободных мест нет", 409)
        if await self.repo.has_overlap(target, event):
            raise DomainError(
                "schedule_conflict", "Время пересекается с другой записью", 409
            )
        if existing:
            existing.status = "enrolled"
            existing.is_active = True
            existing.cancellation_reason = None
            existing.enrolled_by = self.principal.user_id
            existing.version += 1
            enrollment = existing
        else:
            enrollment = Enrollment(
                event_id=event.id,
                employee_id=target,
                enrolled_by=self.principal.user_id,
            )
            self.session.add(enrollment)
        await self.repo.flush()
        self.audit(
            "enrollments.created",
            enrollment.id,
            {"event_id": str(event.id), "employee_id": str(target)},
        )
        return enrollment

    async def cancel_enrollment(
        self, event_id: UUID, enrollment_id: UUID, reason: str
    ) -> Enrollment:
        event = await self.get_event(event_id)
        enrollment = await self.repo.enrollment_by_id(event.id, enrollment_id)
        if enrollment is None:
            raise DomainError("not_found", "Запись не найдена", 404)
        can_manage = "events.manage" in permissions(self.principal.roles)
        if not can_manage and enrollment.employee_id != self.principal.employee_id:
            raise DomainError("forbidden", "Недостаточно полномочий", 403)
        if enrollment.status != "enrolled":
            raise DomainError("invalid_transition", "Запись уже завершена", 409)
        if not can_manage and self.clock() >= event.starts_at:
            raise DomainError(
                "cancellation_closed", "Срок самостоятельной отмены истёк", 409
            )
        enrollment.status = "cancelled"
        enrollment.cancellation_reason = reason
        enrollment.version += 1
        self.audit("enrollments.cancelled", enrollment.id, {"reason": reason})
        return enrollment

    async def record_result(self, event_id: UUID, data: ResultCreate) -> EventResult:
        self.require_manager()
        event = await self.get_event(event_id, lock=True)
        if event.status != "published" or self.clock() < event.ends_at:
            raise DomainError(
                "event_not_finished", "Результаты доступны после окончания", 409
            )
        enrollment = await self.repo.enrollment(event.id, data.employee_id, lock=True)
        if enrollment is None or enrollment.status != "enrolled":
            raise DomainError("not_found", "Активная запись участника не найдена", 404)
        if await self.repo.result(enrollment.id):
            raise DomainError("result_exists", "Результат уже внесён", 409)
        result = EventResult(
            enrollment_id=enrollment.id,
            recorded_by=self.principal.user_id,
            **data.model_dump(exclude={"employee_id"}),
        )
        enrollment.status = "attended" if data.outcome != "absent" else "absent"
        enrollment.version += 1
        self.session.add(result)
        await self.repo.flush()
        if (
            data.outcome == "passed"
            and event.admission_type_id
            and event.admission_validity_days
        ):
            valid_from = datetime.combine(
                data.result_date, time.min, tzinfo=event.starts_at.tzinfo
            )
            self.session.add(
                Admission(
                    employee_id=data.employee_id,
                    admission_type_id=event.admission_type_id,
                    source_result_id=result.id,
                    basis=f"Успешный результат мероприятия «{event.title}»",
                    valid_from=valid_from,
                    valid_until=valid_from
                    + timedelta(days=event.admission_validity_days),
                    issued_by=self.principal.user_id,
                )
            )
        self.audit(
            "event_results.created",
            result.id,
            {"outcome": data.outcome, "employee_id": str(data.employee_id)},
        )
        return result

    async def revoke_admission(self, admission_id: UUID, reason: str) -> Admission:
        self.principal.require("admissions.manage")
        admission = await self.repo.admission(admission_id, lock=True)
        if admission is None:
            raise DomainError("not_found", "Допуск не найден", 404)
        if admission.revoked_at:
            raise DomainError("already_revoked", "Допуск уже отозван", 409)
        admission.revoked_at = utcnow()
        admission.revoked_by = self.principal.user_id
        admission.revocation_reason = reason
        admission.version += 1
        self.audit("admissions.revoked", admission.id, {"reason": reason})
        return admission

    def audit(self, action: str, object_id: UUID, after: dict[str, object]) -> None:
        record(
            self.session,
            actor=self.principal.user_id,
            action=action,
            trace_id=self.trace,
            object_type=action.split(".")[0],
            object_id=object_id,
            after=after,
        )


def admission_status(admission: Admission, now: datetime) -> str:
    if admission.revoked_at:
        return "revoked"
    if now < admission.valid_from:
        return "scheduled"
    if now >= admission.valid_until:
        return "expired"
    return "active"
