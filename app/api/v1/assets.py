from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import CurrentUser, Database
from app.repositories.asset_history import AssetHistoryRepository
from app.repositories.assets import AssetRepository
from app.schemas.asset_history import (
    NotificationPage,
    NotificationResponse,
    ReceiptCard,
    RouteEntry,
    TransferChoice,
)
from app.schemas.assets import (
    AnnulAsset,
    AssetCreate,
    AssetResponse,
    AssetTransferCreate,
    AssetTransferDecision,
    AssetTransferResponse,
    ConfirmReceipt,
    LabelRequest,
)
from app.schemas.common import ListQuery, Page
from app.services.asset_history import AssetHistoryService
from app.services.assets import AssetService

router = APIRouter(tags=["Имущество"])


@router.get(
    "/assets/{asset_id}/transfer-options",
    response_model=Page[TransferChoice],
    summary="Минимальный список назначений для передачи доступного имущества",
)
async def transfer_options(
    asset_id: UUID,
    kind: Literal["departments", "locations", "employees"],
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Depends()],
) -> Page[TransferChoice]:
    return await AssetHistoryService(
        session, principal, request.state.trace_id
    ).choices(asset_id, kind, query)


@router.get(
    "/notifications",
    response_model=NotificationPage,
    summary="Мои уведомления и непрочитанные",
)
async def notifications(
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Depends()],
) -> NotificationPage:
    return await AssetHistoryService(
        session, principal, request.state.trace_id
    ).notifications(query)


@router.post(
    "/notifications/{notification_id}/read",
    response_model=NotificationResponse,
    summary="Отметить своё уведомление прочитанным",
)
async def read_notification(
    notification_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> NotificationResponse:
    return NotificationResponse.model_validate(
        await AssetHistoryService(
            session, principal, request.state.trace_id
        ).read_notification(notification_id)
    )


@router.get(
    "/assets/{asset_id}/route",
    response_model=Page[RouteEntry],
    summary="Маршрут оборудования",
)
async def asset_route(
    asset_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Depends()],
) -> Page[RouteEntry]:
    return await AssetHistoryService(session, principal, request.state.trace_id).route(
        asset_id, query
    )


@router.get(
    "/asset-transfers/{transfer_id}/receipt-card",
    response_model=ReceiptCard,
    summary="Сведения для сверки при приёмке",
)
async def receipt_card(
    transfer_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> ReceiptCard:
    return await AssetHistoryService(
        session, principal, request.state.trace_id
    ).receipt_card(transfer_id)


def service(
    request: Request, session: Database, principal: CurrentUser
) -> AssetService:
    return AssetService(session, principal, request.state.trace_id)


@router.get("/assets", response_model=Page[AssetResponse], summary="Реестр имущества")
async def list_assets(
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Depends()],
    status: str | None = None,
    location_id: UUID | None = None,
) -> Page[AssetResponse]:
    if not service(request, session, principal).permissions.intersection(
        {"assets.manage", "assets.read", "assets.own"}
    ):
        principal.require("assets.read")
    rows, total = await AssetRepository(session).list(
        principal, query, status, location_id
    )
    asset_service = service(request, session, principal)
    return Page(
        items=[
            AssetResponse.model_validate(await asset_service.view(item))
            for item in rows
        ],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.post(
    "/assets",
    response_model=AssetResponse,
    status_code=201,
    summary="Зарегистрировать объект",
)
async def create_asset(
    data: AssetCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetResponse:
    asset_service = service(request, session, principal)
    return AssetResponse.model_validate(
        await asset_service.view(await asset_service.create(data))
    )


@router.post("/assets/labels.pdf", summary="Сформировать PDF этикеток")
async def asset_labels(
    data: LabelRequest,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> Response:
    asset_service = service(request, session, principal)
    assets = [await asset_service.get(asset_id) for asset_id in data.asset_ids]
    content = await asset_service.labels_pdf(assets, data.format)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="asset-labels.pdf"'},
    )


@router.get(
    "/assets/by-barcode/{barcode}",
    response_model=AssetResponse,
    summary="Найти объект по метке",
)
async def scan_asset(
    barcode: str,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetResponse:
    asset_service = service(request, session, principal)
    return AssetResponse.model_validate(
        await asset_service.view(await asset_service.scan(barcode))
    )


@router.get(
    "/assets/{asset_id}",
    response_model=AssetResponse,
    summary="Карточка имущества",
)
async def get_asset(
    asset_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetResponse:
    asset_service = service(request, session, principal)
    return AssetResponse.model_validate(
        await asset_service.view(await asset_service.get(asset_id))
    )


@router.get("/assets/{asset_id}/barcode.svg", summary="Штрихкод Code 128")
async def asset_barcode(
    asset_id: UUID,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> Response:
    asset_service = service(request, session, principal)
    asset = await asset_service.get(asset_id)
    return Response(
        content=asset_service.barcode_svg(asset),
        media_type="image/svg+xml",
        headers={"Content-Disposition": f'inline; filename="{asset.barcode}.svg"'},
    )


@router.post(
    "/assets/{asset_id}/annul",
    response_model=AssetResponse,
    summary="Аннулировать ошибочную регистрацию",
)
async def annul_asset(
    asset_id: UUID,
    data: AnnulAsset,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetResponse:
    asset_service = service(request, session, principal)
    return AssetResponse.model_validate(
        await asset_service.view(await asset_service.annul(asset_id, data.reason))
    )


@router.get(
    "/asset-transfers",
    response_model=Page[AssetTransferResponse],
    summary="История передач имущества",
)
async def list_asset_transfers(
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Depends()],
    status: str | None = None,
    asset_id: UUID | None = None,
    awaiting_me: bool = False,
) -> Page[AssetTransferResponse]:
    principal.require("transfers.read")
    rows, total = await AssetRepository(session).list_transfers(
        principal, query, status, asset_id, awaiting_me
    )
    details = await AssetHistoryRepository(session).receipt_cards(
        [row.id for row in rows]
    )
    return Page(
        items=[
            AssetTransferResponse.model_validate(row).model_copy(
                update={"details": details.get(row.id)}
            )
            for row in rows
        ],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.post(
    "/assets/{asset_id}/transfers",
    response_model=AssetTransferResponse,
    status_code=201,
    summary="Оформить передачу имущества",
)
async def create_asset_transfer(
    asset_id: UUID,
    data: AssetTransferCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetTransferResponse:
    row = await service(request, session, principal).create_transfer(asset_id, data)
    return AssetTransferResponse.model_validate(row)


@router.post(
    "/asset-transfers/{transfer_id}/confirm-receipt",
    response_model=AssetTransferResponse,
    summary="Подтвердить перемещение сканом",
    responses={
        403: {"description": "Не назначенный получатель"},
        409: {
            "description": "Ошибка метки, состояния, блокировка или конфликт повтора"
        },
    },
)
async def confirm_asset_receipt(
    transfer_id: UUID,
    data: ConfirmReceipt,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetTransferResponse:
    return AssetTransferResponse.model_validate(
        await service(request, session, principal).confirm_receipt(transfer_id, data)
    )


@router.post(
    "/asset-transfers/{transfer_id}/accept",
    response_model=AssetTransferResponse,
    summary="Подтвердить получение имущества",
)
async def accept_asset_transfer(
    transfer_id: UUID,
    data: AssetTransferDecision,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetTransferResponse:
    row = await service(request, session, principal).accept_transfer(
        transfer_id, data.comment
    )
    return AssetTransferResponse.model_validate(row)


@router.post(
    "/asset-transfers/{transfer_id}/reject",
    response_model=AssetTransferResponse,
    summary="Отклонить получение имущества",
)
async def reject_asset_transfer(
    transfer_id: UUID,
    data: AssetTransferDecision,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> AssetTransferResponse:
    row = await service(request, session, principal).reject_transfer(
        transfer_id, data.comment
    )
    return AssetTransferResponse.model_validate(row)


@router.get(
    "/asset-transfers/{transfer_id}/documents/{kind}.pdf",
    summary="Сформировать заявку или накладную",
)
async def asset_transfer_document(
    transfer_id: UUID,
    kind: str,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> Response:
    asset_service = service(request, session, principal)
    transfer = await asset_service.transfer(transfer_id)
    content = await asset_service.transfer_document(transfer, kind)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{kind}.pdf"'},
    )
