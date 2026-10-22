"""Add warehouse request and waybill numbers to asset operations."""

import sqlalchemy as sa

from alembic import op

revision = "20261022_warehouse_docs"
down_revision = "20261022_asset_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE warehouse_request_seq START WITH 1")
    op.execute("CREATE SEQUENCE warehouse_waybill_seq START WITH 1")
    op.add_column(
        "asset_transfers", sa.Column("request_number", sa.String(30), nullable=True)
    )
    op.add_column(
        "asset_transfers", sa.Column("waybill_number", sa.String(30), nullable=True)
    )
    op.execute(
        "UPDATE asset_transfers SET request_number = "
        "'ЗЯ-' || EXTRACT(YEAR FROM created_at)::int || '-' || "
        "LPAD(nextval('warehouse_request_seq')::text, 6, '0')"
    )
    op.execute(
        "UPDATE asset_transfers SET waybill_number = "
        "'НК-' || EXTRACT(YEAR FROM decided_at)::int || '-' || "
        "LPAD(nextval('warehouse_waybill_seq')::text, 6, '0') "
        "WHERE status = 'accepted'"
    )
    op.alter_column("asset_transfers", "request_number", nullable=False)
    op.create_index(
        "ix_asset_transfers_request_number",
        "asset_transfers",
        ["request_number"],
        unique=True,
    )
    op.create_index(
        "ix_asset_transfers_waybill_number",
        "asset_transfers",
        ["waybill_number"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_asset_transfers_waybill_number", table_name="asset_transfers")
    op.drop_index("ix_asset_transfers_request_number", table_name="asset_transfers")
    op.drop_column("asset_transfers", "waybill_number")
    op.drop_column("asset_transfers", "request_number")
    op.execute("DROP SEQUENCE warehouse_waybill_seq")
    op.execute("DROP SEQUENCE warehouse_request_seq")
