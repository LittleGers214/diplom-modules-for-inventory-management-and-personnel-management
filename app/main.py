import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from copy import deepcopy
from time import perf_counter
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response

from app.api.dependencies import CurrentUser
from app.api.v1 import (
    assets,
    audit,
    directory,
    events,
    identity,
    inventories,
    qualifications,
    readiness,
)
from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.security import hash_password, random_token
from app.db.session import create_database
from app.repositories.health import check_database, check_runtime_permissions
from app.schemas.common import ErrorResponse, Health
from app.services.audit import record


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()  # type: ignore[call-arg]
    engine, sessions = create_database(config.database_url)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if not config.local_test_mode:
            await check_runtime_permissions(engine)
        application.state.dummy_hash = await run_in_threadpool(
            hash_password, random_token()
        )
        yield
        await engine.dispose()

    app = FastAPI(
        title="ИС имущества и внутренних процессов",
        version="0.2.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = config
    app.state.sessions = sessions
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
        expose_headers=["X-Trace-ID", "Retry-After"],
    )

    async def error_response(
        request: Request,
        status: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
        retry: int | None = None,
    ) -> JSONResponse:
        if status in (400, 401, 403, 404, 409, 422) and not getattr(
            request.state, "login_audited", False
        ):
            try:
                async with sessions() as session, session.begin():
                    record(
                        session,
                        actor=getattr(request.state, "actor", None),
                        action="request.denied",
                        trace_id=request.state.trace_id,
                        result=code,
                    )
            except SQLAlchemyError:
                logging.getLogger("diploma").error(
                    json.dumps(
                        {
                            "event": "audit_unavailable",
                            "trace_id": request.state.trace_id,
                        }
                    )
                )
                status, code, message = (
                    503,
                    "service_unavailable",
                    "Сервис временно недоступен",
                )
        return JSONResponse(
            status_code=status,
            content=ErrorResponse(
                code=code,
                message=message,
                field_errors=fields or {},
                trace_id=request.state.trace_id,
            ).model_dump(),
            headers={"Retry-After": str(retry)} if retry else None,
        )

    @app.middleware("http")
    async def trace(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.trace_id = str(uuid4())
        start = perf_counter()
        response: Response
        try:
            if (
                not config.local_test_mode
                and request.url.scheme != "https"
                and request.url.path
                not in ("/api/v1/health/live", "/api/v1/health/ready")
            ):
                response = await error_response(
                    request, 400, "https_required", "Требуется HTTPS"
                )
            else:
                response = await call_next(request)
        except Exception:
            # Never serialize exception strings: DB URLs and input may contain secrets.
            logging.getLogger("diploma").exception(
                "Unhandled request error",
                extra={"trace_id": request.state.trace_id},
            )
            response = await error_response(
                request, 500, "internal_error", "Внутренняя ошибка"
            )
        response.headers["X-Trace-ID"] = request.state.trace_id
        response.headers["Cache-Control"] = "no-store"
        route = request.scope.get("route")
        logging.getLogger("diploma").info(
            json.dumps(
                {
                    "trace_id": request.state.trace_id,
                    "route": getattr(route, "path", "unmatched"),
                    "method": request.method,
                    "status": response.status_code,
                    "duration_ms": round((perf_counter() - start) * 1000, 2),
                }
            )
        )
        return response

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return await error_response(
            request, exc.status, exc.code, exc.message, retry=exc.retry_after
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = {
            ".".join(str(part) for part in error["loc"]): "Некорректное значение"
            for error in exc.errors()
        }
        return await error_response(
            request, 422, "validation_error", "Проверьте поля запроса", fields
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, _: IntegrityError) -> JSONResponse:
        return await error_response(
            request,
            409,
            "integrity_conflict",
            "Нарушена уникальность или целостность связей",
        )

    @app.exception_handler(DBAPIError)
    async def database_error(request: Request, _: DBAPIError) -> JSONResponse:
        return await error_response(
            request, 503, "database_unavailable", "База данных временно недоступна"
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return await error_response(
            request, exc.status_code, "http_error", "Запрос не может быть выполнен"
        )

    errors: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorResponse}
        for status in (400, 401, 403, 404, 409, 422, 429, 500, 503)
    }
    for router in (
        identity.router,
        directory.router,
        assets.router,
        events.router,
        inventories.router,
        readiness.router,
        qualifications.router,
        audit.router,
    ):
        app.include_router(router, prefix="/api/v1", responses=errors)

    @app.get("/api/v1/health/live", response_model=Health, summary="Работоспособность")
    async def live() -> Health:
        return Health(status="ok")

    @app.get(
        "/api/v1/health/ready",
        response_model=Health,
        responses=errors,
        summary="Готовность БД",
    )
    async def ready() -> Health:
        try:
            await check_database(engine)
        except SQLAlchemyError:
            raise DomainError("not_ready", "База данных недоступна", 503) from None
        return Health(status="ready")

    @app.get("/api/v1/openapi.json", include_in_schema=False)
    async def openapi(_: CurrentUser) -> JSONResponse:
        schema = deepcopy(app.openapi())
        schema.setdefault("components", {}).setdefault("securitySchemes", {})[
            "SessionCookie"
        ] = {"type": "apiKey", "in": "cookie", "name": "session"}
        schema["security"] = [{"SessionCookie": []}]
        for path, operations in schema["paths"].items():
            for method, operation in operations.items():
                if path in (
                    "/api/v1/auth/login",
                    "/api/v1/auth/csrf",
                    "/api/v1/health/live",
                    "/api/v1/health/ready",
                ):
                    operation["security"] = []
                if method in ("post", "patch"):
                    operation.setdefault("parameters", []).extend(
                        [
                            {
                                "name": "X-CSRF-Token",
                                "in": "header",
                                "required": True,
                                "schema": {"type": "string"},
                            },
                            {
                                "name": "Origin",
                                "in": "header",
                                "required": True,
                                "schema": {"type": "string"},
                            },
                        ]
                    )
        return JSONResponse(schema)

    @app.get("/api/v1/docs", include_in_schema=False)
    async def docs(_: CurrentUser) -> HTMLResponse:
        return get_swagger_ui_html(openapi_url="/api/v1/openapi.json", title=app.title)

    return app
