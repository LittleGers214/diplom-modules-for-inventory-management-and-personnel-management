from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class Qualification(Entity):
    __tablename__ = "qualifications"
    __table_args__ = (
        CheckConstraint("renewal_days BETWEEN 1 AND 3650"),
        CheckConstraint("warning_days BETWEEN 1 AND renewal_days"),
    )
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(String(2000), default="")
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    event_type_id: Mapped[UUID] = mapped_column(ForeignKey("event_types.id"))
    admission_type_id: Mapped[UUID] = mapped_column(ForeignKey("admission_types.id"))
    renewal_days: Mapped[int]
    warning_days: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True)


class QualificationPrerequisite(Base):
    __tablename__ = "qualification_prerequisites"
    __table_args__ = (CheckConstraint("qualification_id <> prerequisite_id"),)
    qualification_id: Mapped[UUID] = mapped_column(
        ForeignKey("qualifications.id", ondelete="CASCADE"), primary_key=True
    )
    prerequisite_id: Mapped[UUID] = mapped_column(
        ForeignKey("qualifications.id"), primary_key=True
    )
