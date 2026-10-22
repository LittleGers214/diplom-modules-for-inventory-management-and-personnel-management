import math
from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.core.security import digest, hash_password, random_token, verify_password
from app.db.base import utcnow
from app.db.models.identity import LoginAttempt, Session, User
from app.repositories.identity import IdentityRepository
from app.schemas.common import ListQuery, Page
from app.schemas.identity import UserCreate, UserPatch, UserResponse
from app.services.audit import record


class IdentityService:
    def __init__(self, session: AsyncSession, trace_id: str) -> None:
        self.session = session
        self.repo = IdentityRepository(session)
        self.trace = trace_id

    async def login(
        self, login: str, password: str, ip: str, dummy_hash: str
    ) -> tuple[str, str, bool] | DomainError:
        account = digest(login.strip().lower())
        address = digest(ip)
        for key in sorted(["login:" + account, "ip:" + address]):
            await self.repo.lock(key)
        now = utcnow()
        failed, attempts = await self.repo.attempts(
            account, address, now - timedelta(minutes=30)
        )
        recent = [t for t in attempts if t > now - timedelta(minutes=15)]
        # The fifth failure starts a fixed 15-minute account lockout.
        lock_end = None
        for index, instant in enumerate(failed):
            if lock_end is not None and instant < lock_end:
                continue
            window = [
                t for t in failed[: index + 1] if t > instant - timedelta(minutes=15)
            ]
            if len(window) >= 5:
                lock_end = instant + timedelta(minutes=15)
        if (lock_end and lock_end > now) or len(recent) >= 30:
            until = max(
                [now]
                + ([lock_end] if lock_end else [])
                + ([recent[-30] + timedelta(minutes=15)] if len(recent) >= 30 else [])
            )
            record(
                self.session,
                actor=None,
                action="login.denied",
                trace_id=self.trace,
                result="rate_limited",
            )
            return DomainError(
                "rate_limited",
                "Повторите вход позднее",
                429,
                max(1, math.ceil((until - now).total_seconds())),
            )
        user = await self.repo.by_login(login.strip().lower())
        if user:
            await self.repo.lock("identity:" + str(user.id))
            await self.repo.refresh(user)
        valid = await run_in_threadpool(
            verify_password, password, user.password_hash if user else dummy_hash
        )
        success = bool(user and user.is_active and valid)
        await self.repo.save(
            LoginAttempt(account_hash=account, ip_hash=address, success=success)
        )
        record(
            self.session,
            actor=user.id if user else None,
            action="login" if success else "login.denied",
            trace_id=self.trace,
            result="success" if success else "denied",
        )
        if not success or user is None:
            return DomainError("invalid_credentials", "Неверный логин или пароль", 401)
        token, csrf = random_token(), random_token()
        await self.repo.save(
            Session(
                token_hash=digest(token),
                csrf_hash=digest(csrf),
                user_id=user.id,
                created_at=now,
                last_seen_at=now,
            )
        )
        return token, csrf, user.must_change_password

    async def authenticate(self, token: str) -> Principal:
        session = await self.repo.session_by_hash(digest(token))
        if session is None:
            raise DomainError("unauthorized", "Требуется вход", 401)
        await self.repo.lock("identity:" + str(session.user_id))
        session = await self.repo.session_by_hash(digest(token))
        if session is None:
            raise DomainError("unauthorized", "Сеанс отозван", 401)
        user = await self.repo.by_id(session.user_id)
        now = utcnow()
        if (
            user is None
            or not user.is_active
            or now >= session.created_at + timedelta(hours=12)
            or now >= session.last_seen_at + timedelta(minutes=30)
        ):
            raise DomainError("unauthorized", "Сеанс недействителен", 401)
        session.last_seen_at = now
        return await self.repo.principal(user, session)

    async def logout(self, principal: Principal) -> None:
        session = await self.repo.session_by_hash(principal.session_hash)
        if session:
            await self.repo.delete_session(session)
        record(
            self.session, actor=principal.user_id, action="logout", trace_id=self.trace
        )

    async def refresh_csrf(self, principal: Principal) -> str:
        session = await self.repo.session_by_hash(principal.session_hash)
        if session is None:
            raise DomainError("unauthorized", "Сеанс отозван", 401)
        token = random_token()
        session.csrf_hash = digest(token)
        record(
            self.session,
            actor=principal.user_id,
            action="session.csrf_refreshed",
            trace_id=self.trace,
        )
        return token

    async def change_password(
        self, principal: Principal, current: str, password: str
    ) -> None:
        user = await self.repo.by_id(principal.user_id)
        assert user is not None
        if not await run_in_threadpool(verify_password, current, user.password_hash):
            raise DomainError("invalid_credentials", "Неверный текущий пароль", 403)
        user.password_hash = await run_in_threadpool(hash_password, password)
        user.must_change_password = False
        user.version += 1
        await self.repo.revoke(user.id)
        record(
            self.session,
            actor=user.id,
            action="password.changed",
            trace_id=self.trace,
            object_type="users",
            object_id=user.id,
        )

    async def validate_access(self, scope: str, departments: list[UUID]) -> None:
        if (scope == "departments") != bool(departments):
            raise DomainError(
                "invalid_scope",
                "Подразделения требуются только для области departments",
                422,
            )
        for department_id in sorted(set(departments)):
            department = await self.repo.department_for_update(department_id)
            if department is None or not department.is_active:
                raise DomainError("invalid_reference", "Подразделение недоступно", 409)

    async def view(self, user: User) -> UserResponse:
        return UserResponse(
            id=user.id,
            created_at=user.created_at,
            updated_at=user.updated_at,
            version=user.version,
            is_active=user.is_active,
            login=user.login,
            must_change_password=user.must_change_password,
            scope=user.scope,
            roles=await self.repo.roles(user.id),
            department_ids=await self.repo.scopes(user.id),
        )

    async def create(self, data: UserCreate, actor: UUID | None) -> UserResponse:
        if "administrator" in data.roles and data.scope != "organization":
            raise DomainError(
                "invalid_scope", "Администратор имеет область организации", 422
            )
        await self.validate_access(data.scope, data.department_ids)
        user = User(
            login=data.login,
            password_hash=await run_in_threadpool(
                hash_password, data.password.get_secret_value()
            ),
            scope=data.scope,
        )
        await self.repo.save(user)
        await self.repo.replace_access(user.id, list(data.roles), data.department_ids)
        result = await self.view(user)
        record(
            self.session,
            actor=actor,
            action="users.created",
            trace_id=self.trace,
            object_type="users",
            object_id=user.id,
            after=result.model_dump(mode="json"),
        )
        return result

    async def update(self, user_id: UUID, data: UserPatch, actor: UUID) -> UserResponse:
        await self.repo.lock("identity:" + str(user_id))
        user = await self.repo.by_id(user_id)
        if user is None:
            raise DomainError("not_found", "Пользователь не найден", 404)
        if data.version != user.version:
            raise DomainError("version_conflict", "Перечитайте запись")
        before = (await self.view(user)).model_dump(mode="json")
        roles: list[str] = (
            [str(role) for role in data.roles]
            if data.roles is not None
            else await self.repo.roles(user.id)
        )
        departments = (
            data.department_ids
            if data.department_ids is not None
            else await self.repo.scopes(user.id)
        )
        scope = data.scope if data.scope is not None else user.scope
        if "administrator" in roles and scope != "organization":
            raise DomainError(
                "invalid_scope", "Администратор имеет область организации", 422
            )
        await self.validate_access(scope, departments)
        await self.repo.replace_access(user.id, roles, departments)
        user.scope = scope
        if data.is_active is not None:
            user.is_active = data.is_active
            if not user.is_active:
                await self.repo.revoke(user.id)
        user.version += 1
        await self.repo.flush()
        result = await self.view(user)
        record(
            self.session,
            actor=actor,
            action="users.updated",
            trace_id=self.trace,
            object_type="users",
            object_id=user.id,
            before=before,
            after=result.model_dump(mode="json"),
        )
        return result

    async def reset_password(self, user_id: UUID, password: str, actor: UUID) -> None:
        await self.repo.lock("identity:" + str(user_id))
        user = await self.repo.by_id(user_id)
        if user is None:
            raise DomainError("not_found", "Пользователь не найден", 404)
        user.password_hash = await run_in_threadpool(hash_password, password)
        user.must_change_password = True
        user.version += 1
        await self.repo.revoke(user.id)
        record(
            self.session,
            actor=actor,
            action="password.reset",
            trace_id=self.trace,
            object_type="users",
            object_id=user.id,
        )

    async def list_users(self, query: ListQuery) -> Page[UserResponse]:
        rows, total = await self.repo.list_users(query)
        return Page(
            items=[await self.view(user) for user in rows],
            total=total,
            page=query.page,
            page_size=query.page_size,
        )
