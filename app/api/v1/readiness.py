from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.dependencies import CurrentUser, Database
from app.core.exceptions import DomainError
from app.db.base import utcnow
from app.schemas.common import Page
from app.schemas.readiness import (
    DemoRunCreate,
    DemoRunResponse,
    DemoStepResponse,
    ReadinessAssessment,
    ReadinessAssignment,
    ReadinessDashboard,
    ReadinessProfileCreate,
    ReadinessProfilePatch,
    ReadinessProfileResponse,
)
from app.services.demo import DemoService
from app.services.readiness import ReadinessService

router = APIRouter(tags=["Готовность и демонстрация"])


def readiness(
    request: Request, session: Database, principal: CurrentUser
) -> ReadinessService:
    return ReadinessService(session, principal, request.state.trace_id)


def demo(request: Request, session: Database, principal: CurrentUser) -> DemoService:
    return DemoService(session, principal, request.state.trace_id)


@router.get(
    "/readiness-profiles",
    response_model=Page[ReadinessProfileResponse],
    summary="Профили работ",
)
async def list_profiles(
    request: Request, session: Database, principal: CurrentUser
) -> Page[ReadinessProfileResponse]:
    principal.require("readiness.read")
    service = readiness(request, session, principal)
    rows = await service.repo.profiles()
    items = [
        ReadinessProfileResponse.model_validate(await service.profile_view(row))
        for row in rows
    ]
    return Page(items=items, total=len(items), page=1, page_size=max(1, len(items)))


@router.post(
    "/readiness-profiles",
    response_model=ReadinessProfileResponse,
    status_code=201,
    summary="Создать профиль работы",
)
async def create_profile(
    data: ReadinessProfileCreate,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> ReadinessProfileResponse:
    service = readiness(request, session, principal)
    row = await service.create_profile(data)
    return ReadinessProfileResponse.model_validate(await service.profile_view(row))


@router.get(
    "/readiness-profiles/{profile_id}",
    response_model=ReadinessProfileResponse,
    summary="Карточка профиля работы",
)
async def get_profile(
    profile_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> ReadinessProfileResponse:
    principal.require("readiness.read")
    service = readiness(request, session, principal)
    row = await service.repo.profile(profile_id)
    if row is None:
        raise DomainError("not_found", "Профиль не найден", 404)
    return ReadinessProfileResponse.model_validate(await service.profile_view(row))


@router.patch(
    "/readiness-profiles/{profile_id}",
    response_model=ReadinessProfileResponse,
    summary="Изменить профиль работы",
)
async def patch_profile(
    profile_id: UUID,
    data: ReadinessProfilePatch,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> ReadinessProfileResponse:
    service = readiness(request, session, principal)
    row = await service.patch_profile(profile_id, data)
    return ReadinessProfileResponse.model_validate(await service.profile_view(row))


@router.post(
    "/readiness-profiles/{profile_id}/assignments",
    status_code=204,
    summary="Назначить профиль сотрудникам",
)
async def assign_profile(
    profile_id: UUID,
    data: ReadinessAssignment,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> None:
    await readiness(request, session, principal).assign(profile_id, data.employee_ids)


@router.get(
    "/employees/{employee_id}/readiness",
    response_model=list[ReadinessAssessment],
    summary="Готовность сотрудника",
)
@router.get(
    "/employees/{employee_id}/readiness-plan",
    response_model=list[ReadinessAssessment],
    summary="Маршрут готовности",
)
async def employee_readiness(
    employee_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> list[ReadinessAssessment]:
    service = readiness(request, session, principal)
    assignments = await service.repo.assignments(employee_id)
    return [await service.assess(employee_id, item.profile_id) for item in assignments]


@router.get(
    "/readiness-dashboard",
    response_model=ReadinessDashboard,
    summary="Матрица готовности",
)
async def dashboard(
    request: Request,
    session: Database,
    principal: CurrentUser,
    department_id: UUID | None = None,
    profile_id: UUID | None = None,
    status: str | None = Query(None, pattern="^(ready|warning|blocked|planned)$"),
    expires_within_days: int | None = Query(None, ge=0, le=365),
) -> ReadinessDashboard:
    service = readiness(request, session, principal)
    principal.require("readiness.read")
    rows = []
    for assignment in await service.repo.assignments():
        employee = await service.repo.employee(assignment.employee_id)
        if employee is None:
            continue
        if principal.scope == "own" and principal.employee_id != employee.id:
            continue
        if (
            principal.scope == "departments"
            and employee.department_id not in principal.departments
        ):
            continue
        assessment = await service.assess(assignment.employee_id, assignment.profile_id)
        if department_id and assessment.department_id != department_id:
            continue
        if profile_id and assessment.profile_id != profile_id:
            continue
        if status and assessment.status != status:
            continue
        if expires_within_days is not None:
            threshold = utcnow() + timedelta(days=expires_within_days)
            if not any(
                item.valid_until is not None and item.valid_until <= threshold
                for item in assessment.requirements
            ):
                continue
        rows.append(assessment)
    counts = {
        key: sum(item.status == key for item in rows)
        for key in ("ready", "warning", "blocked", "planned")
    }
    return ReadinessDashboard(items=rows, total=len(rows), **counts)


@router.post(
    "/demo-runs",
    response_model=DemoRunResponse,
    status_code=201,
    summary="Запустить автодемонстрацию",
)
async def create_demo(
    data: DemoRunCreate, request: Request, session: Database, principal: CurrentUser
) -> DemoRunResponse:
    return DemoRunResponse.model_validate(
        await demo(request, session, principal).create(data.scenario)
    )


@router.get(
    "/demo-runs/{run_id}",
    response_model=DemoRunResponse,
    summary="Состояние автодемонстрации",
)
async def get_demo(
    run_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> DemoRunResponse:
    return DemoRunResponse.model_validate(
        await demo(request, session, principal).get(run_id)
    )


@router.post(
    "/demo-runs/{run_id}/steps/{step}/execute",
    response_model=DemoStepResponse,
    summary="Выполнить шаг автодемонстрации",
)
async def execute_demo(
    run_id: UUID, step: int, request: Request, session: Database, principal: CurrentUser
) -> DemoStepResponse:
    return await demo(request, session, principal).execute(run_id, step)


@router.post(
    "/demo-runs/{run_id}/reset",
    response_model=DemoRunResponse,
    summary="Сбросить автодемонстрацию",
)
async def reset_demo(
    run_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> DemoRunResponse:
    return DemoRunResponse.model_validate(
        await demo(request, session, principal).reset(run_id)
    )


@router.post(
    "/demo-runs/{run_id}/finish",
    response_model=DemoRunResponse,
    summary="Завершить автодемонстрацию",
)
async def finish_demo(
    run_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> DemoRunResponse:
    return DemoRunResponse.model_validate(
        await demo(request, session, principal).finish(run_id)
    )


@router.post(
    "/demo-runs/{run_id}/cleanup",
    response_model=DemoRunResponse,
    summary="Явно удалить данные своего демонстрационного запуска",
)
async def cleanup_demo(
    run_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> DemoRunResponse:
    return DemoRunResponse.model_validate(
        await demo(request, session, principal).cleanup(run_id)
    )
