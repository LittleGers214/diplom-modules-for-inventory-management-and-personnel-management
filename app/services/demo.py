# ruff: noqa: E501

from datetime import timedelta
from uuid import UUID, uuid5

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal
from app.db.base import utcnow
from app.db.models.readiness import DemoRun, DemoRunResource
from app.schemas.readiness import DemoRunResponse, DemoStepResponse
from app.services.audit import record
from app.services.demo_data import DemoDataService
from app.services.demo_relocation import RelocationDemoData

STEPS = {
    "relocation": [
        (
            "Стенд в цехе",
            "Петров — МОЛ электроцеха. Номер и метка постоянные; кладовщик не становится МОЛ при хранении.",
            "asset-registry",
        ),
        (
            "Петров оформляет заявку",
            "Отправитель — МОЛ цеха, получатель — Иванов на складе. До приёмки фактическое место остаётся в цехе.",
            "asset-transfers",
        ),
        (
            "Сверка метки на складе",
            "В автопоказе используется сохранённый код стенда, а не камера. Сверка карточки сама по себе не подтверждает получение.",
            "asset-transfers",
        ),
        (
            "Иванов принимает стенд",
            "Штатная команда проверяет получателя и метку. Только теперь место меняется на склад. Ответственность остаётся за Петровым.",
            "asset-registry",
        ),
        (
            "Накладная и уведомления",
            "Сформирована накладная. Обе стороны получили внутреннее уведомление. Подписи «Передал / Принял» не означают смену МОЛ.",
            "asset-transfers",
        ),
        (
            "Иванов оформляет возврат",
            "Теперь отправитель — кладовщик, получатель — Петров. До подтверждения стенд по-прежнему на складе.",
            "asset-transfers",
        ),
        (
            "Сверка той же метки в цехе",
            "Новый штрихкод не создаётся. В автопоказе используется прежняя метка, после сверки требуется отдельная приёмка.",
            "asset-transfers",
        ),
        (
            "Петров подтверждает возврат",
            "Место изменилось на участок диагностики. МОЛ и подразделение учёта остаются прежними в обоих направлениях.",
            "asset-registry",
        ),
        (
            "Документы возврата",
            "Вторая накладная фиксирует возврат. Первая передача и её документ сохранены в истории.",
            "asset-transfers",
        ),
        (
            "Цех → склад → цех",
            "Два подтверждённых перемещения, две накладные, один постоянный номер и один МОЛ. Получатель не назначается фактическим пользователем автоматически.",
            "asset-registry",
        ),
    ],
    "inventory_quick": [
        (
            "Демонстрационная проверка",
            "Упрощённый показ: решения и утверждение комиссии не выполняются.",
            "inventories",
        ),
        (
            "Снимок имущества",
            "Фиксируем исходные сведения демонстрационного объекта.",
            "inventories",
        ),
        ("Сканирование", "Сохраняем демонстрационное наблюдение.", "inventories"),
        ("Расхождения", "Сохраняем расхождения без решения комиссии.", "inventories"),
        (
            "Демонстрационный отчёт",
            "DOCX и PDF помечены как демонстрационные и не утверждённые комиссией.",
            "inventories",
        ),
    ],
    "assets": [
        (
            "Заявка подразделения",
            "Подразделение запрашивает оборудование. Склад видит основание, получателя и требуемый объект.",
            "asset-transfers",
        ),
        (
            "Проверка склада",
            "Система проверяет наличие объекта, его статус и обязательные допуски получателя.",
            "asset-registry",
        ),
        (
            "Передача материальной ответственности",
            "Склад оформляет передачу на МОЛ цеха. Именно МОЛ отвечает за сохранность имущества.",
            "asset-transfers",
        ),
        (
            "Приёмка МОЛ",
            "МОЛ подтверждает получение. После подтверждения меняются подразделение, место и ответственный.",
            "asset-transfers",
        ),
        (
            "Накладная сформирована",
            "По принятой передаче система формирует накладную и сохраняет номера документов.",
            "asset-transfers",
        ),
        (
            "Выдача работнику",
            "МОЛ назначает фактического пользователя. Работник пользуется оборудованием без переноса ответственности.",
            "asset-transfers",
        ),
        (
            "Карточка имущества обновлена",
            "В карточке одновременно видны МОЛ, фактический пользователь, место и вся история движения.",
            "asset-registry",
        ),
        (
            "Алгоритм передачи завершён",
            "Заявка, решения сторон, накладная и изменения карточки сохранены в журнале аудита.",
            "audit",
        ),
    ],
    "inventory": [
        (
            "Создание инвентаризации",
            "Председатель задаёт область, места, сроки, основание и состав комиссии.",
            "inventories",
        ),
        (
            "Фиксация снимка",
            "При открытии сервер сохраняет неизменяемый снимок имущества и блокирует операции выбранной области.",
            "inventories",
        ),
        (
            "Обход и сканирование",
            "Аудитор сканирует метки камерой, USB-сканером или вручную. Повторные запросы не создают дубли.",
            "inventories",
        ),
        (
            "Фотоподтверждения",
            "Для повреждения, неизвестной метки и конфликта места система требует фотографию.",
            "inventories",
        ),
        (
            "Расчёт расхождений",
            "После завершения обхода система рассчитывает признаки D01–D09, не удаляя исходные наблюдения.",
            "inventories",
        ),
        (
            "Решения комиссии",
            "Комиссия разбирает каждое расхождение. Неразрешённые D08 и D09 блокируют отправку.",
            "inventories",
        ),
        (
            "Независимое утверждение",
            "Участник обхода не может утвердить собственный результат; итог принимает отдельный согласующий.",
            "inventories",
        ),
        (
            "Итоговый отчёт",
            "Из зафиксированной версии формируются одинаковые по данным DOCX и PDF с шапкой и расхождениями.",
            "inventories",
        ),
        (
            "Аналитика проверки",
            "Диаграммы показывают покрытие, найденные объекты, расхождения и время работы комиссии.",
            "analytics",
        ),
    ],
    "processes": [
        (
            "Профиль работы сотрудника",
            "Для должности задаются обязательные допуски и категории необходимого оборудования.",
            "readiness",
        ),
        (
            "Объяснимая проверка",
            "Система показывает отсутствующий допуск и объясняет, почему сотрудник пока не готов.",
            "readiness",
        ),
        (
            "Подбор обучения",
            "Алгоритм исключает заполненные, пересекающиеся и недоступные мероприятия и выбирает ближайшее.",
            "events",
        ),
        (
            "Запись на мероприятие",
            "Место закрепляется за сотрудником, а статус готовности меняется на «Запланировано».",
            "my-events",
        ),
        (
            "Результат обучения",
            "Координатор фиксирует успешный результат экзамена или обучения.",
            "results",
        ),
        (
            "Автоматический допуск",
            "По успешному результату создаётся один допуск с основанием и сроком действия.",
            "admission-records",
        ),
        (
            "Готовность подтверждена",
            "Требования пересчитываются, после чего система показывает разрешённое оборудование.",
            "readiness",
        ),
    ],
    "full": [
        (
            "Глава 1 · Заявка на имущество",
            "Подразделение запрашивает оборудование для цеха и указывает будущего МОЛ.",
            "asset-transfers",
        ),
        (
            "Проверка права выдачи",
            "Склад проверяет объект, получателя и обязательные допуски категории.",
            "asset-registry",
        ),
        (
            "Передача МОЛ",
            "После приёмки материальная ответственность закрепляется за МОЛ выбранного цеха.",
            "asset-transfers",
        ),
        (
            "Работник получает оборудование",
            "Фактический пользователь меняется отдельно: ответственность продолжает нести МОЛ.",
            "asset-registry",
        ),
        (
            "Документы передачи",
            "Система сохраняет заявку, накладную и полный журнал согласования операции.",
            "asset-transfers",
        ),
        (
            "Глава 2 · Инвентаризация",
            "Председатель создаёт проверку цеха, назначает комиссию и открывает сбор.",
            "inventories",
        ),
        (
            "Снимок и блокировка",
            "Фиксируется ожидаемое состояние имущества, а операции области временно блокируются.",
            "inventories",
        ),
        (
            "Сканирование меток",
            "Комиссия сверяет фактическое место, состояние, МОЛ и пользователя каждого объекта.",
            "inventories",
        ),
        (
            "Расхождения и решения",
            "Система рассчитывает D01–D09, а комиссия принимает обоснованные решения.",
            "inventories",
        ),
        (
            "Утверждение и отчёт",
            "Независимый согласующий утверждает результат; формируются DOCX, PDF и аналитика.",
            "analytics",
        ),
        (
            "Глава 3 · Профиль работы",
            "Для сотрудника определены обязательные допуски и необходимое оборудование.",
            "readiness",
        ),
        (
            "Обнаружена блокировка",
            "Допуска нет, поэтому готовность и новая выдача имущества заблокированы.",
            "readiness",
        ),
        (
            "Подбор обучения",
            "Исключены заполненные, пересекающиеся и недоступные мероприятия.",
            "events",
        ),
        (
            "Запись сотрудника",
            "Свободное место закреплено за сотрудником.",
            "my-events",
        ),
        (
            "Успешный результат",
            "Координатор фиксирует прохождение экзамена.",
            "results",
        ),
        (
            "Допуск создан",
            "Основание и срок действия сохранены в реестре допусков.",
            "admission-records",
        ),
        (
            "Готовность подтверждена",
            "Система повторно проверила требования профиля работы.",
            "readiness",
        ),
        (
            "Имущество доступно",
            "После допуска разрешена выдача подходящего оборудования.",
            "asset-registry",
        ),
        (
            "Передача оформлена",
            "Заявка и накладная сохраняют полный маршрут операции.",
            "asset-transfers",
        ),
        (
            "Общий результат",
            "Передача МОЛ, инвентаризация, обучение, допуск и право пользования связаны единым аудитом.",
            "audit",
        ),
    ],
}

DEMO_ACTIONS = {
    "relocation": [
        "none",
        "relocation_request",
        "relocation_scan",
        "relocation_receive",
        "none",
        "relocation_return_request",
        "relocation_return_scan",
        "relocation_return_receive",
        "none",
        "none",
    ],
    "inventory_quick": [
        "none",
        "inventory_open",
        "inventory_scan",
        "inventory_discrepancy",
        "inventory_quick_report",
    ],
    "assets": [
        "transfer_request",
        "none",
        "transfer_request",
        "accept_responsibility",
        "none",
        "assign_user",
        "none",
        "none",
    ],
    "inventory": [
        "none",
        "inventory_open",
        "inventory_scan",
        "inventory_scan",
        "inventory_discrepancy",
        "inventory_resolve",
        "inventory_close",
        "inventory_close",
        "inventory_close",
    ],
    "processes": [
        "none",
        "none",
        "event_publish",
        "enroll",
        "result",
        "admission",
        "admission",
    ],
    "full": [
        "transfer_request",
        "none",
        "accept_responsibility",
        "assign_user",
        "none",
        "none",
        "inventory_open",
        "inventory_scan",
        "inventory_discrepancy",
        "inventory_close",
        "none",
        "none",
        "event_publish",
        "enroll",
        "result",
        "admission",
        "admission",
        "admission",
        "assign_user",
        "none",
    ],
}


class DemoService:
    def __init__(
        self, session: AsyncSession, principal: Principal, trace_id: str
    ) -> None:
        self.session = session
        self.principal = principal
        self.trace_id = trace_id

    def data_service(self, run: DemoRun) -> DemoDataService:
        service = (
            RelocationDemoData if run.scenario == "relocation" else DemoDataService
        )
        return service(self.session, run, self.principal, self.trace_id)

    def require_admin(self) -> None:
        if "administrator" not in self.principal.roles:
            raise DomainError(
                "forbidden", "Демонстрация доступна только администратору", 403
            )

    async def get(self, run_id: UUID) -> DemoRun:
        self.require_admin()
        run = await self.session.scalar(
            select(DemoRun).where(DemoRun.id == run_id).with_for_update()
        )
        if run is None or run.started_by != self.principal.user_id:
            raise DomainError("not_found", "Демонстрационный запуск не найден", 404)
        return run

    async def create(self, scenario: str) -> DemoRun:
        self.require_admin()
        await self.cleanup_expired()
        run = DemoRun(
            scenario=scenario,
            started_by=self.principal.user_id,
            expires_at=utcnow() + timedelta(hours=24),
            state={"speed": 1, "resources": [], "isolated": True},
        )
        self.session.add(run)
        await self.session.flush()
        self.audit("demo.started", run)
        return run

    async def execute(self, run_id: UUID, step: int) -> DemoStepResponse:
        run = await self.get(run_id)
        if run.state.get("demo_data_cleaned"):
            raise DomainError(
                "demo_cleaned",
                "Данные показа очищены. Начните новый показ или выполните сброс",
                409,
            )
        steps = STEPS[run.scenario]
        if step < 0 or step >= len(steps):
            raise DomainError("invalid_step", "Шаг демонстрации не найден", 404)
        raw_executed = run.state.get("executed_steps", [])
        executed = (
            [int(item) for item in raw_executed]
            if isinstance(raw_executed, list)
            else []
        )
        title, narration, view = steps[step]
        raw_frames = run.state.get("relocation_frames", {})
        frames = raw_frames if isinstance(raw_frames, dict) else {}
        context = frames.get(str(step), {})
        if step in executed:
            return DemoStepResponse(
                run=DemoRunResponse.model_validate(run),
                title=title,
                narration=narration,
                view=view,
                completed=step == len(steps) - 1,
                step_index=step,
                context=context,
            )
        if run.status != "active":
            raise DomainError("invalid_transition", "Демонстрация уже завершена", 409)
        if step > 0 and step - 1 not in executed:
            raise DomainError("step_order", "Предыдущий шаг ещё не выполнен", 409)
        await self.data_service(run).execute(DEMO_ACTIONS[run.scenario][step])
        if run.scenario == "relocation":
            context = await RelocationDemoData(
                self.session, run, self.principal, self.trace_id
            ).snapshot(step)
            run.state = {
                **run.state,
                "relocation_frames": {**frames, str(step): context},
            }
        run.current_step = max(run.current_step, step)
        if step not in executed:
            run.state = {**run.state, "executed_steps": [*executed, step]}
        run.version += 1
        resource_id = uuid5(run.id, f"{run.scenario}:{step}")
        resource = await self.session.scalar(
            select(DemoRunResource).where(
                DemoRunResource.demo_run_id == run.id,
                DemoRunResource.resource_type == "demo_step",
                DemoRunResource.resource_id == resource_id,
            )
        )
        if resource is None:
            self.session.add(
                DemoRunResource(
                    demo_run_id=run.id,
                    resource_type="demo_step",
                    resource_id=resource_id,
                )
            )
        resources = run.state.get("resources", [])
        resource_rows = resources if isinstance(resources, list) else []
        if not any(
            isinstance(item, dict) and item.get("id") == str(resource_id)
            for item in resource_rows
        ):
            resource_rows = [
                *resource_rows,
                {"id": str(resource_id), "step": step, "title": title},
            ]
            run.state = {**run.state, "resources": resource_rows}
        completed = step == len(steps) - 1
        if completed:
            run.status = "finished"
        self.audit("demo.step", run, {"step": step, "view": view})
        return DemoStepResponse(
            run=DemoRunResponse.model_validate(run),
            title=title,
            narration=narration,
            view=view,
            completed=completed,
            step_index=step,
            context=context,
        )

    async def reset(self, run_id: UUID) -> DemoRun:
        run = await self.get(run_id)
        await self.data_service(run).cleanup()
        run.current_step = 0
        run.status = "active"
        run.state = {"speed": 1, "resources": [], "isolated": True}
        run.version += 1
        self.audit("demo.reset", run)
        return run

    async def finish(self, run_id: UUID) -> DemoRun:
        run = await self.get(run_id)
        run.status = "finished"
        run.version += 1
        self.audit("demo.finished", run)
        return run

    async def cleanup(self, run_id: UUID) -> DemoRun:
        run = await self.get(run_id)
        await self.data_service(run).cleanup()
        run.status = "finished"
        run.state = {**run.state, "resources": [], "demo_data_cleaned": True}
        run.version += 1
        self.audit("demo.cleaned", run)
        return run

    async def cleanup_expired(self) -> None:
        expired_ids = list(
            await self.session.scalars(
                select(DemoRun.id).where(DemoRun.expires_at <= utcnow())
            )
        )
        if not expired_ids:
            return
        for run_id in expired_ids:
            run = await self.session.get(DemoRun, run_id)
            if run is not None:
                await DemoDataService(
                    self.session, run, self.principal, self.trace_id
                ).cleanup()
        await self.session.execute(delete(DemoRun).where(DemoRun.id.in_(expired_ids)))

    def audit(
        self, action: str, run: DemoRun, after: dict[str, object] | None = None
    ) -> None:
        record(
            self.session,
            actor=self.principal.user_id,
            action=action,
            trace_id=self.trace_id,
            object_type="demo_run",
            object_id=run.id,
            after=after or {},
        )
