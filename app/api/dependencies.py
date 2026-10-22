import secrets
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.core.security import digest
from app.services.directory import DirectoryService
from app.services.identity import IdentityService


async def database(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        async with session.begin():
            yield session


Database = Annotated[AsyncSession, Depends(database)]


async def current_user(request: Request, session: Database) -> Principal:
    principal = await IdentityService(session, request.state.trace_id).authenticate(
        request.cookies.get("session", "")
    )
    request.state.actor = principal.user_id
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_origin(request)
        if not secrets.compare_digest(
            digest(request.headers.get("X-CSRF-Token", "")), principal.csrf_hash
        ):
            raise DomainError("csrf_failed", "Неверный CSRF-токен", 403)
    allowed = {
        "/api/v1/me",
        "/api/v1/auth/logout",
        "/api/v1/auth/password",
        "/api/v1/auth/session-csrf",
    }
    if principal.must_change_password and request.url.path not in allowed:
        raise DomainError(
            "password_change_required", "Необходимо сменить временный пароль", 403
        )
    return principal


def check_origin(request: Request) -> None:
    if request.headers.get("origin") not in request.app.state.settings.allowed_origins:
        raise DomainError("origin_forbidden", "Origin не разрешён", 403)


CurrentUser = Annotated[Principal, Depends(current_user)]


async def directory_service(
    request: Request, session: Database, principal: CurrentUser
) -> DirectoryService:
    return DirectoryService(session, principal, request.state.trace_id)
