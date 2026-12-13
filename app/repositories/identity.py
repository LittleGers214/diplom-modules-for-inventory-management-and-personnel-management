from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.db.models.directory import Department, Employee
from app.db.models.identity import LoginAttempt, Session, User, UserRole, UserScope
from app.schemas.common import ListQuery


class IdentityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, entity: User | Session | LoginAttempt) -> None:
        self.session.add(entity)
        await self.session.flush()

    async def flush(self) -> None:
        await self.session.flush()

    async def refresh(self, user: User) -> None:
        await self.session.refresh(user)

    async def delete_session(self, session: Session) -> None:
        await self.session.delete(session)

    async def department_for_update(self, department_id: UUID) -> Department | None:
        return (
            await self.session.scalars(
                select(Department)
                .where(Department.id == department_id)
                .with_for_update()
            )
        ).one_or_none()

    async def lock(self, key: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": key},
        )

    async def by_login(self, login: str) -> User | None:
        return (
            await self.session.scalars(
                select(User).where(func.lower(User.login) == login)
            )
        ).one_or_none()

    async def by_id(self, user_id: UUID) -> User | None:
        return (
            await self.session.scalars(select(User).where(User.id == user_id))
        ).one_or_none()

    async def list_users(self, query: ListQuery) -> tuple[list[User], int]:
        statement = select(User)
        if query.q:
            statement = statement.where(User.login.icontains(query.q, autoescape=True))
        if query.is_active is not None:
            statement = statement.where(User.is_active == query.is_active)
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        order = User.login if query.sort.lstrip("-") == "name" else User.created_at
        rows = await self.session.scalars(
            statement.order_by(
                order.desc() if query.sort.startswith("-") else order, User.id
            )
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows), total or 0

    async def session_by_hash(self, token_hash: str) -> Session | None:
        return (
            await self.session.scalars(
                select(Session)
                .where(Session.token_hash == token_hash)
                .execution_options(populate_existing=True)
            )
        ).one_or_none()

    async def roles(self, user_id: UUID) -> list[str]:
        return list(
            await self.session.scalars(
                select(UserRole.role).where(UserRole.user_id == user_id)
            )
        )

    async def scopes(self, user_id: UUID) -> list[UUID]:
        return list(
            await self.session.scalars(
                select(UserScope.department_id).where(UserScope.user_id == user_id)
            )
        )

    async def replace_access(
        self, user_id: UUID, roles: list[str], departments: list[UUID]
    ) -> None:
        await self.session.execute(delete(UserRole).where(UserRole.user_id == user_id))
        await self.session.execute(
            delete(UserScope).where(UserScope.user_id == user_id)
        )
        self.session.add_all([UserRole(user_id=user_id, role=r) for r in set(roles)])
        self.session.add_all(
            [UserScope(user_id=user_id, department_id=d) for d in set(departments)]
        )

    async def revoke(self, user_id: UUID) -> None:
        await self.session.execute(delete(Session).where(Session.user_id == user_id))

    async def attempts(
        self, account: str, ip: str, since: datetime
    ) -> tuple[list[datetime], list[datetime]]:
        failed = list(
            await self.session.scalars(
                select(LoginAttempt.created_at)
                .where(
                    LoginAttempt.account_hash == account,
                    LoginAttempt.success.is_(False),
                    LoginAttempt.created_at > since,
                )
                .order_by(LoginAttempt.created_at)
            )
        )
        requests = list(
            await self.session.scalars(
                select(LoginAttempt.created_at)
                .where(LoginAttempt.ip_hash == ip, LoginAttempt.created_at > since)
                .order_by(LoginAttempt.created_at)
            )
        )
        return failed, requests

    async def principal(self, user: User, session: Session) -> Principal:
        employee = await self.session.scalar(
            select(Employee).where(
                Employee.user_id == user.id, Employee.is_active.is_(True)
            )
        )
        return Principal(
            user.id,
            user.login,
            frozenset(await self.roles(user.id)),
            user.scope,
            frozenset(await self.scopes(user.id)),
            employee.id if employee else None,
            employee.department_id if employee else None,
            user.must_change_password,
            session.token_hash,
            session.csrf_hash,
            portrait_key=employee.portrait_key if employee else None,
        )
