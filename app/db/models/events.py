from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class EventType(Entity):
    __tablename__ = "event_types"
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(String(2000), default="")
    is_active: Mapped[bool] = mapped_column(default=True)


class Event(Entity):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at"),
        CheckConstraint("enrollment_closes_at <= starts_at"),
        CheckConstraint("capacity > 0"),
        CheckConstraint("status IN ('draft', 'published', 'completed', 'cancelled')"),
    )
    title: Mapped[str] = mapped_column(String(200))
    event_type_id: Mapped[UUID] = mapped_column(ForeignKey("event_types.id"))
    description: Mapped[str] = mapped_column(String(4000), default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    venue: Mapped[str] = mapped_column(String(300))
    organizer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    capacity: Mapped[int] = mapped_column(Integer)
    enrollment_opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    enrollment_closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    admission_type_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("admission_types.id")
    )
    admission_validity_days: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(default=True)


class EventDepartment(Base):
    __tablename__ = "event_departments"
    event_id: Mapped[UUID] = mapped_column(ForeignKey("events.id"), primary_key=True)
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), primary_key=True
    )


class Enrollment(Entity):
    __tablename__ = "event_enrollments"
    __table_args__ = (
        CheckConstraint("status IN ('enrolled', 'cancelled', 'attended', 'absent')"),
        UniqueConstraint("event_id", "employee_id"),
    )
    event_id: Mapped[UUID] = mapped_column(ForeignKey("events.id"), index=True)
    employee_id: Mapped[UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="enrolled")
    enrolled_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    cancellation_reason: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(default=True)


class EventResult(Entity):
    __tablename__ = "event_results"
    __table_args__ = (
        CheckConstraint("outcome IN ('passed', 'failed', 'absent')"),
        UniqueConstraint("enrollment_id"),
    )
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("event_enrollments.id"), index=True
    )
    outcome: Mapped[str] = mapped_column(String(20))
    result_date: Mapped[date] = mapped_column(Date)
    score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    comment: Mapped[str] = mapped_column(String(2000), default="")
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    is_active: Mapped[bool] = mapped_column(default=True)


class Admission(Entity):
    __tablename__ = "admissions"
    __table_args__ = (
        CheckConstraint("valid_until > valid_from"),
        UniqueConstraint("source_result_id"),
    )
    employee_id: Mapped[UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    admission_type_id: Mapped[UUID] = mapped_column(
        ForeignKey("admission_types.id"), index=True
    )
    source_result_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("event_results.id")
    )
    basis: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    issued_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    revocation_reason: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(default=True)


Index("ix_events_status_start", Event.status, Event.starts_at)
Index("ix_admissions_employee_end", Admission.employee_id, Admission.valid_until)
