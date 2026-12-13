from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.dependencies import CurrentUser, Database
from app.schemas.common import Page
from app.schemas.qualifications import (
    QualificationArchive,
    QualificationCreate,
    QualificationResponse,
)
from app.services.qualifications import QualificationService

router = APIRouter(
    tags=["Паспорт квалификаций"],
    responses={
        401: {"description": "Требуется вход"},
        403: {"description": "Недостаточно прав или чужое подразделение"},
        409: {"description": "Дубликат, устаревшая версия или зависимость"},
        422: {"description": "Некорректные поля или ссылки"},
    },
)


@router.get(
    "/qualifications",
    response_model=Page[QualificationResponse],
    summary="Правила квалификаций в доступной области",
)
async def list_qualifications(
    request: Request,
    session: Database,
    principal: CurrentUser,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
) -> Page[QualificationResponse]:
    items, total = await QualificationService(
        session, principal, request.state.trace_id
    ).list_rules(page, page_size)
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.post(
    "/qualifications",
    response_model=QualificationResponse,
    status_code=201,
    summary="Создать правило подтверждения и переобучения",
    description=(
        "readiness.manage; область подразделения. Успешный результат "
        "завершённого мероприятия должен совпасть с видом обучения и типом допуска. "
        "Срок считается от окончания мероприятия. Условия неизменяемы."
    ),
)
async def create_qualification(
    data: QualificationCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> QualificationResponse:
    return await QualificationService(
        session, principal, request.state.trace_id
    ).create(data)


@router.patch(
    "/qualifications/{record_id}",
    response_model=QualificationResponse,
    summary="Архивировать правило квалификации",
    responses={404: {"description": "Правило не найдено"}},
)
async def archive_qualification(
    record_id: UUID,
    data: QualificationArchive,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> QualificationResponse:
    return await QualificationService(
        session, principal, request.state.trace_id
    ).archive(record_id, data.version)
