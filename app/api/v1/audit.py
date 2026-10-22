from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUser, Database
from app.schemas.audit import AuditResponse
from app.schemas.common import ListQuery, Page
from app.services.audit import list_events

router = APIRouter(tags=["Аудит"])


@router.get(
    "/audit-events", response_model=Page[AuditResponse], summary="Журнал аудита"
)
async def list_audit(
    session: Database, principal: CurrentUser, query: Annotated[ListQuery, Query()]
) -> Page[AuditResponse]:
    return await list_events(session, principal, query)
