from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class ReadinessProfile(Entity):
    __tablename__ = "readiness_profiles"
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    department_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    expiry_warning_days: Mapped[int] = mapped_column(default=30)
    is_active: Mapped[bool] = mapped_column(default=True)


class ReadinessProfileAdmission(Base):
    __tablename__ = "readiness_profile_admissions"
    profile_id: Mapped[UUID] = mapped_column(
        ForeignKey("readiness_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    admission_type_id: Mapped[UUID] = mapped_column(
        ForeignKey("admission_types.id"), primary_key=True
    )


class ReadinessProfileAssetCategory(Base):
    __tablename__ = "readiness_profile_asset_categories"
    profile_id: Mapped[UUID] = mapped_column(
        ForeignKey("readiness_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    category_id: Mapped[UUID] = mapped_column(
        ForeignKey("asset_categories.id"), primary_key=True
    )


class EmployeeReadinessProfile(Entity):
    __tablename__ = "employee_readiness_profiles"
    __table_args__ = (UniqueConstraint("employee_id", "profile_id"),)
    employee_id: Mapped[UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    profile_id: Mapped[UUID] = mapped_column(
        ForeignKey("readiness_profiles.id"), index=True
    )
    assigned_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    is_active: Mapped[bool] = mapped_column(default=True)


class DemoRun(Entity):
    __tablename__ = "demo_runs"
    __table_args__ = (
        CheckConstraint("status IN ('active','finished','reset','failed')"),
    )
    scenario: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    current_step: Mapped[int] = mapped_column(default=0)
    started_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime]
    state: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(default=True)


class DemoRunResource(Entity):
    __tablename__ = "demo_run_resources"
    __table_args__ = (UniqueConstraint("demo_run_id", "resource_type", "resource_id"),)
    demo_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("demo_runs.id", ondelete="CASCADE"), index=True
    )
    resource_type: Mapped[str] = mapped_column(String(60))
    resource_id: Mapped[UUID]
    is_active: Mapped[bool] = mapped_column(default=True)
