from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select

from app.api.dependencies import CurrentUser, Database
from app.db.base import utcnow
from app.db.models.directory import Department
from app.db.models.inventories import (
    Inventory,
    InventoryDepartment,
    InventoryObservation,
)
from app.repositories.inventories import InventoryRepository
from app.schemas.common import ListQuery, Page
from app.schemas.inventories import (
    DashboardResponse,
    DashboardSlice,
    DiscrepancyDecision,
    DiscrepancyResponse,
    InventoryCreate,
    InventoryResponse,
    ObservationCreate,
    ObservationPhotoResponse,
    ObservationResponse,
    OfflinePackageResponse,
    ReasonCommand,
    SnapshotResponse,
)
from app.services.inventories import InventoryService, observation_view

router = APIRouter(tags=["Инвентаризация"])


def service(
    request: Request, session: Database, principal: CurrentUser
) -> InventoryService:
    return InventoryService(
        session,
        principal,
        request.state.trace_id,
        request.app.state.settings.organization_timezone,
        request.app.state.settings.inventory_photo_storage,
        request.app.state.settings.inventory_photo_max_bytes,
    )


@router.get("/inventories", response_model=Page[InventoryResponse])
async def list_inventories(
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Depends()],
    status: str | None = None,
) -> Page[InventoryResponse]:
    inventory_service = service(request, session, principal)
    inventory_service.require_access()
    rows, total = await InventoryRepository(session).list_items(
        principal, query, status
    )
    return Page(
        items=[
            InventoryResponse.model_validate(await inventory_service.view(row))
            for row in rows
        ],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.post("/inventories", response_model=InventoryResponse, status_code=201)
async def create_inventory(
    data: InventoryCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> InventoryResponse:
    inventory_service = service(request, session, principal)
    return InventoryResponse.model_validate(
        await inventory_service.view(await inventory_service.create(data))
    )


@router.get("/inventories/{inventory_id}", response_model=InventoryResponse)
async def get_inventory(
    inventory_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> InventoryResponse:
    inventory_service = service(request, session, principal)
    return InventoryResponse.model_validate(
        await inventory_service.view(await inventory_service.get(inventory_id))
    )


async def transition(
    inventory_id: UUID,
    command: str,
    request: Request,
    session: Database,
    principal: CurrentUser,
    reason: str = "",
) -> InventoryResponse:
    inventory_service = service(request, session, principal)
    if command == "open":
        inventory = await inventory_service.open(inventory_id)
    elif command == "review":
        inventory = await inventory_service.review(inventory_id)
    elif command == "reopen":
        inventory = await inventory_service.reopen(inventory_id)
    elif command == "submit":
        inventory = await inventory_service.submit(inventory_id)
    elif command == "approve":
        inventory = await inventory_service.approve(inventory_id)
    elif command == "reject":
        inventory = await inventory_service.reject(inventory_id, reason)
    else:
        inventory = await inventory_service.cancel(inventory_id, reason)
    return InventoryResponse.model_validate(await inventory_service.view(inventory))


@router.post("/inventories/{inventory_id}/open", response_model=InventoryResponse)
async def open_inventory(
    inventory_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> InventoryResponse:
    return await transition(inventory_id, "open", request, session, principal)


@router.post("/inventories/{inventory_id}/review", response_model=InventoryResponse)
async def review_inventory(
    inventory_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> InventoryResponse:
    return await transition(inventory_id, "review", request, session, principal)


@router.post("/inventories/{inventory_id}/reopen", response_model=InventoryResponse)
async def reopen_inventory(
    inventory_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> InventoryResponse:
    return await transition(inventory_id, "reopen", request, session, principal)


@router.post("/inventories/{inventory_id}/submit", response_model=InventoryResponse)
async def submit_inventory(
    inventory_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> InventoryResponse:
    return await transition(inventory_id, "submit", request, session, principal)


@router.post("/inventories/{inventory_id}/approve", response_model=InventoryResponse)
async def approve_inventory(
    inventory_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> InventoryResponse:
    return await transition(inventory_id, "approve", request, session, principal)


@router.post("/inventories/{inventory_id}/reject", response_model=InventoryResponse)
async def reject_inventory(
    inventory_id: UUID,
    data: ReasonCommand,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> InventoryResponse:
    return await transition(
        inventory_id, "reject", request, session, principal, data.reason
    )


@router.post("/inventories/{inventory_id}/cancel", response_model=InventoryResponse)
async def cancel_inventory(
    inventory_id: UUID,
    data: ReasonCommand,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> InventoryResponse:
    return await transition(
        inventory_id, "cancel", request, session, principal, data.reason
    )


@router.post(
    "/inventories/{inventory_id}/observations",
    response_model=ObservationResponse,
    status_code=201,
)
async def observe_inventory(
    inventory_id: UUID,
    data: ObservationCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> ObservationResponse:
    observation = await service(request, session, principal).observe(inventory_id, data)
    return ObservationResponse.model_validate(
        observation_view(observation) | observation_photo_fields(observation, 0)
    )


@router.get(
    "/inventories/{inventory_id}/offline-package",
    response_model=OfflinePackageResponse,
)
async def inventory_offline_package(
    inventory_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> OfflinePackageResponse:
    result = await service(request, session, principal).offline_package(inventory_id)
    return OfflinePackageResponse.model_validate(result)


@router.get(
    "/inventories/{inventory_id}/observations",
    response_model=Page[ObservationResponse],
)
async def list_observations(
    inventory_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> Page[ObservationResponse]:
    await service(request, session, principal).get(inventory_id)
    rows = await InventoryRepository(session).observations(inventory_id)
    counts = await InventoryRepository(session).photo_counts(inventory_id)
    start = (page - 1) * page_size
    return Page(
        items=[
            ObservationResponse.model_validate(
                observation_view(row)
                | observation_photo_fields(row, counts.get(row.id, 0))
            )
            for row in rows[start : start + page_size]
        ],
        total=len(rows),
        page=page,
        page_size=page_size,
    )


def observation_photo_fields(
    observation: InventoryObservation, count: int
) -> dict[str, object]:
    return {
        "photo_required": service_photo_required(observation),
        "photo_count": count,
        "sync_version": getattr(observation, "version"),
    }


def service_photo_required(observation: InventoryObservation) -> bool:
    return observation.condition == "damaged" or observation.result_kind in {
        "unknown",
        "outside_scope",
        "inactive",
        "location_conflict",
    }


@router.post(
    "/observations/{observation_id}/photos",
    response_model=ObservationPhotoResponse,
    status_code=201,
)
async def upload_observation_photo(
    observation_id: UUID,
    photo_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> ObservationPhotoResponse:
    photo = await service(request, session, principal).add_photo(
        observation_id,
        photo_id,
        await request.body(),
        request.headers.get("content-type", "").split(";", maxsplit=1)[0].lower(),
    )
    return ObservationPhotoResponse.model_validate(photo)


@router.get(
    "/observations/{observation_id}/photos",
    response_model=list[ObservationPhotoResponse],
)
async def list_observation_photos(
    observation_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> list[ObservationPhotoResponse]:
    rows = await service(request, session, principal).list_photos(observation_id)
    return [ObservationPhotoResponse.model_validate(row) for row in rows]


@router.get("/observation-photos/{photo_id}/content")
async def observation_photo_content(
    photo_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> Response:
    photo, content = await service(request, session, principal).get_photo(photo_id)
    return Response(
        content=content,
        media_type=photo.mime_type,
        headers={"Content-Disposition": f'inline; filename="photo-{photo.id}"'},
    )


@router.delete("/observation-photos/{photo_id}", status_code=204)
async def delete_observation_photo(
    photo_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> Response:
    await service(request, session, principal).delete_photo(photo_id)
    return Response(status_code=204)


@router.get(
    "/inventories/{inventory_id}/snapshot", response_model=Page[SnapshotResponse]
)
async def inventory_snapshot(
    inventory_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> Page[SnapshotResponse]:
    await service(request, session, principal).get(inventory_id)
    rows = await InventoryRepository(session).snapshots(inventory_id)
    start = (page - 1) * page_size
    return Page(
        items=[
            SnapshotResponse.model_validate(row)
            for row in rows[start : start + page_size]
        ],
        total=len(rows),
        page=page,
        page_size=page_size,
    )


@router.get(
    "/inventories/{inventory_id}/discrepancies",
    response_model=Page[DiscrepancyResponse],
)
async def inventory_discrepancies(
    inventory_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=100),
) -> Page[DiscrepancyResponse]:
    await service(request, session, principal).get(inventory_id)
    rows = await InventoryRepository(session).discrepancies(inventory_id)
    start = (page - 1) * page_size
    return Page(
        items=[
            DiscrepancyResponse.model_validate(row)
            for row in rows[start : start + page_size]
        ],
        total=len(rows),
        page=page,
        page_size=page_size,
    )


@router.post(
    "/discrepancies/{discrepancy_id}/decisions",
    response_model=DiscrepancyResponse,
)
async def decide_discrepancy(
    discrepancy_id: UUID,
    data: DiscrepancyDecision,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> DiscrepancyResponse:
    result = await service(request, session, principal).decide(
        discrepancy_id, data.decision, data.comment
    )
    return DiscrepancyResponse.model_validate(result)


@router.get("/inventories/{inventory_id}/reports/{format_name}")
async def inventory_report(
    inventory_id: UUID,
    format_name: Literal["docx", "pdf"],
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> Response:
    content = await service(request, session, principal).report(
        inventory_id, format_name
    )
    media_type = (
        "application/pdf"
        if format_name == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": attachment_name(inventory_id, format_name)},
    )


def attachment_name(inventory_id: UUID, format_name: str) -> str:
    return f'attachment; filename="inventory-{inventory_id}.{format_name}"'


@router.get("/dashboards/inventory", response_model=DashboardResponse)
async def inventory_dashboard(
    request: Request,
    session: Database,
    principal: CurrentUser,
    date_from: date | None = None,
    date_to: date | None = None,
    department_id: UUID | None = None,
    location_id: UUID | None = None,
    status: str | None = None,
    inventory_id: UUID | None = None,
) -> DashboardResponse:
    principal.require("analytics.read")
    repository = InventoryRepository(session)
    filters = repository.dashboard_filters(
        principal,
        date_from,
        date_to,
        department_id,
        location_id,
        status,
        inventory_id,
    )
    statuses, codes = await repository.dashboard_counts(
        principal,
        date_from,
        date_to,
        department_id,
        location_id,
        status,
        inventory_id,
    )
    matched = list(
        await session.scalars(
            select(Inventory).where(*filters).order_by(Inventory.created_at.desc())
        )
    )
    recent = matched[:5]
    total = len(matched)
    inventory_service = service(request, session, principal)
    active = sum(
        value for key, value in statuses if key in ("open", "review", "approval")
    )
    overdue = sum(
        1
        for row in matched
        if row.status in ("open", "review", "approval")
        and row.ends_on < utcnow().date()
    )
    snapshot_total = found_total = discrepancy_total = 0
    durations: list[float] = []
    for row in matched:
        snapshot_count, found_count, discrepancy_count = await repository.progress(
            row.id
        )
        snapshot_total += snapshot_count
        found_total += found_count
        discrepancy_total += discrepancy_count
        if row.opened_at and row.collection_finished_at:
            durations.append(
                (row.collection_finished_at - row.opened_at).total_seconds() / 3600
            )
    department_rows = list(
        (
            await session.execute(
                select(Department.id, Department.name, func.count())
                .join(
                    InventoryDepartment,
                    InventoryDepartment.department_id == Department.id,
                )
                .join(Inventory, Inventory.id == InventoryDepartment.inventory_id)
                .where(*filters)
                .group_by(Department.id, Department.name)
                .order_by(func.count().desc())
                .limit(20)
            )
        ).all()
    )
    return DashboardResponse(
        calculated_at=utcnow(),
        timezone=request.app.state.settings.organization_timezone,
        totals={
            "inventories": total,
            "active_inventories": active,
            "overdue": overdue,
            "discrepancies": discrepancy_total,
            "coverage_percent": (
                round(100 * found_total / snapshot_total, 2) if snapshot_total else None
            ),
            "average_scan_hours": (
                round(sum(durations) / len(durations), 2) if durations else None
            ),
        },
        statuses=[
            DashboardSlice(key=key, label=key, value=value) for key, value in statuses
        ],
        discrepancy_codes=[
            DashboardSlice(key=key, label=key, value=value) for key, value in codes
        ],
        departments=[
            DashboardSlice(key=str(row[0]), label=row[1], value=row[2])
            for row in department_rows
        ],
        recent_inventories=[
            InventoryResponse.model_validate(await inventory_service.view(row))
            for row in recent
        ],
    )
