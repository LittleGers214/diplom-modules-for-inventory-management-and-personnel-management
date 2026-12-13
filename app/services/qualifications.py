from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.db.base import utcnow
from app.db.models.directory import Employee
from app.db.models.qualifications import Qualification
from app.repositories.directory import DirectoryRepository
from app.repositories.qualifications import QualificationRepository
from app.schemas.qualifications import (
    QualificationCreate,
    QualificationResponse,
    QualificationState,
)
from app.services.audit import record
from app.services.directory import DirectoryService


def qualification_status(
    ends_at: datetime | None, renewal_days: int, warning_days: int, now: datetime
) -> tuple[str, datetime | None]:
    if ends_at is None or ends_at > now:
        return "missing", None
    deadline = ends_at + timedelta(days=renewal_days)
    if now >= deadline:
        return "expired", deadline
    if deadline <= now + timedelta(days=warning_days):
        return "renewal_due", deadline
    return "confirmed", deadline


class QualificationService:
    def __init__(
        self, session: AsyncSession, principal: Principal, trace_id: str
    ) -> None:
        self.session = session
        self.principal = principal
        self.trace_id = trace_id
        self.repo = QualificationRepository(session)
        self.directory = DirectoryService(session, principal, trace_id)

    def departments(self) -> list[UUID] | None:
        if self.principal.scope == "organization":
            return None
        if self.principal.scope == "departments":
            return list(self.principal.departments)
        return (
            [self.principal.own_department_id]
            if self.principal.own_department_id
            else []
        )

    def authorize_department(self, department_id: UUID) -> None:
        departments = self.departments()
        if self.principal.scope == "own" or (
            departments is not None and department_id not in departments
        ):
            raise DomainError(
                "forbidden", "Нет права изменять квалификации этого подразделения", 403
            )

    async def view(self, row: Qualification) -> QualificationResponse:
        return QualificationResponse(
            **{
                column.key: getattr(row, column.key)
                for column in row.__table__.columns
                if column.key not in {"created_at", "updated_at"}
            },
            prerequisite_ids=[p.id for p in await self.repo.prerequisites(row.id)],
        )

    async def list_rules(
        self, page: int, page_size: int
    ) -> tuple[list[QualificationResponse], int]:
        self.principal.require("readiness.read")
        rows, total = await self.repo.rules(
            self.departments(), (page - 1) * page_size, page_size
        )
        return [await self.view(row) for row in rows], total

    async def create(self, data: QualificationCreate) -> QualificationResponse:
        self.principal.require("readiness.manage")
        self.authorize_department(data.department_id)
        await DirectoryRepository(self.session).lock_changes()
        if not await self.repo.references_active(
            data.department_id, data.event_type_id, data.admission_type_id
        ):
            raise DomainError(
                "invalid_reference", "Выберите действующие справочники", 422
            )
        _, total = await self.repo.rules([data.department_id])
        if total >= 100:
            raise DomainError(
                "qualification_limit",
                "В подразделении допускается до 100 действующих квалификаций",
                409,
            )
        for prerequisite_id in data.prerequisite_ids:
            prerequisite = await self.repo.get(prerequisite_id)
            if (
                prerequisite is None
                or not prerequisite.is_active
                or prerequisite.department_id != data.department_id
            ):
                raise DomainError(
                    "invalid_reference",
                    "Предыдущая квалификация должна быть из того же подразделения",
                    422,
                )
        # Immutable rules only reference older rules, so cycles cannot form.
        row = await self.repo.add(
            data.model_dump(exclude={"prerequisite_ids"}), data.prerequisite_ids
        )
        record(
            self.session,
            actor=self.principal.user_id,
            action="qualification.created",
            trace_id=self.trace_id,
            object_type="qualification",
            object_id=row.id,
        )
        return await self.view(row)

    async def archive(self, record_id: UUID, version: int) -> QualificationResponse:
        self.principal.require("readiness.manage")
        await DirectoryRepository(self.session).lock_changes()
        row = await self.repo.get(record_id)
        if row is None:
            raise DomainError("not_found", "Квалификация не найдена", 404)
        self.authorize_department(row.department_id)
        if row.version != version:
            raise DomainError("version_conflict", "Квалификация уже изменена", 409)
        if await self.repo.has_dependents(row.id):
            raise DomainError(
                "qualification_in_use",
                "Квалификация необходима для других действующих квалификаций",
                409,
            )
        row.is_active = False
        row.version += 1
        record(
            self.session,
            actor=self.principal.user_id,
            action="qualification.archived",
            trace_id=self.trace_id,
            object_type="qualification",
            object_id=row.id,
        )
        return await self.view(row)

    async def passport(self, employee_id: UUID) -> list[QualificationState]:
        self.principal.require("readiness.read")
        employee = await self.directory.get(Employee, employee_id)
        assert isinstance(employee, Employee)
        if not employee.is_active:
            return []
        rules, _ = await self.repo.rules([employee.department_id])
        now = utcnow()
        states: dict[UUID, QualificationState] = {}
        for rule in rules:
            evidence = await self.repo.evidence(employee_id, rule, now)
            attained = evidence[1].ends_at if evidence else None
            status, deadline = qualification_status(
                attained, rule.renewal_days, rule.warning_days, now
            )
            explanation = {
                "missing": "Нет успешного завершённого обучения по этому правилу.",
                "confirmed": "Подтверждено успешным завершённым обучением.",
                "renewal_due": "Приближается срок повторного обучения.",
                "expired": "Срок переобучения наступил. Обновите квалификацию.",
            }[status]
            states[rule.id] = QualificationState.model_validate(
                dict(
                    id=rule.id,
                    name=rule.name,
                    description=rule.description,
                    status=status,
                    explanation=explanation,
                    renewal_days=rule.renewal_days,
                    warning_days=rule.warning_days,
                    attained_at=attained,
                    renew_by=deadline,
                    source_result_id=evidence[0].id if evidence else None,
                    source_event_title=evidence[1].title if evidence else None,
                )
            )
        for rule in rules:
            state = states[rule.id]
            prerequisites = await self.repo.prerequisites(rule.id)
            state.missing_prerequisites = [
                p.name
                for p in prerequisites
                if p.id not in states
                or states[p.id].status not in {"confirmed", "renewal_due"}
            ]
            if state.status == "confirmed" or state.missing_prerequisites:
                continue
            course = await self.repo.course(employee, rule, now)
            if course:
                event, enrolled = course
                state.recommended_event_id = event.id
                state.recommended_event_title = event.title
                state.recommended_event_starts_at = event.starts_at
                state.enrolled = enrolled
                state.meets_deadline = (
                    event.ends_at <= state.renew_by if state.renew_by else None
                )
        return list(states.values())
