from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import Input, Record


class ReadinessProfileCreate(Input):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    department_id: UUID | None = None
    expiry_warning_days: int = Field(default=30, ge=1, le=365)
    admission_type_ids: list[UUID] = Field(default_factory=list, max_length=50)
    asset_category_ids: list[UUID] = Field(default_factory=list, max_length=50)


class ReadinessProfilePatch(Input):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    department_id: UUID | None = None
    expiry_warning_days: int | None = Field(default=None, ge=1, le=365)
    admission_type_ids: list[UUID] | None = Field(default=None, max_length=50)
    asset_category_ids: list[UUID] | None = Field(default=None, max_length=50)
    is_active: bool | None = None


class ReadinessProfileResponse(Record):
    name: str
    description: str
    department_id: UUID | None
    expiry_warning_days: int
    admission_type_ids: list[UUID] = Field(default_factory=list)
    asset_category_ids: list[UUID] = Field(default_factory=list)


class ReadinessAssignment(Input):
    employee_ids: list[UUID] = Field(min_length=1, max_length=200)


class RequirementState(Input):
    kind: Literal["admission", "asset"]
    reference_id: UUID
    name: str
    status: Literal["ready", "warning", "blocked", "planned"]
    explanation: str
    valid_until: datetime | None = None
    recommended_event_id: UUID | None = None
    available_asset_id: UUID | None = None


class ReadinessAssessment(Input):
    portrait_key: str | None = None
    employee_id: UUID
    employee_name: str
    department_id: UUID
    profile_id: UUID
    profile_name: str
    status: Literal["ready", "warning", "blocked", "planned"]
    completion_percent: int
    explanation: str
    requirements: list[RequirementState]


class ReadinessDashboard(Input):
    items: list[ReadinessAssessment]
    total: int
    ready: int
    warning: int
    blocked: int
    planned: int


class DemoRunCreate(Input):
    scenario: Literal[
        "assets", "inventory", "inventory_quick", "processes", "full", "relocation"
    ] = "full"


class DemoRunResponse(Record):
    scenario: str
    status: str
    current_step: int
    started_by: UUID
    expires_at: datetime
    state: dict[str, object]


class DemoStepResponse(Input):
    run: DemoRunResponse
    title: str
    narration: str
    view: str
    completed: bool
    step_index: int = 0
    context: dict[str, str] = Field(default_factory=dict)
