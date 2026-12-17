"""`GET /api/v1/finance/details` — строки факта, из которых сложился показатель.

Маршрут только оркеструет: проверка параметров → `snapshot_connection` → контекст →
страница строк → сериализация. Детализация читается в той же read-only транзакции, что и
агрегаты, поэтому строки относятся к той же версии данных, что и числа на Dashboard.

Периоды берутся те же, что и у факта выбранного режима: месяц `NO_DATA` в выдачу не
попадает — отсутствие данных не показывается пустой строкой с нулём.
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import Engine

from app.api.v1.dashboard import (
    DASHBOARD_ROLES,
    YEAR_MAX,
    YEAR_MIN,
    reject_month_and_quarter,
)
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.schemas.finance_details import FactDetailsResponse
from app.api.v1.security import require_role
from app.core.database import get_engine
from app.services.calculations import serialization
from app.services.calculations.context import build_calculation_context, snapshot_connection
from app.services.calculations.details import DEFAULT_LIMIT, MAX_LIMIT, details_from_context
from app.services.calculations.selection import build_selection

router = APIRouter(tags=["dashboard"])

DETAILS_SUMMARY: Final = "Детализация факта до строк источника"


@router.get(
    "/finance/details",
    response_model=FactDetailsResponse,
    summary=DETAILS_SUMMARY,
    description=(
        "Строки активной версии факта за выбранный период с фильтром по группе и категории. "
        "Глубже строки факта детализации нет: дата операции в источнике фактически месячная."
    ),
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        401: {"model": ErrorResponse, "description": "Нет действующей сессии"},
        403: {"model": ErrorResponse, "description": "Нет роли USER или ADMIN"},
        404: {"model": ErrorResponse, "description": "Год или значение фильтра недоступны"},
        409: {"model": ErrorResponse, "description": "Состояние данных несогласовано"},
        500: {"model": ErrorResponse, "description": "Внутренняя ошибка"},
    },
)
def read_finance_details(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
    year: Annotated[int, Query(ge=YEAR_MIN, le=YEAR_MAX, description="Календарный год")],
    month: Annotated[int | None, Query(ge=1, le=12, description="Месяц 1–12")] = None,
    quarter: Annotated[int | None, Query(ge=1, le=4, description="Квартал 1–4")] = None,
    group: Annotated[str | None, Query(max_length=32, description="Код группы")] = None,
    category: Annotated[str | None, Query(max_length=64, description="Код категории")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Размер страницы")] = DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0, description="Смещение страницы")] = 0,
) -> FactDetailsResponse:
    reject_month_and_quarter(month, quarter)
    with snapshot_connection(engine) as connection:
        context = build_calculation_context(connection, year=year)
        selection = build_selection(
            groups=context.groups,
            categories=context.categories,
            group_code=group,
            category_code=category,
        )
        result = details_from_context(
            context,
            month=month,
            quarter=quarter,
            selection=selection,
            limit=limit,
            offset=offset,
        )
    body = FactDetailsResponse.model_validate(serialization.fact_details(result))
    response.headers.update(NO_STORE)
    return body
