from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.db.models.directory import (
    AdmissionType,
    AssetCategory,
    Department,
    Employee,
)
from app.repositories.directory import (
    DirectoryModel,
    DirectoryRecord,
    DirectoryRepository,
)
from app.repositories.identity import IdentityRepository
from app.schemas.common import ListQuery
from app.services.audit import record


def snapshot(entity: DirectoryRecord) -> dict[str, object]:
    return {
        column.key: str(getattr(entity, column.key))
        if isinstance(getattr(entity, column.key), UUID)
        else getattr(entity, column.key)
        for column in entity.__table__.columns
        if column.key not in ("created_at", "updated_at")
    }


class DirectoryService:
    def __init__(
        self, session: AsyncSession, principal: Principal, trace_id: str
    ) -> None:
        self.session = session
        self.principal = principal
        self.trace = trace_id
        self.repo = DirectoryRepository(session)

    async def get(self, model: DirectoryModel, record_id: UUID) -> DirectoryRecord:
        self.principal.require("directory.read")
        entity = await self.repo.get(model, record_id, self.principal)
        if entity is None:
            raise DomainError("not_found", "Запись не найдена", 404)
        return entity

    async def list(
        self, model: DirectoryModel, query: ListQuery
    ) -> tuple[list[DirectoryRecord], int]:
        self.principal.require("directory.read")
        return await self.repo.list(model, self.principal, query)

    async def validate(
        self, entity: DirectoryRecord, changed: set[str], creating: bool
    ) -> None:
        references: tuple[tuple[str, DirectoryModel], ...] = (
            ("parent_id", Department),
            ("department_id", Department),
            ("category_id", AssetCategory),
            ("admission_type_id", AdmissionType),
        )
        reactivating = "is_active" in changed and entity.is_active
        for field, model in references:
            ref = getattr(entity, field, None)
            if ref and (creating or field in changed or reactivating):
                target = await self.repo.get(model, ref, self.principal)
                if target is None or not target.is_active:
                    raise DomainError(
                        "invalid_reference",
                        "Связанная запись недоступна или архивирована",
                    )
        if (
            isinstance(entity, Employee)
            and entity.user_id
            and (creating or "user_id" in changed or reactivating)
        ):
            user = await IdentityRepository(self.session).by_id(entity.user_id)
            if user is None or not user.is_active:
                raise DomainError("invalid_reference", "Учётная запись недоступна")
        if isinstance(entity, Department):
            seen = {entity.id}
            parent_id = entity.parent_id
            while parent_id:
                if parent_id in seen:
                    raise DomainError(
                        "department_cycle", "Цикл в иерархии подразделений запрещён"
                    )
                seen.add(parent_id)
                parent = await self.repo.get(Department, parent_id)
                parent_id = parent.parent_id if isinstance(parent, Department) else None
        if not entity.is_active and await self.repo.active_dependents(entity):
            raise DomainError(
                "active_references",
                "Сначала архивируйте или перенесите активные зависимые записи",
            )
        if self.principal.scope != "organization":
            target_department = (
                entity.id
                if isinstance(entity, Department)
                else getattr(entity, "department_id", None)
            )
            if (
                target_department
                and target_department not in self.principal.departments
            ):
                raise DomainError("forbidden", "Подразделение вне области доступа", 403)

    async def create(self, model: DirectoryModel, data: BaseModel) -> DirectoryRecord:
        self.principal.require("directory.write")
        await self.repo.lock_changes()
        entity = model(**data.model_dump())
        # Defaults are assigned before checking references, not at INSERT time.
        from uuid import uuid4

        entity.id = uuid4()
        entity.is_active = True
        await self.validate(entity, set(data.model_fields_set), True)
        await self.repo.save(entity)
        self.audit(entity, "created", {})
        return entity

    async def update(
        self, model: DirectoryModel, record_id: UUID, data: BaseModel
    ) -> DirectoryRecord:
        self.principal.require("directory.write")
        await self.repo.lock_changes()
        entity = await self.get(model, record_id)
        values = data.model_dump(exclude_unset=True)
        if values.pop("version") != entity.version:
            raise DomainError(
                "version_conflict", "Запись изменена. Перечитайте карточку"
            )
        before = snapshot(entity)
        for key, value in values.items():
            if value is None and key not in ("parent_id", "user_id", "portrait_key"):
                raise DomainError(
                    "invalid_field", "Обязательное поле не может быть null", 422
                )
            setattr(entity, key, value)
        with self.session.no_autoflush:
            await self.validate(entity, set(values), False)
        entity.version += 1
        await self.repo.flush()
        self.audit(entity, "updated", before)
        return entity

    def audit(
        self, entity: DirectoryRecord, action: str, before: dict[str, object]
    ) -> None:
        department = (
            entity.id
            if isinstance(entity, Department)
            else getattr(entity, "department_id", None)
        )
        record(
            self.session,
            actor=self.principal.user_id,
            action=f"{entity.__tablename__}.{action}",
            trace_id=self.trace,
            object_type=entity.__tablename__,
            object_id=entity.id,
            before=before,
            after=snapshot(entity),
            department_id=department,
        )
