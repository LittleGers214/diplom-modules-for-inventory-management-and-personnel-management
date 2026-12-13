from datetime import timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.db.base import utcnow
from app.db.models.readiness import EmployeeReadinessProfile, ReadinessProfile
from app.repositories.readiness import ReadinessRepository
from app.schemas.readiness import ReadinessAssessment, RequirementState
from app.services.audit import record


class ReadinessService:
    def __init__(
        self, session: AsyncSession, principal: Principal, trace_id: str
    ) -> None:
        self.session = session
        self.principal = principal
        self.trace_id = trace_id
        self.repo = ReadinessRepository(session)

    def require_manage(self) -> None:
        self.principal.require("readiness.manage")

    async def authorize_employee(self, employee_id: UUID) -> None:
        employee = await self.repo.employee(employee_id)
        if employee is None or not employee.is_active:
            raise DomainError("not_found", "Сотрудник не найден", 404)
        if self.principal.scope == "own" and self.principal.employee_id != employee_id:
            raise DomainError("forbidden", "Недостаточно полномочий", 403)
        if (
            self.principal.scope == "departments"
            and employee.department_id not in self.principal.departments
        ):
            raise DomainError("forbidden", "Недостаточно полномочий", 403)

    async def profile_view(self, profile: ReadinessProfile) -> dict[str, object]:
        admissions, categories = await self.repo.requirements(profile.id)
        return {
            column.key: getattr(profile, column.key)
            for column in profile.__table__.columns
        } | {"admission_type_ids": admissions, "asset_category_ids": categories}

    async def create_profile(self, data: object) -> ReadinessProfile:
        from app.schemas.readiness import ReadinessProfileCreate

        assert isinstance(data, ReadinessProfileCreate)
        self.require_manage()
        profile = ReadinessProfile(
            **data.model_dump(exclude={"admission_type_ids", "asset_category_ids"})
        )
        self.session.add(profile)
        await self.session.flush()
        await self.repo.replace_requirements(
            profile.id, data.admission_type_ids, data.asset_category_ids
        )
        record(
            self.session,
            actor=self.principal.user_id,
            action="readiness_profile.created",
            trace_id=self.trace_id,
            object_type="readiness_profile",
            object_id=profile.id,
        )
        return profile

    async def patch_profile(self, profile_id: UUID, data: object) -> ReadinessProfile:
        from app.schemas.readiness import ReadinessProfilePatch

        assert isinstance(data, ReadinessProfilePatch)
        self.require_manage()
        profile = await self.repo.profile(profile_id)
        if profile is None:
            raise DomainError("not_found", "Профиль готовности не найден", 404)
        if profile.version != data.version:
            raise DomainError("version_conflict", "Профиль уже изменён", 409)
        changes = data.model_dump(
            exclude_unset=True,
            exclude={"version", "admission_type_ids", "asset_category_ids"},
        )
        for key, value in changes.items():
            setattr(profile, key, value)
        current_admissions, current_categories = await self.repo.requirements(
            profile.id
        )
        await self.repo.replace_requirements(
            profile.id,
            data.admission_type_ids
            if data.admission_type_ids is not None
            else current_admissions,
            data.asset_category_ids
            if data.asset_category_ids is not None
            else current_categories,
        )
        profile.version += 1
        return profile

    async def assess(self, employee_id: UUID, profile_id: UUID) -> ReadinessAssessment:
        self.principal.require("readiness.read")
        await self.authorize_employee(employee_id)
        employee = await self.repo.employee(employee_id)
        profile = await self.repo.profile(profile_id)
        if employee is None or profile is None or not profile.is_active:
            raise DomainError("not_found", "Профиль готовности не найден", 404)
        admission_ids, category_ids = await self.repo.requirements(profile.id)
        admission_names, category_names = await self.repo.names(
            admission_ids, category_ids
        )
        now = utcnow()
        valid = {
            item.admission_type_id: item
            for item in await self.repo.valid_admissions(employee.id, now)
        }
        requirements: list[RequirementState] = []
        for type_id in admission_ids:
            admission = valid.get(type_id)
            if admission:
                warning = admission.valid_until <= now + timedelta(
                    days=profile.expiry_warning_days
                )
                requirements.append(
                    RequirementState(
                        kind="admission",
                        reference_id=type_id,
                        name=admission_names.get(type_id, "Допуск"),
                        status="warning" if warning else "ready",
                        explanation=(
                            "Допуск действует до "
                            f"{admission.valid_until.date().strftime('%d.%m.%Y')}."
                        )
                        + (" Требуется продление." if warning else ""),
                        valid_until=admission.valid_until,
                    )
                )
            else:
                planned = await self.repo.planned_event(employee.id, type_id, now)
                event = planned or await self.repo.recommended_event(
                    employee, type_id, now
                )
                requirements.append(
                    RequirementState(
                        kind="admission",
                        reference_id=type_id,
                        name=admission_names.get(type_id, "Допуск"),
                        status="planned" if planned else "blocked",
                        explanation=(
                            f"Сотрудник записан на мероприятие «{planned.title}»."
                            if planned
                            else f"Рекомендуется мероприятие «{event.title}»."
                            if event
                            else "Действующий допуск отсутствует; "
                            "подходящее мероприятие пока не опубликовано."
                        ),
                        recommended_event_id=event.id if event else None,
                    )
                )
        for category_id in category_ids:
            asset = await self.repo.asset_for(employee, category_id)
            requirements.append(
                RequirementState(
                    kind="asset",
                    reference_id=category_id,
                    name=category_names.get(category_id, "Оборудование"),
                    status="ready" if asset else "blocked",
                    explanation=(
                        "Оборудование уже назначено сотруднику."
                        if asset and asset.user_employee_id == employee.id
                        else "Подходящий объект доступен для выдачи."
                        if asset
                        else "Доступного оборудования этой категории нет."
                    ),
                    available_asset_id=asset.id if asset else None,
                )
            )
        completed = sum(item.status in ("ready", "warning") for item in requirements)
        percent = round(completed * 100 / len(requirements)) if requirements else 100
        statuses = {item.status for item in requirements}
        status: Literal["ready", "warning", "blocked", "planned"] = (
            "blocked"
            if "blocked" in statuses
            else "planned"
            if "planned" in statuses
            else "warning"
            if "warning" in statuses
            else "ready"
        )
        explanations = {
            "ready": "Все требования выполнены.",
            "warning": "Работа разрешена, но часть допусков скоро истечёт.",
            "planned": "Недостающие требования можно закрыть найденным маршрутом.",
            "blocked": "Работа заблокирована до выполнения обязательных требований.",
        }
        return ReadinessAssessment(
            employee_id=employee.id,
            employee_name=employee.full_name,
            portrait_key=employee.portrait_key,
            department_id=employee.department_id,
            profile_id=profile.id,
            profile_name=profile.name,
            status=status,
            completion_percent=percent,
            explanation=explanations[status],
            requirements=requirements,
        )

    async def assign(self, profile_id: UUID, employee_ids: list[UUID]) -> None:
        self.require_manage()
        profile = await self.repo.profile(profile_id)
        if profile is None:
            raise DomainError("not_found", "Профиль готовности не найден", 404)
        for employee_id in set(employee_ids):
            employee = await self.repo.employee(employee_id)
            if employee is None or (
                profile.department_id
                and employee.department_id != profile.department_id
            ):
                raise DomainError(
                    "invalid_reference", "Сотрудник не соответствует профилю", 409
                )
            existing = await self.session.scalar(
                select(EmployeeReadinessProfile).where(
                    EmployeeReadinessProfile.employee_id == employee_id,
                    EmployeeReadinessProfile.profile_id == profile_id,
                )
            )
            if existing:
                existing.is_active = True
                existing.version += 1
            else:
                self.session.add(
                    EmployeeReadinessProfile(
                        employee_id=employee_id,
                        profile_id=profile_id,
                        assigned_by=self.principal.user_id,
                    )
                )
        record(
            self.session,
            actor=self.principal.user_id,
            action="readiness.assigned",
            trace_id=self.trace_id,
            object_type="readiness_profile",
            object_id=profile_id,
            after={"employees": [str(item) for item in employee_ids]},
        )
