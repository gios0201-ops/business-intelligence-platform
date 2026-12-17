"""`GET /api/v1/reference` — «Справка»: состав доходов и расходов за период (2.5E, D143).

Маршрут только оркеструет: проверка параметров → один снимок данных → общий
`CalculationContext` → расчёт Справки → сериализация → проверка модели ответа. Формул и SQL
здесь нет: итоги и доли считает `calculations/reference.py`, и это те же числа, что у
Dashboard за тот же период.

Период задаётся как у Dashboard: `month`, `quarter`, диапазон `period_from`/`period_to`
(D140) или ничего — «весь год» (YTD, D46). Параметры взаимоисключающие, противоречивый
запрос — 422, а не молчаливый выбор одного из них.

Выгрузка XLSX (`/reference/export`) раскладывает по листам тот же результат без пересчёта.

Доступ — пользователю с ролью USER или ADMIN, как у Dashboard (D63).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import Engine

from app.api.v1.dashboard import (
    DASHBOARD_ROLES,
    YEAR_MAX,
    YEAR_MIN,
    PeriodFrom,
    PeriodTo,
    period_range_of,
    reject_month_and_quarter,
)
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.schemas.reference import ReferenceResponse
from app.api.v1.security import require_role
from app.core.database import get_engine
from app.services.calculations import reference_export, serialization
from app.services.calculations.context import build_calculation_context, snapshot_connection
from app.services.calculations.dto import ReferenceCalculations
from app.services.calculations.export import XLSX_MEDIA_TYPE
from app.services.calculations.reference import reference_from_context

router = APIRouter(prefix="/reference", tags=["reference"])

Year = Annotated[int, Query(ge=YEAR_MIN, le=YEAR_MAX, description="Календарный год")]
Month = Annotated[int | None, Query(ge=1, le=12, description="Месяц 1–12; без него — год")]
Quarter = Annotated[int | None, Query(ge=1, le=4, description="Квартал 1–4; нельзя с month")]

_RESPONSES: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Нет действующей сессии"},
    403: {"model": ErrorResponse, "description": "Нет роли USER или ADMIN"},
    404: {"model": ErrorResponse, "description": "Год недоступен"},
    409: {"model": ErrorResponse, "description": "Состояние данных несогласовано"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка"},
}


def _calculate(
    engine: Engine,
    *,
    year: int,
    month: int | None,
    quarter: int | None,
    period_from: str | None,
    period_to: str | None,
) -> ReferenceCalculations:
    reject_month_and_quarter(month, quarter)
    period_range = period_range_of(
        year=year, month=month, quarter=quarter, period_from=period_from, period_to=period_to
    )
    with snapshot_connection(engine) as connection:
        return reference_from_context(
            build_calculation_context(connection, year=year),
            month=month,
            quarter=quarter,
            period_range=period_range,
        )


@router.get(
    "",
    response_model=ReferenceResponse,
    summary="Справка: состав доходов и расходов за период",
    description=(
        "Итог доходов, итог расходов и их состав: группы справочника и статьи внутри них. "
        "Доля считается от итога своего раздела по уже сложенным за период суммам; при "
        "нулевом или отсутствующем итоге доля не определена (`null`). Состав полный — "
        "ограничения «топ-N» нет."
    ),
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses=_RESPONSES,
)
def read_reference(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
    year: Year,
    month: Month = None,
    quarter: Quarter = None,
    period_from: PeriodFrom = None,
    period_to: PeriodTo = None,
) -> ReferenceResponse:
    result = _calculate(
        engine,
        year=year,
        month=month,
        quarter=quarter,
        period_from=period_from,
        period_to=period_to,
    )
    body = ReferenceResponse.model_validate(serialization.reference(result))
    # Управленческие данные меняются импортом и закрытием периодов: браузер их не кеширует.
    response.headers.update(NO_STORE)
    return body


@router.get(
    "/export",
    summary="Выгрузка Справки в XLSX",
    description=(
        "Те же числа, что в ответе `GET /api/v1/reference`: итоги, группы, полный состав "
        "статей, доли и выбранный период. Пересчёта в файле нет, формул тоже."
    ),
    response_class=Response,
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        200: {"content": {XLSX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
        **_RESPONSES,
    },
)
def export_reference(
    engine: Annotated[Engine, Depends(get_engine)],
    year: Year,
    month: Month = None,
    quarter: Quarter = None,
    period_from: PeriodFrom = None,
    period_to: PeriodTo = None,
) -> Response:
    result = _calculate(
        engine,
        year=year,
        month=month,
        quarter=quarter,
        period_from=period_from,
        period_to=period_to,
    )
    payload = reference_export.workbook_bytes(result)
    return Response(
        content=payload,
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{reference_export.file_name(result)}"',
            "X-Content-Type-Options": "nosniff",
            **NO_STORE,
        },
    )
