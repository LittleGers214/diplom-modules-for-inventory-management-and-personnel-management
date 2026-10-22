"""Nine roles and minimal non-personal reference data."""

import sqlalchemy as sa

from alembic import op

revision = "20260919_seed"
down_revision = "635158c1908b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    roles = (
        "administrator",
        "employee",
        "asset_manager",
        "commission_member",
        "commission_chair",
        "event_coordinator",
        "approver",
        "manager",
        "auditor",
    )
    op.bulk_insert(
        sa.table("roles", sa.column("name", sa.String)),
        [{"name": role} for role in roles],
    )
    op.execute("""INSERT INTO departments
        (id, code, name, is_active, version, created_at, updated_at)
        VALUES ('00000000-0000-4000-8000-000000000001',
                'ORG', 'Организация', true, 1, now(), now())""")
    op.execute("""INSERT INTO asset_categories
        (id, name, description, is_active, version, created_at, updated_at)
        VALUES ('00000000-0000-4000-8000-000000000002',
                'Прочее', '', true, 1, now(), now())""")


def downgrade() -> None:
    op.execute(
        "DELETE FROM asset_categories WHERE id='00000000-0000-4000-8000-000000000002'"
    )
    op.execute(
        "DELETE FROM departments WHERE id='00000000-0000-4000-8000-000000000001'"
    )
    op.execute("DELETE FROM roles")
