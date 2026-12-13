from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Entity


class Asset(Entity):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint(
            "status IN ('stored', 'in_use', 'repair', 'written_off', 'annulled')"
        ),
        CheckConstraint("purchase_cost IS NULL OR purchase_cost >= 0"),
    )
    name: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[UUID] = mapped_column(
        ForeignKey("asset_categories.id"), index=True
    )
    inventory_number: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    barcode: Mapped[str] = mapped_column(String(14), unique=True, index=True)
    registered_at: Mapped[date] = mapped_column(Date)
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    location_id: Mapped[UUID] = mapped_column(ForeignKey("locations.id"), index=True)
    responsible_employee_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id"), index=True
    )
    user_employee_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id"), index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="stored", index=True)
    serial_number: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(String(4000), default="")
    purchase_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="RUB")
    purchased_at: Mapped[date | None] = mapped_column(Date)
    annulment_reason: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(default=True)


class AssetLabelPrint(Entity):
    __tablename__ = "asset_label_prints"
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id"), index=True)
    printed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    printed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    format: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True)


class AssetTransfer(Entity):
    __tablename__ = "asset_transfers"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'rejected', 'cancelled')"),
        CheckConstraint("transfer_type IN ('responsibility', 'usage', 'relocation')"),
    )
    transfer_type: Mapped[str] = mapped_column(String(20))
    request_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    waybill_number: Mapped[str | None] = mapped_column(
        String(30), unique=True, index=True
    )
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id"), index=True)
    from_department_id: Mapped[UUID] = mapped_column(ForeignKey("departments.id"))
    from_location_id: Mapped[UUID] = mapped_column(ForeignKey("locations.id"))
    from_employee_id: Mapped[UUID | None] = mapped_column(ForeignKey("employees.id"))
    from_user_employee_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id")
    )
    to_department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    to_location_id: Mapped[UUID] = mapped_column(ForeignKey("locations.id"), index=True)
    to_employee_id: Mapped[UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    basis: Mapped[str] = mapped_column(String(500))
    comment: Mapped[str] = mapped_column(String(2000), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(String(1000))
    receipt_request_id: Mapped[UUID | None] = mapped_column(unique=True)
    receipt_hash: Mapped[str | None] = mapped_column(String(64))
    verified_barcode: Mapped[str | None] = mapped_column(String(14))
    to_storage: Mapped[bool] = mapped_column(default=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class TransferNotification(Entity):
    __tablename__ = "transfer_notifications"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "transfer_id", name="uq_transfer_notification_recipient"
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    transfer_id: Mapped[UUID] = mapped_column(
        ForeignKey("asset_transfers.id"), index=True
    )
    message: Mapped[str] = mapped_column(String(2000))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
