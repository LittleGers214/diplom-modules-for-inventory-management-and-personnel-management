from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.common import Page


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    transfer_id: UUID
    message: str
    created_at: datetime
    read_at: datetime | None


class NotificationPage(Page[NotificationResponse]):
    unread_count: int


class RouteEntry(BaseModel):
    id: UUID
    occurred_at: datetime
    title: str
    detail: str


class ReceiptCard(BaseModel):
    asset_name: str
    inventory_number: str
    serial_number: str
    source: str
    destination: str
    accounting_department: str
    destination_department: str
    custodian: str
    recipient: str
    barcode: str


class TransferChoice(BaseModel):
    id: UUID
    label: str
