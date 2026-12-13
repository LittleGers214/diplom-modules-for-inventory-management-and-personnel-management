from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal, RoleName
from app.db.base import utcnow
from app.db.models.directory import AdmissionType, Department
from app.db.models.events import Event, EventType
from app.db.models.qualifications import Qualification
from app.repositories.directory import DirectoryRepository
from app.repositories.profile_examples import ProfileExamplesRepository
from app.schemas.directory import AdmissionTypeCreate
from app.schemas.events import EventCreate
from app.schemas.qualifications import QualificationCreate
from app.services.directory import DirectoryService
from app.services.events import EventService
from app.services.qualifications import QualificationService


async def create_qualification_examples(
    session: AsyncSession, principal: Principal, trace_id: str
) -> dict[str, UUID]:
    if RoleName.ADMIN not in principal.roles or principal.scope != "organization":
        raise DomainError("forbidden", "Примеры создаёт администратор", 403)
    await DirectoryRepository(session).lock_changes()
    repo = ProfileExamplesRepository(session)
    department = await repo.find(Department, code="DEMO-ADMISSION-PROFILES")
    event_type = await repo.find(EventType, name="Обучение — пример анкет")
    admission = await repo.find(
        AdmissionType, name="Допуск к работе в учебном цехе — пример анкет"
    )
    if not department or not event_type or not admission:
        raise DomainError(
            "examples_missing", "Сначала создайте примеры анкет сотрудников", 409
        )
    service = QualificationService(session, principal, trace_id)
    base_name = "Основы работы в учебном цехе — пример"
    base = await repo.find(Qualification, name=base_name)
    if base is None:
        created = await service.create(
            QualificationCreate(
                name=base_name,
                description=(
                    "Учебный пример: короткий срок 14 дней показывает "
                    "предупреждение о переобучении."
                ),
                department_id=department.id,
                event_type_id=event_type.id,
                admission_type_id=admission.id,
                renewal_days=14,
                warning_days=14,
            )
        )
        base = await repo.find(Qualification, id=created.id)
    assert base is not None
    advanced_type = await repo.find(EventType, name="Наладка — пример паспорта")
    events = EventService(session, principal, trace_id)
    if advanced_type is None:
        advanced_type = await events.create_type(
            "Наладка — пример паспорта",
            "Повышение квалификации после базового обучения",
        )
    advanced_admission = await repo.find(
        AdmissionType, name="Наладка оборудования — пример паспорта"
    )
    if advanced_admission is None:
        created_admission = await DirectoryService(session, principal, trace_id).create(
            AdmissionType,
            AdmissionTypeCreate(name="Наладка оборудования — пример паспорта"),
        )
        assert isinstance(created_admission, AdmissionType)
        advanced_admission = created_admission
    assert advanced_admission is not None
    advanced_name = "Наладка оборудования — следующая квалификация"
    advanced = await repo.find(Qualification, name=advanced_name)
    if advanced is None:
        created = await service.create(
            QualificationCreate(
                name=advanced_name,
                description=(
                    "Следующий шаг развития. Для рекомендации обучения "
                    "нужны подтверждённые основы работы."
                ),
                department_id=department.id,
                event_type_id=advanced_type.id,
                admission_type_id=advanced_admission.id,
                renewal_days=365,
                warning_days=30,
                prerequisite_ids=[base.id],
            )
        )
        advanced = await repo.find(Qualification, id=created.id)
    assert advanced is not None
    course_name = "Наладка оборудования — обучение по паспорту"
    course = await repo.find(Event, title=course_name)
    if course is None:
        now = utcnow()
        course = await events.create_event(
            EventCreate(
                title=course_name,
                event_type_id=advanced_type.id,
                description=(
                    "Пример плана развития: подходит Марии после базового обучения."
                ),
                starts_at=now + timedelta(days=4),
                ends_at=now + timedelta(days=4, hours=2),
                venue="Учебная лаборатория",
                capacity=10,
                department_ids=[department.id],
                enrollment_opens_at=now - timedelta(days=1),
                enrollment_closes_at=now + timedelta(days=3),
                admission_type_id=advanced_admission.id,
                admission_validity_days=365,
            )
        )
        await events.transition(course.id, "publish")
    return {"base": base.id, "advanced": advanced.id, "course": course.id}
