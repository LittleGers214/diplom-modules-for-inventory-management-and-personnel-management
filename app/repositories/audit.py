from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.models.audit import AuditEvent
from app.schemas.common import ListQuery


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def add(self, event: AuditEvent) -> None:
        self.session.add(event)

    async def list(
        self, principal: Principal, query: ListQuery
    ) -> tuple[list[AuditEvent], int]:
        statement = select(AuditEvent)
        if principal.scope == "departments":
            statement = statement.where(
                AuditEvent.department_id.in_(principal.departments)
            )
        elif principal.scope == "own":
            statement = statement.where(AuditEvent.user_id == principal.user_id)
        if query.department_id:
            statement = statement.where(AuditEvent.department_id == query.department_id)
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = await self.session.scalars(
            statement.order_by(AuditEvent.created_at.desc(), AuditEvent.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows), total or 0
