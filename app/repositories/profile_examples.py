from typing import TypeVar, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Entity

T = TypeVar("T", bound=Entity)


class ProfileExamplesRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(self, model: type[T], **fields: object) -> T | None:
        return cast(
            T | None,
            await self.session.scalar(
                select(model).where(
                    *(getattr(model, key) == value for key, value in fields.items())
                )
            ),
        )
