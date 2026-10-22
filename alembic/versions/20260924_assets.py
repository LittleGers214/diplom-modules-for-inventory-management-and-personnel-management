"""Asset registry and immutable Code 128 labels."""

import sqlalchemy as sa

from alembic import op

revision = "20260924_assets"
down_revision = "20260924_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE asset_barcode_seq START WITH 1 INCREMENT BY 1")
    op.create_table(
        "assets",
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("inventory_number", sa.String(100), nullable=False),
        sa.Column("barcode", sa.String(14), nullable=False),
        sa.Column("registered_at", sa.Date(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("responsible_employee_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("serial_number", sa.String(200), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("purchase_cost", sa.Numeric(14, 2), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("purchased_at", sa.Date(), nullable=True),
        sa.Column("annulment_reason", sa.String(1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status IN ('stored', 'in_use', 'repair', 'written_off', 'annulled')"
        ),
        sa.CheckConstraint("purchase_cost IS NULL OR purchase_cost >= 0"),
        sa.ForeignKeyConstraint(["category_id"], ["asset_categories.id"]),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"]),
        sa.ForeignKeyConstraint(["responsible_employee_id"], ["employees.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("inventory_number"),
        sa.UniqueConstraint("barcode"),
    )
    for column in (
        "category_id",
        "inventory_number",
        "barcode",
        "department_id",
        "location_id",
        "responsible_employee_id",
        "status",
    ):
        op.create_index(f"ix_assets_{column}", "assets", [column])
    op.create_table(
        "asset_label_prints",
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("printed_by", sa.Uuid(), nullable=False),
        sa.Column("printed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("format", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"]),
        sa.ForeignKeyConstraint(["printed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_asset_label_prints_asset_id", "asset_label_prints", ["asset_id"]
    )


def downgrade() -> None:
    op.drop_table("asset_label_prints")
    op.drop_table("assets")
    op.execute("DROP SEQUENCE asset_barcode_seq")
