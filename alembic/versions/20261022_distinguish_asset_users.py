"""Distinguish materially responsible persons from equipment users."""

import sqlalchemy as sa

from alembic import op

revision = "20261022_asset_users"
down_revision = "20261022_asset_transfers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assets", sa.Column("user_employee_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_assets_user_employee_id_employees",
        "assets",
        "employees",
        ["user_employee_id"],
        ["id"],
    )
    op.create_index("ix_assets_user_employee_id", "assets", ["user_employee_id"])

    op.add_column(
        "asset_transfers",
        sa.Column(
            "transfer_type",
            sa.String(20),
            nullable=False,
            server_default="responsibility",
        ),
    )
    op.add_column(
        "asset_transfers",
        sa.Column("from_user_employee_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_asset_transfers_from_user_employee_id_employees",
        "asset_transfers",
        "employees",
        ["from_user_employee_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ck_asset_transfers_transfer_type",
        "asset_transfers",
        "transfer_type IN ('responsibility', 'usage')",
    )
    op.alter_column("asset_transfers", "transfer_type", server_default=None)


def downgrade() -> None:
    op.drop_constraint(
        "ck_asset_transfers_transfer_type", "asset_transfers", type_="check"
    )
    op.drop_constraint(
        "fk_asset_transfers_from_user_employee_id_employees",
        "asset_transfers",
        type_="foreignkey",
    )
    op.drop_column("asset_transfers", "from_user_employee_id")
    op.drop_column("asset_transfers", "transfer_type")
    op.drop_index("ix_assets_user_employee_id", table_name="assets")
    op.drop_constraint(
        "fk_assets_user_employee_id_employees", "assets", type_="foreignkey"
    )
    op.drop_column("assets", "user_employee_id")
