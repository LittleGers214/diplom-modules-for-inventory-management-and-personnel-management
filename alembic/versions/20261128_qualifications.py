"""Explicit qualification rules and prerequisites."""

import sqlalchemy as sa

from alembic import op

revision = "20261128_qualifications"
down_revision = "20261127_employee_portraits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "qualifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column(
            "department_id", sa.Uuid(), sa.ForeignKey("departments.id"), nullable=False
        ),
        sa.Column(
            "event_type_id", sa.Uuid(), sa.ForeignKey("event_types.id"), nullable=False
        ),
        sa.Column(
            "admission_type_id",
            sa.Uuid(),
            sa.ForeignKey("admission_types.id"),
            nullable=False,
        ),
        sa.Column("renewal_days", sa.Integer(), nullable=False),
        sa.Column("warning_days", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.CheckConstraint("renewal_days BETWEEN 1 AND 3650"),
        sa.CheckConstraint("warning_days BETWEEN 1 AND renewal_days"),
    )
    op.create_index(
        "ix_qualifications_department_id", "qualifications", ["department_id"]
    )
    op.create_table(
        "qualification_prerequisites",
        sa.Column(
            "qualification_id",
            sa.Uuid(),
            sa.ForeignKey("qualifications.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "prerequisite_id",
            sa.Uuid(),
            sa.ForeignKey("qualifications.id"),
            primary_key=True,
        ),
        sa.CheckConstraint("qualification_id <> prerequisite_id"),
    )


def downgrade() -> None:
    op.drop_table("qualification_prerequisites")
    op.drop_table("qualifications")
