from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class QualificationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    department_id: UUID
    event_type_id: UUID
    admission_type_id: UUID
    renewal_days: int = Field(default=365, ge=1, le=3650)
    warning_days: int = Field(default=30, ge=1, le=3650)
    prerequisite_ids: list[UUID] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def check_period(self) -> Self:
        if self.warning_days > self.renewal_days:
            raise ValueError("Предупреждение не может превышать срок переобучения")
        if len(set(self.prerequisite_ids)) != len(self.prerequisite_ids):
            raise ValueError("Предварительные квалификации не должны повторяться")
        return self


class QualificationResponse(QualificationCreate):
    id: UUID
    version: int
    is_active: bool


class QualificationArchive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    is_active: Literal[False]


class QualificationState(BaseModel):
    id: UUID
    name: str
    description: str
    status: Literal["confirmed", "renewal_due", "expired", "missing"]
    explanation: str
    renewal_days: int
    warning_days: int
    attained_at: datetime | None = None
    renew_by: datetime | None = None
    source_result_id: UUID | None = None
    source_event_title: str | None = None
    missing_prerequisites: list[str] = Field(default_factory=list)
    recommended_event_id: UUID | None = None
    recommended_event_title: str | None = None
    recommended_event_starts_at: datetime | None = None
    enrolled: bool = False
    meets_deadline: bool | None = None
