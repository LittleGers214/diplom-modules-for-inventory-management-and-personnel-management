from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import Input

InventoryStatus = Literal["draft", "open", "review", "approval", "closed", "cancelled"]


class InventoryRecord(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    created_at: datetime
    updated_at: datetime
    version: int


class InventoryCreate(Input):
    title: str = Field(min_length=1, max_length=200)
    basis: str = Field(min_length=1, max_length=2000)
    starts_on: date
    ends_on: date
    department_ids: list[UUID] = Field(min_length=1, max_length=100)
    location_ids: list[UUID] = Field(default_factory=list, max_length=200)
    participant_user_ids: list[UUID] = Field(min_length=1, max_length=100)


class InventoryProgress(BaseModel):
    snapshot_total: int
    found_unique: int
    coverage_percent: float | None
    discrepancy_objects: int


class InventoryResponse(InventoryRecord):
    number: str
    title: str
    basis: str
    starts_on: date
    ends_on: date
    status: InventoryStatus
    department_ids: list[UUID]
    location_ids: list[UUID]
    participant_user_ids: list[UUID]
    created_by: UUID
    opened_at: datetime | None
    collection_finished_at: datetime | None
    submitted_at: datetime | None
    approved_by: UUID | None
    approved_at: datetime | None
    closed_at: datetime | None
    cancellation_reason: str | None
    rejection_reason: str | None
    progress: InventoryProgress


class ObservationCreate(Input):
    request_id: UUID
    barcode: str = Field(min_length=1, max_length=200)
    actual_location_id: UUID
    actual_employee_id: UUID | None = None
    condition: Literal["ok", "damaged", "other"] | None = None


class ObservationResponse(InventoryRecord):
    request_id: UUID
    inventory_id: UUID
    barcode: str
    asset_id: UUID | None
    snapshot_id: UUID | None
    actual_location_id: UUID
    actual_employee_id: UUID | None
    condition: str | None
    operator_id: UUID
    observed_at: datetime
    result_kind: str
    excluded: bool
    exclusion_reason: str | None
    message: str
    photo_required: bool = False
    photo_count: int = 0
    sync_version: int


class ObservationPhotoResponse(InventoryRecord):
    client_id: UUID
    observation_id: UUID
    mime_type: str
    size_bytes: int
    sha256: str
    created_by: UUID


class OfflineLocation(BaseModel):
    id: UUID
    name: str


class DiscrepancyResponse(InventoryRecord):
    inventory_id: UUID
    code: str
    snapshot_id: UUID | None
    observation_id: UUID | None
    asset_id: UUID | None
    barcode: str
    expected: dict[str, object]
    actual: dict[str, object]
    decision: str | None
    comment: str | None
    reviewed_by: UUID | None
    resolved_at: datetime | None


class DiscrepancyDecision(Input):
    decision: str = Field(min_length=2, max_length=1000)
    comment: str = Field(default="", max_length=2000)


class ReasonCommand(Input):
    reason: str = Field(min_length=3, max_length=2000)


class SnapshotResponse(InventoryRecord):
    asset_id: UUID
    asset_version: int
    barcode: str
    inventory_number: str
    name: str
    department_id: UUID
    location_id: UUID
    responsible_employee_id: UUID | None
    asset_status: str


class OfflinePackageResponse(BaseModel):
    inventory: InventoryResponse
    snapshot: list[SnapshotResponse]
    locations: list[OfflineLocation]
    offline_until: datetime


class DashboardSlice(BaseModel):
    key: str
    label: str
    value: int


class DashboardResponse(BaseModel):
    calculated_at: datetime
    timezone: str
    totals: dict[str, int | float | None]
    statuses: list[DashboardSlice]
    discrepancy_codes: list[DashboardSlice]
    departments: list[DashboardSlice]
    recent_inventories: list[InventoryResponse]
