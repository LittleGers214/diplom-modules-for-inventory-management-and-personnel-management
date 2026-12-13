"""Add readiness profiles and autonomous demo runs."""

import sqlalchemy as sa

from alembic import op

revision = "20261124_readiness_demo"
down_revision = "20261022_warehouse_docs"
branch_labels = None
depends_on = None


def entity_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "readiness_profiles",
        *entity_columns(),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("department_id", sa.Uuid(), sa.ForeignKey("departments.id")),
        sa.Column("expiry_warning_days", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "ix_readiness_profiles_department_id", "readiness_profiles", ["department_id"]
    )
    op.create_table(
        "readiness_profile_admissions",
        sa.Column(
            "profile_id",
            sa.Uuid(),
            sa.ForeignKey("readiness_profiles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "admission_type_id",
            sa.Uuid(),
            sa.ForeignKey("admission_types.id"),
            primary_key=True,
        ),
    )
    op.create_table(
        "readiness_profile_asset_categories",
        sa.Column(
            "profile_id",
            sa.Uuid(),
            sa.ForeignKey("readiness_profiles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "category_id",
            sa.Uuid(),
            sa.ForeignKey("asset_categories.id"),
            primary_key=True,
        ),
    )
    op.create_table(
        "employee_readiness_profiles",
        *entity_columns(),
        sa.Column(
            "employee_id", sa.Uuid(), sa.ForeignKey("employees.id"), nullable=False
        ),
        sa.Column(
            "profile_id",
            sa.Uuid(),
            sa.ForeignKey("readiness_profiles.id"),
            nullable=False,
        ),
        sa.Column("assigned_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("employee_id", "profile_id"),
    )
    op.create_index(
        "ix_employee_readiness_profiles_employee_id",
        "employee_readiness_profiles",
        ["employee_id"],
    )
    op.create_index(
        "ix_employee_readiness_profiles_profile_id",
        "employee_readiness_profiles",
        ["profile_id"],
    )
    op.create_table(
        "demo_runs",
        *entity_columns(),
        sa.Column("scenario", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("current_step", sa.Integer(), nullable=False),
        sa.Column("started_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.CheckConstraint("status IN ('active','finished','reset','failed')"),
    )
    op.create_index("ix_demo_runs_status", "demo_runs", ["status"])
    op.create_index("ix_demo_runs_started_by", "demo_runs", ["started_by"])
    op.create_table(
        "demo_run_resources",
        *entity_columns(),
        sa.Column(
            "demo_run_id",
            sa.Uuid(),
            sa.ForeignKey("demo_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("resource_type", sa.String(60), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("demo_run_id", "resource_type", "resource_id"),
    )
    op.create_index(
        "ix_demo_run_resources_demo_run_id", "demo_run_resources", ["demo_run_id"]
    )


def downgrade() -> None:
    for table in (
        "demo_run_resources",
        "demo_runs",
        "employee_readiness_profiles",
        "readiness_profile_asset_categories",
        "readiness_profile_admissions",
        "readiness_profiles",
    ):
        op.drop_table(table)
