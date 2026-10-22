import asyncio
import getpass
import sys
from uuid import uuid4

from app.core.config import Settings
from app.core.permissions import RoleName
from app.db.session import create_database
from app.schemas.identity import UserCreate
from app.services.identity import IdentityService


async def create(login: str, password: str) -> None:
    settings = Settings()  # type: ignore[call-arg]
    engine, sessions = create_database(settings.database_url)
    try:
        async with sessions() as session, session.begin():
            await IdentityService(session, str(uuid4())).create(
                UserCreate(
                    login=login,
                    password=password,
                    roles=[RoleName.ADMIN],
                    scope="organization",
                ),
                None,
            )
    finally:
        await engine.dispose()


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    login = input("Логин администратора: ").strip()
    password = getpass.getpass("Временный пароль (не менее 12 символов): ")
    if password != getpass.getpass("Повторите пароль: "):
        sys.exit("Пароли не совпадают")
    if len(password) < 12:
        sys.exit("Пароль должен содержать не менее 12 символов")
    try:
        asyncio.run(create(login, password))
    except Exception:
        sys.exit(
            "Создание не выполнено. Проверьте логин, конфигурацию и доступность БД."
        )
    print("Администратор создан. При первом входе потребуется смена пароля.")


if __name__ == "__main__":
    main()
