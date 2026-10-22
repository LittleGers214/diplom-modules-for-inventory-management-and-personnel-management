from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def check_database(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def check_runtime_permissions(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        unsafe = await connection.scalar(
            text(
                "SELECT has_table_privilege(current_user, 'audit_events', 'UPDATE') "
                "OR has_table_privilege(current_user, 'audit_events', 'DELETE') "
                "OR has_table_privilege(current_user, 'audit_events', 'TRUNCATE')"
            )
        )
        if unsafe:
            raise RuntimeError("Runtime database role must not modify audit history")
