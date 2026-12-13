from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Entity


class Department(Entity):
    __tablename__ = "departments"
    __table_args__ = (CheckConstraint("parent_id IS NULL OR parent_id <> id"),)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("departments.id"))
    is_active: Mapped[bool] = mapped_column(default=True)


class Location(Entity):
    __tablename__ = "locations"
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    is_active: Mapped[bool] = mapped_column(default=True)


class Employee(Entity):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(
            "portrait_key IN ('portrait_01', 'portrait_02')",
            name="employee_portrait_key",
        ),
    )
    portrait_key: Mapped[str | None] = mapped_column(String(20))
    personnel_number: Mapped[str] = mapped_column(String(50), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    position: Mapped[str] = mapped_column(String(200))
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class AssetCategory(Entity):
    __tablename__ = "asset_categories"
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000), default="")
    is_active: Mapped[bool] = mapped_column(default=True)


class AdmissionType(Entity):
    __tablename__ = "admission_types"
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000), default="")
    basis_number: Mapped[str] = mapped_column(String(100), default="")
    basis_date: Mapped[str] = mapped_column(String(10), default="")
    basis_issuer: Mapped[str] = mapped_column(String(300), default="")
    document_url: Mapped[str] = mapped_column(String(1000), default="")
    is_active: Mapped[bool] = mapped_column(default=True)


class CategoryAdmissionRule(Entity):
    __tablename__ = "category_admission_rules"
    __table_args__ = (UniqueConstraint("category_id", "admission_type_id"),)
    category_id: Mapped[UUID] = mapped_column(ForeignKey("asset_categories.id"))
    admission_type_id: Mapped[UUID] = mapped_column(ForeignKey("admission_types.id"))
    is_active: Mapped[bool] = mapped_column(default=True)
