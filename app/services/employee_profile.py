from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal, permissions
from app.db.base import utcnow
from app.db.models.directory import Employee
from app.repositories.employee_profile import EmployeeProfileRepository
from app.schemas.directory import EmployeeResponse
from app.schemas.employee_profile import (
    EmployeeAdmission,
    EmployeeProfile,
    TrainingEntry,
)
from app.services.directory import DirectoryService
from app.services.qualifications import QualificationService
from app.services.readiness import ReadinessService


class EmployeeProfileService:
    def __init__(
        self, session: AsyncSession, principal: Principal, trace_id: str
    ) -> None:
        self.directory = DirectoryService(session, principal, trace_id)
        self.readiness = ReadinessService(session, principal, trace_id)
        self.repo = EmployeeProfileRepository(session)
        self.principal = principal
        self.qualifications = QualificationService(session, principal, trace_id)

    async def get(self, employee_id: UUID) -> EmployeeProfile:
        employee = await self.directory.get(Employee, employee_id)
        assert isinstance(employee, Employee)
        profile = EmployeeProfile(
            employee=EmployeeResponse.model_validate(employee),
            department_name=await self.repo.department_name(employee.department_id),
            details_available="readiness.read" in permissions(self.principal.roles),
            readiness=[],
            training=[],
            recommendations=[],
            admissions=[],
        )
        if not profile.details_available:
            return profile
        profile.qualifications = await self.qualifications.passport(employee_id)
        for assignment in await self.readiness.repo.assignments(employee_id):
            work = await self.readiness.repo.profile(assignment.profile_id)
            if employee.is_active and work is not None and work.is_active:
                profile.readiness.append(
                    await self.readiness.assess(employee_id, work.id)
                )
        for enrollment, event, result in await self.repo.training(employee_id):
            profile.training.append(
                TrainingEntry(
                    event_id=event.id,
                    title=event.title,
                    starts_at=event.starts_at,
                    ends_at=event.ends_at,
                    venue=event.venue,
                    enrollment_status=enrollment.status,
                    result_id=result.id if result else None,
                    outcome=result.outcome if result else None,
                    result_date=result.result_date if result else None,
                    score=result.score if result else None,
                    comment=result.comment if result else "",
                )
            )
        ids = {
            requirement.recommended_event_id
            for assessment in profile.readiness
            for requirement in assessment.requirements
            if requirement.recommended_event_id is not None
        }
        for event in await self.repo.events(ids):
            profile.recommendations.append(
                TrainingEntry(
                    event_id=event.id,
                    title=event.title,
                    starts_at=event.starts_at,
                    ends_at=event.ends_at,
                    venue=event.venue,
                )
            )
        now = utcnow()
        for admission, name in await self.repo.admissions(employee_id):
            status = (
                "revoked"
                if admission.revoked_at
                else (
                    "valid"
                    if admission.is_active
                    and admission.valid_from <= now < admission.valid_until
                    else "scheduled"
                    if admission.is_active and now < admission.valid_from
                    else "expired"
                )
            )
            profile.admissions.append(
                EmployeeAdmission(
                    id=admission.id,
                    name=name,
                    basis=admission.basis,
                    valid_from=admission.valid_from,
                    valid_until=admission.valid_until,
                    status=status,
                    source_result_id=admission.source_result_id,
                )
            )
        return profile
