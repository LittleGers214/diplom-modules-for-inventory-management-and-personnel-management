"""Optional built-in employee portraits."""

import sqlalchemy as sa

from alembic import op

revision = "20261127_employee_portraits"
down_revision = "20261127_scan_receipt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("portrait_key", sa.String(20), nullable=True))
    op.create_check_constraint(
        "employee_portrait_key",
        "employees",
        "portrait_key IN ('portrait_01', 'portrait_02')",
    )


def downgrade() -> None:
    op.drop_constraint("employee_portrait_key", "employees", type_="check")
    op.drop_column("employees", "portrait_key")
