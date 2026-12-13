from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal, RoleName
from app.db.base import utcnow
from app.db.models.directory import AdmissionType, Department, Employee
from app.repositories.profile_examples import ProfileExamplesRepository
from app.schemas.directory import AdmissionTypeCreate, DepartmentCreate, EmployeeCreate
from app.schemas.events import EventCreate, ResultCreate
from app.schemas.readiness import ReadinessProfileCreate
from app.services.directory import DirectoryService
from app.services.events import EventService
from app.services.readiness import ReadinessService


async def create_profile_examples(
    session: AsyncSession,
    principal: Principal,
    trace_id: str,
) -> dict[str, UUID]:
    if RoleName.ADMIN not in principal.roles or principal.scope != "organization":
        raise DomainError("forbidden", "Примеры создаёт администратор", 403)
    principal.require("events.manage")
    directory = DirectoryService(session, principal, trace_id)
    await directory.repo.lock_changes()
    repo = ProfileExamplesRepository(session)
    existing_department = await repo.find(Department, code="DEMO-ADMISSION-PROFILES")
    existing_anton = await repo.find(Employee, personnel_number="DEMO-ADMISSION-ANTON")
    existing_maria = await repo.find(Employee, personnel_number="DEMO-ADMISSION-MARIA")
    if existing_department or existing_anton or existing_maria:
        if (
            existing_department
            and existing_anton
            and existing_maria
            and existing_anton.department_id
            == existing_maria.department_id
            == existing_department.id
        ):
            return {
                "anton": existing_anton.id,
                "maria": existing_maria.id,
                "department": existing_department.id,
            }
        raise DomainError(
            "example_conflict",
            "Неполный набор примеров: требуется проверка администратором",
            409,
        )
    department = await directory.create(
        Department,
        DepartmentCreate(
            code="DEMO-ADMISSION-PROFILES",
            name="Учебный цех — пример",
        ),
    )
    anton = await directory.create(
        Employee,
        EmployeeCreate(
            personnel_number="DEMO-ADMISSION-ANTON",
            full_name="Антон Соколов",
            position="Техник учебного цеха",
            department_id=department.id,
            portrait_key="portrait_01",
        ),
    )
    maria = await directory.create(
        Employee,
        EmployeeCreate(
            personnel_number="DEMO-ADMISSION-MARIA",
            full_name="Мария Орлова",
            position="Техник учебного цеха",
            department_id=department.id,
            portrait_key="portrait_02",
        ),
    )
    admission = await directory.create(
        AdmissionType,
        AdmissionTypeCreate(
            name="Допуск к работе в учебном цехе — пример анкет",
            description=(
                "Учебный пример: успешное обучение даёт допуск сроком на один год."
            ),
            basis_number="УЧ-01 (учебный пример)",
            basis_date=utcnow().date().isoformat(),
            basis_issuer="Учебный цех — пример",
        ),
    )
    readiness = ReadinessService(session, principal, trace_id)
    profile = await readiness.create_profile(
        ReadinessProfileCreate(
            name="Работа в учебном цехе — пример анкет",
            department_id=department.id,
            description=(
                "Пройти обучение и получить обязательный допуск. "
                "Требований к оборудованию нет."
            ),
            admission_type_ids=[admission.id],
            asset_category_ids=[],
        )
    )
    await readiness.assign(profile.id, [anton.id, maria.id])
    events = EventService(session, principal, trace_id)
    event_type = await events.create_type(
        "Обучение — пример анкет", "Два этапа получения допуска"
    )
    now = utcnow()
    past_start = now - timedelta(days=2)
    past = await events.create_event(
        EventCreate(
            title="Обучение Марии Орловой — пример анкет",
            event_type_id=event_type.id,
            description=(
                "Завершённый учебный пример. Результат автоматически формирует допуск."
            ),
            starts_at=past_start,
            ends_at=past_start + timedelta(hours=2),
            venue="Учебный кабинет",
            capacity=10,
            department_ids=[department.id],
            enrollment_opens_at=past_start - timedelta(days=2),
            enrollment_closes_at=past_start - timedelta(hours=1),
            admission_type_id=admission.id,
            admission_validity_days=365,
        )
    )
    await events.transition(past.id, "publish")
    # Replay the historical enrollment at its actual enrollment window;
    # result issuance still uses the normal service and today's clock.
    historical = EventService(
        session, principal, trace_id, clock=lambda: past_start - timedelta(days=1)
    )
    await historical.enroll(past.id, maria.id)
    await events.record_result(
        past.id,
        ResultCreate(
            employee_id=maria.id,
            outcome="passed",
            result_date=past_start.date(),
            score=Decimal(95),
            comment=(
                "Учебный пример: программа освоена, проверка знаний пройдена успешно."
            ),
        ),
    )
    await events.transition(past.id, "complete")
    upcoming = await events.create_event(
        EventCreate(
            title="Обучение для получения допуска — пример анкет",
            event_type_id=event_type.id,
            description=(
                "Доступно Антону Соколову. Запись выполняется координатором "
                "в карточке сотрудника."
            ),
            starts_at=now + timedelta(days=7),
            ends_at=now + timedelta(days=7, hours=2),
            venue="Учебный кабинет",
            capacity=10,
            department_ids=[department.id],
            enrollment_opens_at=now - timedelta(days=1),
            enrollment_closes_at=now + timedelta(days=6),
            admission_type_id=admission.id,
            admission_validity_days=365,
        )
    )
    await events.transition(upcoming.id, "publish")
    return {"anton": anton.id, "maria": maria.id, "department": department.id}
