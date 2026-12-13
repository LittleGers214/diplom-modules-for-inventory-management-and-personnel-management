"""Create the admission examples once, without resetting existing progress."""

import argparse
import asyncio
import sys
from uuid import uuid4

from app.core.config import Settings
from app.core.permissions import Principal
from app.db.session import create_database
from app.repositories.identity import IdentityRepository
from app.services.profile_examples import create_profile_examples
from app.services.qualification_examples import create_qualification_examples


async def seed(login: str) -> None:
    settings = Settings()  # type: ignore[call-arg]
    engine, sessions = create_database(settings.database_url)
    try:
        async with sessions() as session, session.begin():
            repo = IdentityRepository(session)
            user = await repo.by_login(login)
            if user is None or not user.is_active:
                raise ValueError("Активная учётная запись администратора не найдена")
            principal = Principal(
                user_id=user.id,
                login=user.login,
                roles=frozenset(await repo.roles(user.id)),
                scope=user.scope,
                departments=frozenset(await repo.scopes(user.id)),
                employee_id=None,
                own_department_id=None,
                must_change_password=user.must_change_password,
                session_hash="",
                csrf_hash="",
            )
            await create_profile_examples(session, principal, str(uuid4()))
            await create_qualification_examples(session, principal, str(uuid4()))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--login", required=True)
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(seed(args.login))
