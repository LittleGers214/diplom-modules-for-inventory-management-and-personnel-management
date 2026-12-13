from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from app.api.dependencies import CurrentUser, Database, check_origin
from app.core.exceptions import DomainError
from app.core.permissions import permissions
from app.schemas.common import ListQuery, Page
from app.schemas.identity import (
    Login,
    LoginResponse,
    Me,
    PasswordChange,
    PasswordInput,
    UserCreate,
    UserPatch,
    UserResponse,
)
from app.services.identity import IdentityService

router = APIRouter(tags=["Пользователи и сеансы"])


@router.get(
    "/auth/csrf", summary="Получить CSRF для входа", response_model=LoginResponse
)
async def login_csrf(request: Request, response: Response) -> LoginResponse:
    from app.core.security import random_token

    token = random_token()
    response.set_cookie(
        "login_csrf",
        token,
        secure=not request.app.state.settings.local_test_mode,
        httponly=True,
        samesite="lax",
        max_age=600,
    )
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(csrf_token=token, must_change_password=False)


@router.post("/auth/login", response_model=LoginResponse, summary="Вход")
async def login(data: Login, request: Request, response: Response) -> LoginResponse:
    import secrets

    check_origin(request)
    token = request.cookies.get("login_csrf", "")
    if not token or not secrets.compare_digest(
        token, request.headers.get("X-CSRF-Token", "")
    ):
        raise DomainError("csrf_failed", "Получите CSRF-токен перед входом", 403)
    # Login denials and counters must commit before returning their HTTP error.
    async with request.app.state.sessions() as session, session.begin():
        result = await IdentityService(session, request.state.trace_id).login(
            data.login,
            data.password.get_secret_value(),
            request.client.host if request.client else "unknown",
            request.app.state.dummy_hash,
        )
    if isinstance(result, DomainError):
        request.state.login_audited = True
        raise result
    session_token, csrf, temporary = result
    response.set_cookie(
        "session",
        session_token,
        httponly=True,
        secure=not request.app.state.settings.local_test_mode,
        samesite="lax",
        max_age=43200,
    )
    response.delete_cookie("login_csrf")
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(csrf_token=csrf, must_change_password=temporary)


@router.get("/me", response_model=Me, summary="Текущий пользователь")
async def me(principal: CurrentUser) -> Me:
    return Me(
        portrait_key=principal.portrait_key,
        id=principal.user_id,
        login=principal.login,
        roles=sorted(principal.roles),
        permissions=sorted(permissions(principal.roles)),
        scope=principal.scope,
        department_ids=sorted(principal.departments),
        employee_id=principal.employee_id,
        must_change_password=principal.must_change_password,
    )


@router.post("/auth/logout", status_code=204, summary="Завершить текущий сеанс")
async def logout(
    request: Request, response: Response, session: Database, principal: CurrentUser
) -> None:
    await IdentityService(session, request.state.trace_id).logout(principal)
    response.delete_cookie("session")


@router.get(
    "/auth/session-csrf",
    response_model=LoginResponse,
    summary="Обновить CSRF-токен текущего сеанса",
)
async def session_csrf(
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> LoginResponse:
    token = await IdentityService(session, request.state.trace_id).refresh_csrf(
        principal
    )
    return LoginResponse(
        csrf_token=token,
        must_change_password=principal.must_change_password,
    )


@router.post(
    "/auth/password", status_code=204, summary="Сменить пароль и отозвать сеансы"
)
async def change_password(
    data: PasswordChange,
    request: Request,
    response: Response,
    session: Database,
    principal: CurrentUser,
) -> None:
    await IdentityService(session, request.state.trace_id).change_password(
        principal,
        data.current_password.get_secret_value(),
        data.password.get_secret_value(),
    )
    response.delete_cookie("session")


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=201,
    summary="Создать пользователя",
)
async def create_user(
    data: UserCreate, request: Request, session: Database, principal: CurrentUser
) -> UserResponse:
    principal.require("users.manage")
    return await IdentityService(session, request.state.trace_id).create(
        data, principal.user_id
    )


@router.get("/users", response_model=Page[UserResponse], summary="Список пользователей")
async def list_users(
    request: Request,
    session: Database,
    principal: CurrentUser,
    query: Annotated[ListQuery, Query()],
) -> Page[UserResponse]:
    principal.require("users.manage")
    return await IdentityService(session, request.state.trace_id).list_users(query)


@router.patch(
    "/users/{user_id}",
    response_model=UserResponse,
    summary="Роли, область доступа и блокировка",
)
async def update_user(
    user_id: UUID,
    data: UserPatch,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> UserResponse:
    principal.require("users.manage")
    return await IdentityService(session, request.state.trace_id).update(
        user_id, data, principal.user_id
    )


@router.post(
    "/users/{user_id}/password-reset",
    status_code=204,
    summary="Выдать временный пароль",
)
async def reset_password(
    user_id: UUID,
    data: PasswordInput,
    request: Request,
    session: Database,
    principal: CurrentUser,
) -> None:
    principal.require("users.manage")
    await IdentityService(session, request.state.trace_id).reset_password(
        user_id, data.password.get_secret_value(), principal.user_id
    )
