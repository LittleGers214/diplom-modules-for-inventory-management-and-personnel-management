"""Internal events, enrollments, results and admissions."""

import sqlalchemy as sa

from alembic import op

revision = "20260924_events"
down_revision = "20260919_seed"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "admission_types",
        sa.Column("basis_number", sa.String(100), nullable=False, server_default=""),
    )
    op.add_column(
        "admission_types",
        sa.Column("basis_date", sa.String(10), nullable=False, server_default=""),
    )
    op.add_column(
        "admission_types",
        sa.Column("basis_issuer", sa.String(300), nullable=False, server_default=""),
    )
    op.add_column(
        "admission_types",
        sa.Column("document_url", sa.String(1000), nullable=False, server_default=""),
    )
    op.create_table(
        "event_types",
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "events",
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("event_type_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("venue", sa.String(300), nullable=False),
        sa.Column("organizer_id", sa.Uuid(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("enrollment_opens_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enrollment_closes_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("admission_type_id", sa.Uuid(), nullable=True),
        sa.Column("admission_validity_days", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("cancellation_reason", sa.String(1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("ends_at > starts_at"),
        sa.CheckConstraint("enrollment_closes_at <= starts_at"),
        sa.CheckConstraint("capacity > 0"),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'completed', 'cancelled')"
        ),
        sa.ForeignKeyConstraint(["event_type_id"], ["event_types.id"]),
        sa.ForeignKeyConstraint(["organizer_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["admission_type_id"], ["admission_types.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_events_starts_at", "events", ["starts_at"])
    op.create_index("ix_events_organizer_id", "events", ["organizer_id"])
    op.create_index("ix_events_status", "events", ["status"])
    op.create_index("ix_events_status_start", "events", ["status", "starts_at"])
    op.create_table(
        "event_departments",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"]),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.PrimaryKeyConstraint("event_id", "department_id"),
    )
    op.create_table(
        "event_enrollments",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("enrolled_by", sa.Uuid(), nullable=False),
        sa.Column("cancellation_reason", sa.String(1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("status IN ('enrolled', 'cancelled', 'attended', 'absent')"),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["enrolled_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", "employee_id"),
    )
    op.create_index("ix_event_enrollments_event_id", "event_enrollments", ["event_id"])
    op.create_index(
        "ix_event_enrollments_employee_id", "event_enrollments", ["employee_id"]
    )
    op.create_table(
        "event_results",
        sa.Column("enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("result_date", sa.Date(), nullable=False),
        sa.Column("score", sa.Numeric(8, 2), nullable=True),
        sa.Column("comment", sa.String(2000), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("outcome IN ('passed', 'failed', 'absent')"),
        sa.ForeignKeyConstraint(["enrollment_id"], ["event_enrollments.id"]),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("enrollment_id"),
    )
    op.create_index(
        "ix_event_results_enrollment_id", "event_results", ["enrollment_id"]
    )
    op.create_table(
        "admissions",
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("admission_type_id", sa.Uuid(), nullable=False),
        sa.Column("source_result_id", sa.Uuid(), nullable=True),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued_by", sa.Uuid(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Uuid(), nullable=True),
        sa.Column("revocation_reason", sa.String(1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("valid_until > valid_from"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["admission_type_id"], ["admission_types.id"]),
        sa.ForeignKeyConstraint(["source_result_id"], ["event_results.id"]),
        sa.ForeignKeyConstraint(["issued_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["revoked_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_result_id"),
    )
    op.create_index("ix_admissions_employee_id", "admissions", ["employee_id"])
    op.create_index(
        "ix_admissions_admission_type_id", "admissions", ["admission_type_id"]
    )
    op.create_index("ix_admissions_valid_until", "admissions", ["valid_until"])
    op.create_index(
        "ix_admissions_employee_end", "admissions", ["employee_id", "valid_until"]
    )
    for suffix, name in enumerate(
        ("Обучение", "Экзамен", "Урок", "Инструктаж", "Собрание"), start=101
    ):
        op.execute(
            sa.text(
                "INSERT INTO event_types "
                "(id, name, description, is_active, version, created_at, updated_at) "
                "VALUES (CAST(:id AS uuid), :name, '', true, 1, now(), now())"
            ).bindparams(id=f"00000000-0000-4000-8000-{suffix:012d}", name=name)
        )


def downgrade() -> None:
    op.drop_table("admissions")
    op.drop_table("event_results")
    op.drop_table("event_enrollments")
    op.drop_table("event_departments")
    op.drop_table("events")
    op.drop_table("event_types")
    for column in ("document_url", "basis_issuer", "basis_date", "basis_number"):
        op.drop_column("admission_types", column)
