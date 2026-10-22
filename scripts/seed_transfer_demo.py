import asyncio
import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from app.core.config import Settings
from app.core.permissions import RoleName
from app.db.base import utcnow
from app.db.models.assets import Asset, AssetTransfer
from app.db.models.directory import AssetCategory, Department, Employee, Location
from app.db.models.identity import User
from app.db.session import create_database
from app.schemas.identity import UserCreate
from app.services.identity import IdentityService


async def first(session, model, **values):
    conditions = [getattr(model, key) == value for key, value in values.items()]
    return (await session.scalars(select(model).where(*conditions))).one_or_none()


async def user(session, login: str, password: str, role: RoleName) -> User:
    existing = await first(session, User, login=login)
    if existing is not None:
        return existing
    created = await IdentityService(session, str(uuid4())).create(
        UserCreate(
            login=login,
            password=password,
            roles=[role],
            scope="organization" if role == RoleName.ASSET_MANAGER else "own",
        ),
        None,
    )
    created.must_change_password = False
    return created


async def main() -> None:
    password = os.environ["DEMO_MOL_PASSWORD"]
    settings = Settings()  # type: ignore[call-arg]
    engine, sessions = create_database(settings.database_url)
    async with sessions() as session, session.begin():
        if await first(session, Asset, inventory_number="DEMO-MOL-001"):
            print("Демонстрационные передачи уже созданы.")
            return
        mol = await user(session, "mol-sklad", password, RoleName.ASSET_MANAGER)
        receiver = await user(session, "mol-ceh", password, RoleName.EMPLOYEE)
        source = Department(code="DEMO-WH", name="Центральный склад", is_active=True)
        target = Department(code="DEMO-EL", name="Электроцех", is_active=True)
        session.add_all([source, target])
        await session.flush()
        warehouse = Location(
            code="DEMO-WH-01",
            name="Зона выдачи",
            department_id=source.id,
            is_active=True,
        )
        workshop = Location(
            code="DEMO-EL-01",
            name="Участок электриков",
            department_id=target.id,
            is_active=True,
        )
        category = AssetCategory(
            name="Демонстрационное оборудование",
            description="Примеры работы МОЛ",
            is_active=True,
        )
        session.add_all([warehouse, workshop, category])
        await session.flush()
        source_employee = Employee(
            personnel_number="DEMO-MOL-01",
            full_name="Соколова Мария Андреевна",
            position="Материально ответственное лицо склада",
            department_id=source.id,
            user_id=mol.id,
            is_active=True,
        )
        target_employee = Employee(
            personnel_number="DEMO-MOL-02",
            full_name="Петров Пётр Сергеевич",
            position="Электромонтёр",
            department_id=target.id,
            user_id=receiver.id,
            is_active=True,
        )
        session.add_all([source_employee, target_employee])
        await session.flush()
        accepted_asset = Asset(
            name="Ноутбук для диагностики",
            category_id=category.id,
            inventory_number="DEMO-MOL-001",
            barcode="AST-9000000001",
            registered_at=date.today(),
            department_id=target.id,
            location_id=workshop.id,
            responsible_employee_id=target_employee.id,
            status="in_use",
            serial_number="DEMO-DIAG-001",
            description="Сценарий 1: получатель подтвердил комплектность",
            purchase_cost=Decimal("95000.00"),
            currency="RUB",
            purchased_at=date.today(),
            is_active=True,
        )
        rejected_asset = Asset(
            name="Выпрямитель сварочный ВДМ-1201М",
            category_id=category.id,
            inventory_number="DEMO-MOL-002",
            barcode="AST-9000000002",
            registered_at=date.today(),
            department_id=source.id,
            location_id=warehouse.id,
            responsible_employee_id=source_employee.id,
            status="stored",
            serial_number="VDM-1201M-DEMO",
            description="Сценарий 2: получатель выявил повреждение и отказался",
            purchase_cost=Decimal("240000.00"),
            currency="RUB",
            purchased_at=date.today(),
            is_active=True,
        )
        session.add_all([accepted_asset, rejected_asset])
        await session.flush()
        now = utcnow()
        session.add_all(
            [
                AssetTransfer(
                    asset_id=accepted_asset.id,
                    from_department_id=source.id,
                    from_location_id=warehouse.id,
                    from_employee_id=source_employee.id,
                    to_department_id=target.id,
                    to_location_id=workshop.id,
                    to_employee_id=target_employee.id,
                    basis="Заявка ЭЦ-001 на диагностику оборудования",
                    comment="Передан ноутбук, блок питания и сумка",
                    status="accepted",
                    created_by=mol.id,
                    decided_by=receiver.id,
                    decided_at=now,
                    decision_comment="Получено лично, комплектность проверена",
                    is_active=True,
                ),
                AssetTransfer(
                    asset_id=rejected_asset.id,
                    from_department_id=source.id,
                    from_location_id=warehouse.id,
                    from_employee_id=source_employee.id,
                    to_department_id=target.id,
                    to_location_id=workshop.id,
                    to_employee_id=target_employee.id,
                    basis="Заявка ЭЦ-002 на сварочные работы",
                    comment="Выпрямитель подготовлен к выдаче",
                    status="rejected",
                    created_by=mol.id,
                    decided_by=receiver.id,
                    decided_at=now,
                    decision_comment="Повреждён корпус, требуется акт расхождения",
                    is_active=True,
                ),
            ]
        )
    await engine.dispose()
    print("Созданы два сценария МОЛ: принятая и отклонённая передача.")


if __name__ == "__main__":
    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
