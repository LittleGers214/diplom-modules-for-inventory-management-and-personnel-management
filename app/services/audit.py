from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.models.audit import AuditEvent
from app.repositories.audit import AuditRepository
from app.schemas.audit import AuditResponse
from app.schemas.common import ListQuery, Page


def record(
    session: AsyncSession,
    *,
    actor: UUID | None,
    action: str,
    trace_id: str,
    object_type: str = "security",
    object_id: UUID | None = None,
    result: str = "success",
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
    department_id: UUID | None = None,
) -> None:
    AuditRepository(session).add(
        AuditEvent(
            user_id=actor,
            action=action,
            object_type=object_type,
            object_id=object_id,
            result=result,
            trace_id=trace_id,
            before=before or {},
            after=after or {},
            department_id=department_id,
        )
    )


async def list_events(
    session: AsyncSession, principal: Principal, query: ListQuery
) -> Page[AuditResponse]:
    principal.require("audit.read")
    rows, total = await AuditRepository(session).list(principal, query)
    return Page(
        items=[AuditResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )
