from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer

from app.schemas.asset_history import ReceiptCard
from app.schemas.common import Input, Record, Text


class AssetCreate(Input):
    name: Text
    category_id: UUID
    inventory_number: str = Field(min_length=1, max_length=100)
    registered_at: date
    department_id: UUID
    location_id: UUID
    serial_number: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=4000)
    purchase_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    currency: str = Field(default="RUB", pattern=r"^[A-Z]{3}$")
    purchased_at: date | None = None


class AssetResponse(Record):
    physical_department_id: UUID | None = None
    accounting_department_name: str = ""
    physical_department_name: str = ""
    location_name: str = ""
    responsible_name: str | None = None
    user_name: str | None = None
    name: str
    category_id: UUID
    inventory_number: str
    barcode: str
    registered_at: date
    department_id: UUID
    location_id: UUID
    responsible_employee_id: UUID | None
    user_employee_id: UUID | None
    status: str
    serial_number: str
    description: str
    purchase_cost: Decimal | None
    currency: str
    purchased_at: date | None
    annulment_reason: str | None
    label_print_count: int
    last_label_printed_at: datetime | None


class AnnulAsset(Input):
    reason: str = Field(min_length=3, max_length=1000)


class LabelRequest(Input):
    asset_ids: list[UUID] = Field(min_length=1, max_length=200)
    format: Literal["58x30", "40x25", "a4"] = "58x30"


class AssetTransferCreate(Input):
    transfer_type: Literal["responsibility", "usage", "relocation"] = "responsibility"
    to_storage: bool = True
    to_department_id: UUID
    to_location_id: UUID
    to_employee_id: UUID
    basis: str = Field(min_length=3, max_length=500)
    comment: str = Field(default="", max_length=2000)


class AssetTransferDecision(Input):
    comment: str = Field(default="", max_length=1000)


class ConfirmReceipt(AssetTransferDecision):
    barcode: str = Field(pattern=r"^AST-[0-9]{10}$")
    request_id: UUID


class AssetTransferResponse(Record):
    details: ReceiptCard | None = None
    transfer_type: Literal["responsibility", "usage", "relocation"]
    to_storage: bool
    receipt_request_id: UUID | None
    verified_barcode: str | None
    request_number: str
    waybill_number: str | None
    asset_id: UUID
    from_department_id: UUID
    from_location_id: UUID
    from_employee_id: UUID | None
    from_user_employee_id: UUID | None
    to_department_id: UUID
    to_location_id: UUID
    to_employee_id: UUID
    basis: str
    comment: str
    status: Literal["pending", "accepted", "rejected", "cancelled"]
    created_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    decision_comment: str | None

    @field_serializer("created_at", "updated_at", "decided_at")
    def serialize_time(self, value: datetime | None) -> str | None:
        return value.astimezone(UTC).isoformat() if value else None
