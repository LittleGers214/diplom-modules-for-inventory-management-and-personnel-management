from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.dependencies import CurrentUser, Database
from app.db.base import utcnow
from app.repositories.events import EventRepository
from app.schemas.common import Page
from app.schemas.events import (
    AdmissionResponse,
    CancelCommand,
    EnrollmentCancel,
    EnrollmentCreate,
    EnrollmentResponse,
    EventCreate,
    EventResponse,
    EventTypeCreate,
    EventTypeResponse,
    ResultCreate,
    ResultResponse,
    RevokeAdmission,
)
from app.services.events import EventService, admission_status

router = APIRouter(tags=["Внутренние процессы"])


def service(
    request: Request, session: Database, principal: CurrentUser
) -> EventService:
    return EventService(session, principal, request.state.trace_id)


@router.get(
    "/event-types", response_model=Page[EventTypeResponse], summary="Виды мероприятий"
)
async def list_event_types(
    session: Database, principal: CurrentUser
) -> Page[EventTypeResponse]:
    principal.require("directory.read")
    items = await EventRepository(session).list_types()
    return Page(
        items=[EventTypeResponse.model_validate(item) for item in items],
        total=len(items),
        page=1,
        page_size=max(1, len(items)),
    )


@router.post(
    "/event-types",
    response_model=EventTypeResponse,
    status_code=201,
    summary="Создать вид мероприятия",
)
async def create_event_type(
    data: EventTypeCreate, request: Request, session: Database, principal: CurrentUser
) -> EventTypeResponse:
    item = await service(request, session, principal).create_type(
        data.name, data.description
    )
    return EventTypeResponse.model_validate(item)


@router.get("/events", response_model=Page[EventResponse], summary="Список мероприятий")
async def list_events(
    request: Request,
    session: Database,
    principal: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: str | None = None,
    starts_from: datetime | None = None,
    starts_to: datetime | None = None,
    mine: bool = False,
) -> Page[EventResponse]:
    repo = EventRepository(session)
    rows, total = await repo.list_events(
        principal, page, page_size, status, starts_from, starts_to, mine
    )
    event_service = service(request, session, principal)
    return Page(
        items=[
            EventResponse.model_validate(await event_service.event_view(item))
            for item in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/events/{event_id}", response_model=EventResponse, summary="Карточка мероприятия"
)
async def get_event(
    event_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> EventResponse:
    event_service = service(request, session, principal)
    return EventResponse.model_validate(
        await event_service.event_view(await event_service.get_event(event_id))
    )


@router.post(
    "/events",
    response_model=EventResponse,
    status_code=201,
    summary="Создать мероприятие",
)
async def create_event(
    data: EventCreate, request: Request, session: Database, principal: CurrentUser
) -> EventResponse:
    event_service = service(request, session, principal)
    return EventResponse.model_validate(
        await event_service.event_view(await event_service.create_event(data))
    )


async def transition_response(
    event_id: UUID,
    action: str,
    request: Request,
    session: Database,
    principal: CurrentUser,
    reason: str | None = None,
) -> EventResponse:
    event_service = service(request, session, principal)
    event = await event_service.transition(event_id, action, reason)
    return EventResponse.model_validate(await event_service.event_view(event))


@router.post(
    "/events/{event_id}/publish",
    response_model=EventResponse,
    summary="Опубликовать мероприятие",
)
async def publish_event(
    event_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> EventResponse:
    return await transition_response(event_id, "publish", request, session, principal)


@router.post(
    "/events/{event_id}/complete",
    response_model=EventResponse,
    summary="Завершить мероприятие",
)
async def complete_event(
    event_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> EventResponse:
    return await transition_response(event_id, "complete", request, session, principal)


@router.post(
    "/events/{event_id}/cancel",
    response_model=EventResponse,
    summary="Отменить мероприятие",
)
async def cancel_event(
    event_id: UUID,
    data: CancelCommand,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> EventResponse:
    return await transition_response(
        event_id, "cancel", request, session, principal, data.reason
    )


@router.get(
    "/events/{event_id}/enrollments",
    response_model=Page[EnrollmentResponse],
    summary="Участники мероприятия",
)
async def list_enrollments(
    event_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> Page[EnrollmentResponse]:
    principal.require("events.manage")
    event_service = service(request, session, principal)
    await event_service.get_event(event_id)
    rows = await event_service.repo.list_enrollments(event_id)
    return Page(
        items=[EnrollmentResponse.model_validate(row) for row in rows],
        total=len(rows),
        page=1,
        page_size=max(1, len(rows)),
    )


@router.post(
    "/events/{event_id}/enrollments",
    response_model=EnrollmentResponse,
    status_code=201,
    summary="Записать сотрудника",
)
async def enroll(
    event_id: UUID,
    data: EnrollmentCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> EnrollmentResponse:
    return EnrollmentResponse.model_validate(
        await service(request, session, principal).enroll(event_id, data.employee_id)
    )


@router.post(
    "/events/{event_id}/enrollments/{enrollment_id}/cancel",
    response_model=EnrollmentResponse,
    summary="Отменить запись",
)
async def cancel_enrollment(
    event_id: UUID,
    enrollment_id: UUID,
    data: EnrollmentCancel,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> EnrollmentResponse:
    return EnrollmentResponse.model_validate(
        await service(request, session, principal).cancel_enrollment(
            event_id, enrollment_id, data.reason
        )
    )


@router.get(
    "/events/{event_id}/results",
    response_model=Page[ResultResponse],
    summary="Результаты мероприятия",
)
async def list_results(
    event_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> Page[ResultResponse]:
    principal.require("events.manage")
    event_service = service(request, session, principal)
    await event_service.get_event(event_id)
    rows = await event_service.repo.list_results(event_id)
    return Page(
        items=[ResultResponse.model_validate(row) for row in rows],
        total=len(rows),
        page=1,
        page_size=max(1, len(rows)),
    )


@router.post(
    "/events/{event_id}/results",
    response_model=ResultResponse,
    status_code=201,
    summary="Внести результат",
)
async def create_result(
    event_id: UUID,
    data: ResultCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> ResultResponse:
    return ResultResponse.model_validate(
        await service(request, session, principal).record_result(event_id, data)
    )


@router.get(
    "/admissions", response_model=Page[AdmissionResponse], summary="Реестр допусков"
)
async def list_admissions(
    session: Database, principal: CurrentUser, employee_id: UUID | None = None
) -> Page[AdmissionResponse]:
    rows = await EventRepository(session).list_admissions(principal, employee_id)
    now = utcnow()
    items = [
        AdmissionResponse.model_validate(
            {
                **{
                    column.key: getattr(row, column.key)
                    for column in row.__table__.columns
                },
                "status": admission_status(row, now),
            }
        )
        for row in rows
    ]
    return Page(items=items, total=len(items), page=1, page_size=max(1, len(items)))


@router.post(
    "/admissions/{admission_id}/revoke",
    response_model=AdmissionResponse,
    summary="Отозвать допуск",
)
async def revoke_admission(
    admission_id: UUID,
    data: RevokeAdmission,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AdmissionResponse:
    row = await service(request, session, principal).revoke_admission(
        admission_id, data.reason
    )
    values = {column.key: getattr(row, column.key) for column in row.__table__.columns}
    values["status"] = admission_status(row, utcnow())
    return AdmissionResponse.model_validate(values)
