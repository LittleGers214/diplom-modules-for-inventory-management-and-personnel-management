from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.directory import EmployeeResponse
from app.schemas.qualifications import QualificationState
from app.schemas.readiness import ReadinessAssessment


class TrainingEntry(BaseModel):
    event_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    venue: str
    enrollment_status: str | None = None
    result_id: UUID | None = None
    outcome: str | None = None
    result_date: date | None = None
    score: Decimal | None = None
    comment: str = ""


class EmployeeAdmission(BaseModel):
    id: UUID
    name: str
    basis: str
    valid_from: datetime
    valid_until: datetime
    status: str
    source_result_id: UUID | None


class EmployeeProfile(BaseModel):
    employee: EmployeeResponse
    department_name: str
    details_available: bool
    readiness: list[ReadinessAssessment]
    training: list[TrainingEntry]
    recommendations: list[TrainingEntry]
    admissions: list[EmployeeAdmission]
    qualifications: list[QualificationState] = Field(default_factory=list)
