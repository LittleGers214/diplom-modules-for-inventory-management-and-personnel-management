"""Scan-confirmed relocation and internal receipt notifications."""

import sqlalchemy as sa

from alembic import op

revision = "20261127_scan_receipt"
down_revision = "20261124_readiness_demo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_asset_transfers_transfer_type", "asset_transfers", type_="check"
    )
    op.create_check_constraint(
        "ck_asset_transfers_transfer_type",
        "asset_transfers",
        "transfer_type IN ('responsibility', 'usage', 'relocation')",
    )
    op.add_column("asset_transfers", sa.Column("receipt_request_id", sa.Uuid()))
    op.create_unique_constraint(
        "uq_transfer_receipt_request", "asset_transfers", ["receipt_request_id"]
    )
    op.add_column("asset_transfers", sa.Column("receipt_hash", sa.String(64)))
    op.add_column("asset_transfers", sa.Column("verified_barcode", sa.String(14)))
    op.add_column(
        "asset_transfers",
        sa.Column("to_storage", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "transfer_notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "transfer_id",
            sa.Uuid(),
            sa.ForeignKey("asset_transfers.id"),
            nullable=False,
        ),
        sa.Column("message", sa.String(2000), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "user_id", "transfer_id", name="uq_transfer_notification_recipient"
        ),
    )
    op.create_index(
        "ix_transfer_notifications_user_id", "transfer_notifications", ["user_id"]
    )
    op.create_index(
        "ix_transfer_notifications_transfer_id",
        "transfer_notifications",
        ["transfer_id"],
    )


def downgrade() -> None:
    # Refuse a lossy downgrade when relocation history exists.
    op.create_check_constraint(
        "ck_no_relocations", "asset_transfers", "transfer_type <> 'relocation'"
    )
    op.drop_table("transfer_notifications")
    for column in (
        "to_storage",
        "verified_barcode",
        "receipt_hash",
        "receipt_request_id",
    ):
        op.drop_column("asset_transfers", column)
    op.drop_constraint(
        "ck_asset_transfers_transfer_type", "asset_transfers", type_="check"
    )
    op.create_check_constraint(
        "ck_asset_transfers_transfer_type",
        "asset_transfers",
        "transfer_type IN ('responsibility', 'usage')",
    )
    op.drop_constraint("ck_no_relocations", "asset_transfers", type_="check")
