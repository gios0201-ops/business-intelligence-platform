"""`GET /api/v1/periods` — какие периоды есть в календаре и есть ли за них факт.

Маршрут только оркеструет: `snapshot_connection` → каталог → сериализация. Один запрос
к БД; права те же, что у Dashboard.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import Engine

from app.api.v1.dashboard import DASHBOARD_ROLES
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.schemas.periods import PeriodCatalogResponse
from app.api.v1.security import require_role
from app.core.database import get_engine
from app.services.calculations import serialization
from app.services.calculations.catalog import period_catalog
from app.services.calculations.context import snapshot_connection

router = APIRouter(tags=["dashboard"])


@router.get(
    "/periods",
    response_model=PeriodCatalogResponse,
    summary="Календарь периодов с состоянием факта",
    description=(
        "Все месяцы календаря по годам со статусом финансового факта: `CLOSED`, `OPEN` или "
        "`NO_DATA`. Нужен для выбора периода сравнения из реально существующих."
    ),
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        401: {"model": ErrorResponse, "description": "Нет действующей сессии"},
        403: {"model": ErrorResponse, "description": "Нет роли USER или ADMIN"},
        500: {"model": ErrorResponse, "description": "Внутренняя ошибка"},
    },
)
def read_periods(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
) -> PeriodCatalogResponse:
    with snapshot_connection(engine) as connection:
        catalog = period_catalog(connection)
    response.headers.update(NO_STORE)
    return PeriodCatalogResponse.model_validate(serialization.period_catalog(catalog))
