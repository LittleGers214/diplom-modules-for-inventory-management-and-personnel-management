<div align="center">

# КОНТУР · KONTUR

### Имущество. Люди. Ответственность.
### Assets. People. Accountability.

**От метки на оборудовании — до подтверждённой приёмки.<br>
От обучения сотрудника — до объяснимой готовности к работе.**

*From a barcode to a confirmed receipt.<br>
From employee training to explainable work readiness.*

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)

[**Русский**](#russian) · [**English**](#english) · [**Запуск / Setup**](#setup) · [**Документация / Docs**](#documentation)

**Демонстрационная версия / Demo branch: `demo`**

</div>

---

<a id="russian"></a>
## Русский

### Одна система. Два рабочих пространства. Связанные решения.

**Контур** — веб-приложение для учёта имущества и внутренних процессов организации. Оно помогает ответить на конкретные вопросы: **где находится оборудование, кто за него отвечает, кто им пользуется и имеет ли сотрудник необходимый допуск?**

Вместо разрозненных записей система сохраняет последовательность действий: заявку, подтверждение, результат, основание и документ. Интерфейс работает в браузере компьютера и телефона; отдельное мобильное приложение не требуется.

| Имущество и инвентаризация | Внутренние процессы |
|---|---|
| Реестр и постоянные штрихкоды Code 128 | Мероприятия, обучение и экзамены |
| Склад, МОЛ и фактические пользователи | Запись, расписание и результаты |
| Передачи и приёмка по метке | Допуски, основания и сроки действия |
| Снимки, наблюдения и расхождения | Профили работ и матрица готовности |
| Решения, утверждение, DOCX/PDF | Паспорта квалификаций и переобучение |

После входа пользователь попадает на общую главную страницу. Переключатель в шапке открывает доступное рабочее пространство; слева находятся его разделы, справа — выбранная рабочая область. Доступ зависит от разрешений и области подразделений.

### Три различия, которые имеют значение

**Ответственный ≠ пользователь ≠ получатель.** МОЛ сохраняет материальную ответственность, даже если оборудованием пользуется другой работник или оно передано на хранение. Принимающий сотрудник не становится автоматически новым МОЛ или пользователем.

**Сканирование ≠ приёмка.** Поиск по штрихкоду только открывает объект. Перемещение завершается отдельным подтверждением назначенного получателя: сервер сверяет метку и права, обновляет место, формирует накладную и уведомления.

**Квалификация ≠ допуск.** Паспорт показывает подтверждённое обучение и сроки переобучения. Право получить оборудование проверяется отдельно по действующим допускам. Отзыв допуска не стирает историю знаний сотрудника.

### Маршрут оборудования: цех → склад → цех

```mermaid
flowchart LR
    A[Заявка отправителя] --> B[Ожидает приёмки]
    B --> C[Сверка карточки и метки]
    C --> D[Подтверждение получателя]
    D --> E[Новое место + накладная]
    E --> F[Уведомления и маршрут]
```

До подтверждения место в карточке остаётся прежним. При перемещении без смены МОЛ сохраняются инвентарный номер, штрихкод, МОЛ и подразделение учёта. Подразделение фактического хранения показывается отдельно. Повтор запроса с тем же идентификатором не создаёт вторую приёмку.

### Инвентаризация: от обхода до документа

```mermaid
flowchart LR
    A[Подготовка] --> B[Неизменяемый снимок]
    B --> C[Сканы и фотографии]
    C --> D[Расхождения D01–D09]
    D --> E[Решения комиссии]
    E --> F[Независимое утверждение]
    F --> G[DOCX / PDF]
```

- Камера, USB-сканер и ручной ввод используют один рабочий процесс наблюдений.
- Назначенный аудитор предварительно загружает пакет проверки; при потере сети наблюдения и фотографии сохраняются локально.
- Очередь синхронизируется после восстановления связи, конфликтные записи требуют отдельного разбора.
- Проблемные наблюдения требуют фотоподтверждений; исходные сведения сохраняются в истории.
- Участник проверки не может сам утвердить её результат.
- Документы выпускаются из зафиксированных данных; аналитика показывает прогресс и расхождения.

### Контур готовности: система объясняет своё решение

```mermaid
flowchart LR
    A[Профиль работы] --> B[Требования]
    B --> C[Обучение]
    C --> D[Результат]
    D --> E[Допуск]
    E --> F[Готовность и оборудование]
```

Статусы **«Готов»**, **«Требует внимания»**, **«Запланировано»** и **«Не готов»** сопровождаются причинами. Видно, чего не хватает, когда истекает допуск и какое опубликованное мероприятие может устранить препятствие. Подбор учитывает подразделение, места и пересечения расписания.

Алгоритм детерминирован: расчёт выполняется на сервере по явным правилам, без внешних ИИ-сервисов.

**Паспорт квалификаций** объединяет фотографию, должность, подразделение, историю обучения, квалификации, сроки переобучения и следующие занятия. Предварительные квалификации ограничивают рекомендации; они не вводят отдельный запрет записи на мероприятие. Запись выполняет пользователь или координатор.

### Демонстрация алгоритмов

Администратор может запустить управляемый показ: передачи ответственности, перемещение без смены МОЛ, инвентаризацию, обучение или связанный сценарий. Приложение переключает экраны, выполняет операции на отдельном наборе демонстрационных данных и объясняет происходящее текстом.

Доступны пауза, продолжение, изменение скорости и необязательная браузерная озвучка. Возврат к шагу повторяет его пояснение, а не отменяет уже выполненную операцию. Завершение сохраняет документы; очистка данных запуска выполняется отдельно.

> **Быстрый показ инвентаризации** выпускает документ с пометкой «Демонстрационный отчёт — не утверждён комиссией». Этот сценарий не отменяет правила утверждения обычных проверок.

### Кто работает в системе

| Участник | Его рабочая задача |
|---|---|
| Администратор | Пользователи, роли, справочники и демонстрации |
| Складской работник | Операции с имуществом, заявки и документы |
| МОЛ | Имущество под своей ответственностью и его маршрут |
| Сотрудник | Обучение, результаты, допуски и назначенные приёмки |
| Координатор | Мероприятия, участники и результаты |
| Инвентаризационный аудитор | Наблюдения в назначенных проверках |
| Председатель / согласующий | Управление проверкой / независимое утверждение |
| Аудитор | Просмотр истории, документов и аудита |

Рабочие функции могут сочетаться через назначения ролей. Сервер проверяет разрешения и доступ к конкретному объекту независимо от видимости кнопок.

---

<a id="english"></a>
## English

### One application. Two workspaces. Connected decisions.

**Kontur** is a web application for organizational asset management and internal processes. It answers four practical questions: **where is the equipment, who is accountable for it, who uses it, and does the employee hold the required authorization?**

The system connects requests, confirmations, results, supporting records and documents into a traceable workflow. It runs in desktop and mobile browsers without requiring a separate mobile app.

| Assets & inventory | Internal processes |
|---|---|
| Asset register and permanent Code 128 labels | Events, training and examinations |
| Warehouse, custodians and actual users | Enrollment, scheduling and results |
| Transfers and barcode-confirmed receipt | Authorizations, evidence and validity periods |
| Snapshots, observations and discrepancies | Work profiles and readiness matrix |
| Decisions, approval and DOCX/PDF reports | Qualification passports and retraining |

After sign-in, users see a shared home page. A header switch opens an authorized workspace; its navigation sits on the left and the selected content on the right. Permissions and department scope determine access.

### Three distinctions built into the workflow

**Custodian ≠ user ≠ recipient.** The materially responsible person retains accountability when another employee uses the asset or the asset moves into storage. A recipient does not automatically become its custodian or actual user.

**Scanning ≠ receiving.** A barcode lookup only identifies the object. The assigned recipient must explicitly confirm receipt. The server checks the barcode and permissions, updates the physical location, and creates the delivery record and notifications atomically.

**Qualification ≠ authorization.** A qualification passport records successful training and retraining deadlines. Permission to receive restricted equipment is checked separately against valid authorizations. Revocation does not erase training history.

### Equipment journey: workshop → warehouse → workshop

```mermaid
flowchart LR
    A[Sender request] --> B[Awaiting receipt]
    B --> C[Check asset and barcode]
    C --> D[Recipient confirmation]
    D --> E[Location and delivery note]
    E --> F[Notifications and history]
```

Until receipt is confirmed, the recorded location remains unchanged. Relocation without a custodian change preserves the inventory number, barcode, accountable person and accounting department. Physical storage is tracked separately. Repeating the same request identifier does not create another receipt.

### Inventory: evidence before approval

```mermaid
flowchart LR
    A[Preparation] --> B[Immutable snapshot]
    B --> C[Scans and photos]
    C --> D[D01–D09 discrepancies]
    D --> E[Commission decisions]
    E --> F[Independent approval]
    F --> G[DOCX / PDF]
```

Camera scanning, USB scanners and manual input feed the same observation workflow. Assigned auditors can preload an inventory package, collect observations and photos offline, and synchronize them when connectivity returns. Conflicts remain available for review.

Problem observations require photographic evidence. Participants cannot approve their own inventory result. Reports use frozen result data; dashboards expose progress and discrepancies.

### Readiness with a reason

```mermaid
flowchart LR
    A[Work profile] --> B[Requirements]
    B --> C[Training]
    C --> D[Result]
    D --> E[Authorization]
    E --> F[Readiness and equipment]
```

**Ready**, **Needs attention**, **Scheduled** and **Not ready** are explained by explicit requirements: missing authorizations, expiry dates and suitable published training. Recommendations consider department access, capacity and schedule conflicts. The algorithm is deterministic and runs on the server without external AI services.

The **qualification passport** brings together an employee photo, position, department, training history, qualifications, retraining deadlines and suggested courses. Prerequisite qualifications constrain recommendations; they do not add a separate enrollment restriction. Enrollment remains an explicit user or coordinator action.

### Algorithm demonstrations

Administrators can run guided scenarios covering custodianship, relocation, inventory, training and connected workflows. The application changes views, executes operations on a separate demonstration dataset, and explains each step.

Playback supports pause, resume, speed control and optional browser speech synthesis. Revisiting a step replays its explanation rather than reversing completed operations. Finishing preserves the records and documents; cleanup is a separate action.

> The **quick inventory demonstration** produces a report explicitly marked as a demonstration document without commission approval. Normal inventory approval rules remain in force.

### Roles and access

Administrators manage access and demonstrations; warehouse staff manage asset operations; custodians track accountable assets; employees access training and assigned receipts; coordinators manage events and results. Inventory observers collect evidence in assigned inventories, chairs manage the review, and separate approvers authorize the outcome. Read-only auditors inspect records and history.

Role assignments may combine responsibilities. Every protected operation checks server-side permissions and object scope.

---

## Architecture / Архитектура

**Модульный монолит / Modular monolith · REST API · PostgreSQL**

```mermaid
flowchart TB
    Browser[Desktop / mobile browser] --> UI[React + TypeScript]
    Scanner[Camera / USB scanner] --> UI
    UI --> API[FastAPI · /api/v1]
    API --> Schemas[Pydantic validation]
    Schemas --> Services[Business services]
    Services --> Repositories[Repositories · SQLAlchemy]
    Repositories --> DB[(PostgreSQL)]
    Services --> Files[Photo storage / document generation]
    UI <--> Offline[IndexedDB + Service Worker]
```

Один backend и одна основная база позволяют выполнять связанные операции в транзакции. API принимает запросы, сервисы определяют бизнес-правила, репозитории работают с данными.

A single backend and primary database keep related changes transactional. The API handles HTTP, services enforce business rules, and repositories handle persistence.

| Layer / Уровень | Technology / Технологии |
|---|---|
| Client | React 19 · TypeScript · Vite |
| Server | Python 3.12 · FastAPI · Pydantic 2 |
| Persistence | PostgreSQL · SQLAlchemy 2 · Alembic |
| Session security | HttpOnly cookies · Argon2id · CSRF · explicit origins |
| Offline & scanning | IndexedDB · Service Worker · ZXing fallback |
| Documents | DOCX · PDF · Code 128 |
| Quality | pytest · Vitest · Ruff · mypy · TypeScript |
| Deployment | Docker Compose · Nginx; PostgreSQL 16 in Compose |

```text
app/
├── api/             HTTP endpoints
├── core/            Configuration, security, permissions
├── db/              Models and database sessions
├── repositories/    Data access
├── schemas/         Request and response contracts
├── services/        Business rules and workflows
└── integrations/    Integration adapters
alembic/             Database migrations
frontend/            React client and static resources
scripts/             Setup and example data
tests/              Unit, API and integration tests
docs/               Detailed documentation
```

<a id="setup"></a>
## Запуск / Setup

Команды ниже выполняются из корня проекта в PowerShell. / Run the following commands from the project root in PowerShell.

### Docker Compose

```powershell
Copy-Item .env.example .env
```

В `.env` задайте собственные `POSTGRES_PASSWORD` и `RUNTIME_PASSWORD` длиной не менее 16 символов. Не используйте значения `CHANGE_ME`. Для паролей в URL специальные символы требуют корректного кодирования.

Set your own `POSTGRES_PASSWORD` and `RUNTIME_PASSWORD` in `.env`, each at least 16 characters long. Replace `CHANGE_ME` placeholders. URL-encode special characters when a password is used in a connection URL.

```powershell
docker compose up --build -d
docker compose exec api python -m scripts.create_admin
```

Скрипт запросит логин и пароль администратора; при первом входе требуется смена пароля. Общего опубликованного пароля нет.

The script prompts for an administrator login and password; the first sign-in requires a password change. No shared administrator password is published.

**UI:** http://localhost:8080 · **Readiness:** http://localhost:8000/api/v1/health/ready

Остановка без удаления данных / Stop without deleting stored data:

```powershell
docker compose down
```

### Локальная разработка / Local development

Нужны Python 3.12, совместимый с текущим Vite Node.js и PostgreSQL. Точные зависимости закреплены в `requirements.lock` и `frontend/package-lock.json`.

Requires Python 3.12, a Node.js release supported by the installed Vite version, and PostgreSQL. Dependency versions are pinned in the lock files.

1. Создайте базу и роль владельца миграций в PostgreSQL. / Create the database and migration-owner role in PostgreSQL.
2. Скопируйте `.env.example` в `.env`. Укажите реальные адреса и реквизиты подключения. / Copy `.env.example` to `.env` and configure real connection details.
3. `MIGRATION_DATABASE_URL` использует владельца; `DATABASE_URL` — `app_runtime`. Пароль последнего должен совпадать с `RUNTIME_PASSWORD`. / Use the owner for migrations and `app_runtime` for application access; its password must match `RUNTIME_PASSWORD`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m scripts.configure_runtime
.\.venv\Scripts\python.exe -m scripts.create_admin
.\.venv\Scripts\python.exe -m scripts.serve
```

Во втором терминале / In a second terminal:

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

**UI:** http://127.0.0.1:5173 · **API:** http://127.0.0.1:8000/api/v1

После новых миграций повторите `scripts.configure_runtime` для прав на новые таблицы. / After new migrations, rerun `scripts.configure_runtime` to grant access to new tables.

### Configuration / Конфигурация

| Variable | Назначение / Purpose |
|---|---|
| `DATABASE_URL` | Подключение приложения / Runtime database connection |
| `MIGRATION_DATABASE_URL` | Владелец схемы / Migration owner connection |
| `POSTGRES_PASSWORD` | Пароль владельца в Compose / Compose database owner password |
| `RUNTIME_PASSWORD` | Пароль ограниченной роли / Restricted runtime role password |
| `LOCAL_TEST_MODE` | Локальный HTTP-режим; отключить при HTTPS-развёртывании / Local HTTP mode; disable for HTTPS deployment |
| `ALLOWED_ORIGINS` | Явный JSON-список источников / Explicit JSON array of allowed origins |
| `ORGANIZATION_TIMEZONE` | Часовой пояс / Organization time zone |
| `AUDIT_RETENTION_DAYS` | Параметр хранения аудита / Audit retention setting |
| `INVENTORY_PHOTO_STORAGE` | Каталог фотографий / Photo storage directory |
| `INVENTORY_PHOTO_MAX_BYTES` | Лимит фото / Photo size limit |

Для развёртывания используйте HTTPS, собственные секреты, явные origins и резервные копии базы и фотографий. Настройки Compose по умолчанию предназначены для локальной демонстрации.

For deployment, configure HTTPS, private secrets, explicit origins, and backups of both the database and photo storage. Default Compose settings target a local demonstration.

### Примеры анкет / Example profiles

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_profile_examples --login <administrator-login>
```

Замените `<administrator-login>` существующим логином. Сценарий добавляет Антона Соколова и Марию Орлову с портретами и разными исходными стадиями получения допуска. Повторный запуск не создаёт дубли и не сбрасывает прогресс. Даты не продлеваются: со временем пример может корректно показать просрочку.

Replace `<administrator-login>` with an existing login. The script creates Anton Sokolov and Maria Orlova with portraits and different initial authorization stages. Repeated execution preserves progress without duplicates. Dates are not extended automatically; examples may legitimately become overdue.

## Проверки / Quality checks

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\mypy.exe app
.\.venv\Scripts\pytest.exe -q
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
```

Для тестов PostgreSQL задайте `TEST_DATABASE_URL` и при необходимости `TEST_RUNTIME_DATABASE_URL` **отдельной тестовой базы с именем, заканчивающимся на `_test`**. Не используйте рабочую базу. Без тестового подключения часть проверок пропускается.

For PostgreSQL tests, configure `TEST_DATABASE_URL` and optionally `TEST_RUNTIME_DATABASE_URL` against **an isolated database whose name ends in `_test`**. Never use the application database. Some checks are skipped without a test connection.

## Границы демоверсии / Demo boundaries

- **Браузер, не отдельное мобильное приложение.** Камера требует HTTPS или localhost и разрешения пользователя. / **Browser-based, not a native app.** Camera access requires HTTPS or localhost and permission.
- **Офлайн после онлайн-подготовки.** Нет фоновой отправки при полностью закрытом браузере. / **Offline after online preparation.** No background delivery with the browser fully closed.
- **iPhone проверяется отдельно.** Адаптивная вёрстка не означает завершённую проверку камеры на реальном устройстве. / **iPhone testing is separate.** Responsive layout is not proof of camera compatibility on physical hardware.
- **Интерфейс преимущественно русский.** Двуязычный README не означает полную английскую локализацию приложения. / **The UI is primarily Russian.** This bilingual README does not imply a fully translated English interface.
- **Внутренние процессы, не кадровый комплекс.** Зарплата и медицинский учёт не входят в объём. / **Internal processes, not a full HR suite.** Payroll and medical records are outside scope.
- **Демонстрационная ветка, не обещание production-ready.** Подготовка конкретного размещения требует отдельной проверки конфигурации и среды. / **Demo branch, not a production-readiness guarantee.** Each deployment needs environment-specific verification.

<a id="documentation"></a>
## Документация / Documentation

| Link | Contents / Содержание |
|---|---|
| [Сценарии и контракты API](docs/feature-guide.ru.md) | Приёмка, демонстрации, анкеты и квалификации / Receipts, demos, profiles and qualifications |
| [Inventory API](docs/inventory-api.md) | Инвентаризация / Inventory workflows |
| [Asset transfers API](docs/asset-transfers-api.md) | Передачи / Asset transfers |
| [Localization](docs/localization.md) | Структура локализации / Localization structure |
| [.env.example](.env.example) | Переменные среды / Environment variables |
| [requirements.lock](requirements.lock) | Зависимости Python / Python dependencies |
| [frontend/package-lock.json](frontend/package-lock.json) | Зависимости frontend / Frontend dependencies |

Документация API обслуживается приложением с его проверками доступа: `/api/v1/docs`, схема — `/api/v1/openapi.json`.

API documentation is served by the application under its access controls: `/api/v1/docs`, with the schema at `/api/v1/openapi.json`.

---

<div align="center">

**Каждый объект — с историей. Каждое решение — с основанием.**

**Every asset has a history. Every decision has a reason.**

</div>
