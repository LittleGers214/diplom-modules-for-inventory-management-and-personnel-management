from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import Input, Record, Text


class EventTypeCreate(Input):
    name: Text
    description: str = Field(default="", max_length=2000)


class EventTypeResponse(Record):
    name: str
    description: str


class EventCreate(Input):
    title: Text
    event_type_id: UUID
    description: str = Field(default="", max_length=4000)
    starts_at: datetime
    ends_at: datetime
    venue: str = Field(min_length=1, max_length=300)
    capacity: int = Field(ge=1, le=100000)
    enrollment_opens_at: datetime
    enrollment_closes_at: datetime
    department_ids: list[UUID] = Field(min_length=1, max_length=1000)
    admission_type_id: UUID | None = None
    admission_validity_days: int | None = Field(default=None, ge=1, le=36500)

    @model_validator(mode="after")
    def valid_intervals(self) -> "EventCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("Окончание должно быть позднее начала")
        if not self.enrollment_opens_at < self.enrollment_closes_at <= self.starts_at:
            raise ValueError("Некорректное окно записи")
        if (self.admission_type_id is None) != (self.admission_validity_days is None):
            raise ValueError("Тип и срок допуска указываются вместе")
        return self


class EventResponse(Record):
    title: str
    event_type_id: UUID
    description: str
    starts_at: datetime
    ends_at: datetime
    venue: str
    organizer_id: UUID
    capacity: int
    enrollment_opens_at: datetime
    enrollment_closes_at: datetime
    admission_type_id: UUID | None
    admission_validity_days: int | None
    status: str
    cancellation_reason: str | None
    department_ids: list[UUID]
    enrolled_count: int


class CancelCommand(Input):
    reason: str = Field(min_length=3, max_length=1000)


class EnrollmentCreate(Input):
    employee_id: UUID | None = None


class EnrollmentCancel(Input):
    reason: str = Field(min_length=3, max_length=1000)


class EnrollmentResponse(Record):
    event_id: UUID
    employee_id: UUID
    status: str
    enrolled_by: UUID
    cancellation_reason: str | None


class ResultCreate(Input):
    employee_id: UUID
    outcome: Literal["passed", "failed", "absent"]
    result_date: date
    score: Decimal | None = Field(default=None, ge=0)
    comment: str = Field(default="", max_length=2000)


class ResultResponse(Record):
    enrollment_id: UUID
    outcome: str
    result_date: date
    score: Decimal | None
    comment: str
    recorded_by: UUID


class AdmissionResponse(Record):
    employee_id: UUID
    admission_type_id: UUID
    source_result_id: UUID | None
    basis: str
    valid_from: datetime
    valid_until: datetime
    issued_by: UUID
    revoked_at: datetime | None
    revoked_by: UUID | None
    revocation_reason: str | None
    status: str


class RevokeAdmission(Input):
    reason: str = Field(min_length=3, max_length=1000)
