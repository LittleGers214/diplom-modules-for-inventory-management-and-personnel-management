"""add inventory observation photos"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260925_observation_photos"
down_revision: str | None = "77a83e5aa4a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "inventory_observation_photos",
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("observation_id", sa.Uuid(), nullable=False),
        sa.Column("mime_type", sa.String(length=30), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_name", sa.String(length=100), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("mime_type IN ('image/jpeg','image/webp')"),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 2097152"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["observation_id"], ["inventory_observations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_id"),
        sa.UniqueConstraint("storage_name"),
    )
    op.create_index(
        op.f("ix_inventory_observation_photos_created_by"),
        "inventory_observation_photos",
        ["created_by"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_observation_photos_observation_id"),
        "inventory_observation_photos",
        ["observation_id"],
        unique=False,
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON inventory_observation_photos "
        "TO app_runtime"
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_inventory_observation_photos_observation_id"),
        table_name="inventory_observation_photos",
    )
    op.drop_index(
        op.f("ix_inventory_observation_photos_created_by"),
        table_name="inventory_observation_photos",
    )
    op.drop_table("inventory_observation_photos")
