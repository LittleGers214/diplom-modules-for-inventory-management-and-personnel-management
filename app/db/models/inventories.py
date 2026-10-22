from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class Inventory(Entity):
    __tablename__ = "inventories"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','open','review','approval','closed','cancelled')"
        ),
        CheckConstraint("ends_on >= starts_on"),
        UniqueConstraint("number"),
    )

    number: Mapped[str] = mapped_column(String(30), index=True)
    title: Mapped[str] = mapped_column(String(200))
    basis: Mapped[str] = mapped_column(Text)
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collection_finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(Text)


class InventoryDepartment(Base):
    __tablename__ = "inventory_departments"
    inventory_id: Mapped[UUID] = mapped_column(
        ForeignKey("inventories.id"), primary_key=True
    )
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), primary_key=True
    )


class InventoryLocation(Base):
    __tablename__ = "inventory_locations"
    inventory_id: Mapped[UUID] = mapped_column(
        ForeignKey("inventories.id"), primary_key=True
    )
    location_id: Mapped[UUID] = mapped_column(
        ForeignKey("locations.id"), primary_key=True
    )


class InventoryParticipant(Base):
    __tablename__ = "inventory_participants"
    inventory_id: Mapped[UUID] = mapped_column(
        ForeignKey("inventories.id"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)


class InventorySnapshot(Entity):
    __tablename__ = "inventory_snapshots"
    __table_args__ = (UniqueConstraint("inventory_id", "asset_id"),)

    inventory_id: Mapped[UUID] = mapped_column(ForeignKey("inventories.id"), index=True)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id"), index=True)
    asset_version: Mapped[int]
    barcode: Mapped[str] = mapped_column(String(14), index=True)
    inventory_number: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    department_id: Mapped[UUID] = mapped_column(ForeignKey("departments.id"))
    location_id: Mapped[UUID] = mapped_column(ForeignKey("locations.id"))
    responsible_employee_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id")
    )
    asset_status: Mapped[str] = mapped_column(String(30))


class InventoryObservation(Entity):
    __tablename__ = "inventory_observations"
    __table_args__ = (
        UniqueConstraint("inventory_id", "request_id"),
        CheckConstraint(
            "result_kind IN ('found','duplicate','outside_scope','unknown',"
            "'inactive','location_conflict')"
        ),
        CheckConstraint("condition IS NULL OR condition IN ('ok','damaged','other')"),
    )

    inventory_id: Mapped[UUID] = mapped_column(ForeignKey("inventories.id"), index=True)
    request_id: Mapped[UUID]
    request_hash: Mapped[str] = mapped_column(String(64))
    barcode: Mapped[str] = mapped_column(String(200), index=True)
    asset_id: Mapped[UUID | None] = mapped_column(ForeignKey("assets.id"))
    snapshot_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("inventory_snapshots.id")
    )
    actual_location_id: Mapped[UUID] = mapped_column(ForeignKey("locations.id"))
    actual_employee_id: Mapped[UUID | None] = mapped_column(ForeignKey("employees.id"))
    condition: Mapped[str | None] = mapped_column(String(20))
    operator_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    result_kind: Mapped[str] = mapped_column(String(30))
    excluded: Mapped[bool] = mapped_column(default=False)
    exclusion_reason: Mapped[str | None] = mapped_column(Text)


class InventoryObservationPhoto(Entity):
    __tablename__ = "inventory_observation_photos"
    __table_args__ = (
        UniqueConstraint("client_id"),
        CheckConstraint("mime_type IN ('image/jpeg','image/webp')"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 2097152"),
    )

    client_id: Mapped[UUID]
    observation_id: Mapped[UUID] = mapped_column(
        ForeignKey("inventory_observations.id"), index=True
    )
    mime_type: Mapped[str] = mapped_column(String(30))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_name: Mapped[str] = mapped_column(String(100), unique=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)


class InventoryDiscrepancy(Entity):
    __tablename__ = "inventory_discrepancies"

    inventory_id: Mapped[UUID] = mapped_column(ForeignKey("inventories.id"), index=True)
    code: Mapped[str] = mapped_column(String(3), index=True)
    snapshot_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("inventory_snapshots.id")
    )
    observation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("inventory_observations.id")
    )
    asset_id: Mapped[UUID | None] = mapped_column(ForeignKey("assets.id"))
    barcode: Mapped[str] = mapped_column(String(200))
    expected: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)
    actual: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)
    decision: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryReport(Entity):
    __tablename__ = "inventory_reports"
    __table_args__ = (UniqueConstraint("inventory_id", "format", "result_version"),)

    inventory_id: Mapped[UUID] = mapped_column(ForeignKey("inventories.id"), index=True)
    format: Mapped[str] = mapped_column(String(10))
    result_version: Mapped[int]
    template_version: Mapped[str] = mapped_column(String(30))
    values: Mapped[dict[str, object]] = mapped_column(JSONB)
    checksum: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


Index(
    "ix_inventory_active_scope",
    Inventory.status,
    Inventory.starts_on,
    Inventory.ends_on,
)
