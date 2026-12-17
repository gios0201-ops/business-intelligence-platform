"""Технические эндпоинты проверки состояния.

* `GET /api/health`       — liveness: процесс отвечает; зависимости не проверяются;
* `GET /api/health/ready` — readiness: БД, ревизия схемы и хранилище загрузок
  (`app.core.readiness`); по нему Docker считает production-контейнер healthy;
* `GET /api/health/db`    — прежняя проверка только БД, сохранена для совместимости.
"""

import logging
from typing import Annotated, Final

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings
from app.core.database import check_database, get_engine
from app.core.readiness import check_readiness

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/health", tags=["health"])

NO_STORE: Final = {"Cache-Control": "no-store"}


@router.get("")
def health() -> dict[str, str]:
    """Проверка, что backend запущен."""
    return {"status": "ok"}


@router.get("/db")
def health_db() -> JSONResponse:
    """Проверка доступности PostgreSQL простым SELECT 1."""
    try:
        check_database()
    except (SQLAlchemyError, RuntimeError) as exc:
        # В лог — только тип ошибки, чтобы не раскрывать параметры подключения.
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "error", "database": "unavailable"},
        )
    return JSONResponse(content={"status": "ok", "database": "ok"})


@router.get("/ready")
async def health_ready(
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    """Готовность обслуживать рабочие запросы: 200 — готов, 503 — нет.

    В ответе только состояния компонентов; причины (тип ошибки, ревизии) — в журнале.
    """
    readiness = await check_readiness(engine, settings.import_storage_dir)
    return JSONResponse(
        status_code=status.HTTP_200_OK if readiness.ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=readiness.as_dict(),
        headers=NO_STORE,
    )
