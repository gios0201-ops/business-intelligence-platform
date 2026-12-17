# Modified for the Nova BI demo edition. See NOTICE.
"""Точка входа FastAPI-приложения Nova BI."""

import logging

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.metrics import router as metrics_router
from app.api.middleware import RequestContextMiddleware
from app.api.v1.errors import internal_error_response, register_error_handlers
from app.api.v1.router import router as api_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.services.emergency_diagnostics import routes as emergency_routes
from app.services.incident_runtime import HEALTH, STORE, read_mail_details
from app.services.internal_diagnostics import routes as internal_diagnostics_routes

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()  # валидирует конфигурацию при старте
    configure_logging(log_format=settings.effective_log_format, level=settings.log_level)
    docs_enabled = settings.app_env != "production"
    if not settings.trusted_origins:
        # Production без списка не стартует; вне production изменяющие запросы будут отклонены.
        logger.warning("APP_TRUSTED_ORIGINS is empty: all state-changing API requests fail CSRF")

    app = FastAPI(
        title="Nova BI API",
        version="0.1.0",
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
    )
    # Frontend и API обслуживаются одним origin через Nginx, поэтому CORS не подключается (D53).
    # Идентификатор запроса ставится первым: он нужен всем остальным слоям и обработчикам ошибок.
    # Он же перехватывает необработанные исключения, пока идентификатор ещё известен.
    app.add_middleware(RequestContextMiddleware, internal_error_response=internal_error_response)
    app.include_router(health_router)
    app.include_router(
        emergency_routes(
            HEALTH, STORE.fallback, history_reader=STORE.latest, details_reader=read_mail_details
        )
    )
    app.include_router(internal_diagnostics_routes(HEALTH, STORE.latest, read_mail_details))
    # Метрики вне /api/: Nginx их не проксирует (app/api/metrics.py).
    app.include_router(metrics_router)
    app.include_router(api_v1_router)
    register_error_handlers(app)
    return app


app = create_app()
