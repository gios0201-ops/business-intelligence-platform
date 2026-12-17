"""`GET /api/v1/dashboard` — read-only Dashboard за год (YTD), квартал или месяц (D50).

Маршрут только оркеструет: проверка параметров → одна транзакция `snapshot_connection` →
один `CalculationContext` → все расчёты → сериализация → проверка модели ответа. Формул,
SQL и обращений к таблицам фактов здесь нет.

Параметры периода взаимоисключающие: либо `month`, либо `quarter`, либо ни одного (YTD).
Фильтры `group` и `category` сужают финансовые блоки; денежный поток и численность им не
подчиняются, потому что относятся к организации целиком.

Контракт обратно совместим: старый клиент, присылающий только `year` и `month`, получает
прежние блоки без изменений, а новые блоки добавлены отдельными полями.

Доступ — только аутентифицированному пользователю с ролью USER или ADMIN (D63). Проверка
сессии выполняется до расчётов и отдельным запросом вне снимка данных.
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import Engine

from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.dashboard import PERIOD_PATTERN, DashboardResponse
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.security import require_role
from app.core import metrics
from app.core.database import get_engine
from app.services.calculations import serialization
from app.services.calculations.comparison import (
    ComparisonTarget,
    InvalidComparisonError,
    validate_target,
)
from app.services.calculations.context import build_calculation_context, snapshot_connection
from app.services.calculations.dashboard import dashboard_from_context
from app.services.calculations.details import MAX_LIMIT as DETAILS_MAX_LIMIT
from app.services.calculations.details import details_from_context
from app.services.calculations.errors import YearNotAvailableError
from app.services.calculations.export import XLSX_MEDIA_TYPE, file_name, workbook_bytes
from app.services.calculations.selection import build_selection

# Техническая граница — та же, что у календаря `dim_period` (ck_dim_period_year_range).
YEAR_MIN: Final = 2000
YEAR_MAX: Final = 2100
DASHBOARD_ROLES: Final = ("USER", "ADMIN")

router = APIRouter(tags=["dashboard"])


def _invalid_query(parameter: str, message: str, value: object) -> RequestValidationError:
    return RequestValidationError(
        [{"type": "value_error", "loc": ("query", parameter), "msg": message, "input": value}]
    )


def reject_month_and_quarter(month: int | None, quarter: int | None) -> None:
    """Месяц и квартал одновременно — противоречивый запрос, а не молчаливый приоритет."""
    if month is not None and quarter is not None:
        raise _invalid_query("quarter", "Параметры month и quarter взаимоисключающие", quarter)


PeriodFrom = Annotated[
    str | None,
    Query(
        pattern=PERIOD_PATTERN,
        description="Первый месяц диапазона `гггг-мм`; только вместе с `period_to`",
    ),
]
PeriodTo = Annotated[
    str | None,
    Query(
        pattern=PERIOD_PATTERN,
        description="Последний месяц диапазона `гггг-мм`; только вместе с `period_from`",
    ),
]


def period_range_of(
    *,
    year: int,
    month: int | None,
    quarter: int | None,
    period_from: str | None,
    period_to: str | None,
) -> tuple[int, int] | None:
    """Границы диапазона месяцев (D140) или `None`, если диапазон не запрошен.

    Диапазон задаётся только внутри одного года: версии данных, версия плана и статусы
    периодов годовые, поэтому срез через границу года в v1 отклоняется явной ошибкой, а не
    считается по половине данных.
    """
    if period_from is None and period_to is None:
        return None
    if period_from is None or period_to is None:
        missing = "period_from" if period_from is None else "period_to"
        raise _invalid_query(
            missing, "Диапазон задаётся обоими параметрами: period_from и period_to", None
        )
    if month is not None or quarter is not None:
        raise _invalid_query(
            "period_from",
            "Диапазон нельзя запрашивать вместе с month или quarter",
            period_from,
        )
    first_year, first_month = (int(part) for part in period_from.split("-"))
    last_year, last_month = (int(part) for part in period_to.split("-"))
    if first_year != year or last_year != year:
        raise _invalid_query(
            "period_from",
            f"Диапазон задаётся внутри одного года: ожидался {year}",
            f"{period_from}—{period_to}",
        )
    if first_month > last_month:
        raise _invalid_query(
            "period_to", "Конец диапазона раньше начала", f"{period_from}—{period_to}"
        )
    return first_month, last_month


CompareYear = Annotated[
    int | None,
    Query(
        ge=YEAR_MIN,
        le=YEAR_MAX,
        description="Год периода сравнения; без него — год основного периода",
    ),
]
CompareMonth = Annotated[
    int | None,
    Query(ge=1, le=12, description="Месяц сравнения 1–12; только вместе с `month`"),
]
CompareQuarter = Annotated[
    int | None,
    Query(ge=1, le=4, description="Квартал сравнения 1–4; только вместе с `quarter`"),
]


def comparison_target(
    *,
    year: int,
    month: int | None,
    quarter: int | None,
    compare_year: int | None,
    compare_month: int | None,
    compare_quarter: int | None,
    period_range: tuple[int, int] | None = None,
) -> ComparisonTarget | None:
    """Выбранный пользователем период сравнения или `None` — предыдущий по умолчанию.

    Без `compare_*` ответ такой же, как раньше: старые ссылки `?year=2026&month=8`
    по-прежнему сравнивают с предыдущим месяцем. Противоречивое сравнение (месяц с
    кварталом, режим «весь год», период с самим собой) — 422, а не молчаливая подмена.
    """
    if compare_month is None and compare_quarter is None:
        if compare_year is not None:
            raise _invalid_query(
                "compare_year",
                "compare_year задаётся только вместе с compare_month или compare_quarter",
                compare_year,
            )
        return None
    if compare_month is not None and compare_quarter is not None:
        raise _invalid_query(
            "compare_quarter",
            "Параметры compare_month и compare_quarter взаимоисключающие",
            compare_quarter,
        )
    target = ComparisonTarget(
        year=year if compare_year is None else compare_year,
        month=compare_month,
        quarter=compare_quarter,
    )
    try:
        validate_target(
            year=year, month=month, quarter=quarter, target=target, period_range=period_range
        )
    except InvalidComparisonError as error:
        parameter = "compare_month" if compare_month is not None else "compare_quarter"
        raise _invalid_query(parameter, str(error), compare_month or compare_quarter) from None
    return target


@router.get(
    "/dashboard",
    response_model=DashboardResponse,
    summary="Dashboard за год (YTD) или месяц",
    description=(
        "Без `month` — режим `YTD`: факт по непрерывной цепочке закрытых месяцев и полный "
        "годовой план отдельно. С `month` — выбранный месяц. Все блоки считаются по одному "
        "снимку данных. Деньги и проценты — строки с двумя знаками, отсутствие значения — null. "
        "Сравнение по умолчанию — с предыдущим периодом; `compare_month` / `compare_quarter` "
        "(и `compare_year`) выбирают другой период того же типа."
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
def read_dashboard(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
    year: Annotated[int, Query(ge=YEAR_MIN, le=YEAR_MAX, description="Календарный год")],
    month: Annotated[
        int | None, Query(ge=1, le=12, description="Месяц 1–12; без него — режим YTD")
    ] = None,
    quarter: Annotated[
        int | None, Query(ge=1, le=4, description="Квартал 1–4; нельзя вместе с month")
    ] = None,
    period_from: PeriodFrom = None,
    period_to: PeriodTo = None,
    group: Annotated[
        str | None, Query(max_length=32, description="Код группы статей для фильтра")
    ] = None,
    category: Annotated[
        str | None, Query(max_length=64, description="Код категории для фильтра")
    ] = None,
    compare_year: CompareYear = None,
    compare_month: CompareMonth = None,
    compare_quarter: CompareQuarter = None,
) -> DashboardResponse:
    reject_month_and_quarter(month, quarter)
    period_range = period_range_of(
        year=year, month=month, quarter=quarter, period_from=period_from, period_to=period_to
    )
    compare = comparison_target(
        year=year,
        month=month,
        quarter=quarter,
        compare_year=compare_year,
        compare_month=compare_month,
        compare_quarter=compare_quarter,
        period_range=period_range,
    )
    if period_range is not None:
        mode = "RANGE"
    elif quarter is not None:
        mode = "QUARTER"
    elif month is not None:
        mode = "MONTH"
    else:
        mode = "YTD"
    # Неизвестный год — ожидаемый отказ; несогласованные данные и прочие ошибки — сбой.
    with metrics.track_operation(
        metrics.DASHBOARD_REQUESTS,
        metrics.DASHBOARD_DURATION,
        rejections=(YearNotAvailableError,),
        mode=mode,
    ):
        with snapshot_connection(engine) as connection:
            context = build_calculation_context(connection, year=year)
            selection = build_selection(
                groups=context.groups,
                categories=context.categories,
                group_code=group,
                category_code=category,
            )
            result = dashboard_from_context(
                context,
                month=month,
                quarter=quarter,
                period_range=period_range,
                selection=selection,
                compare=compare,
            )
        body = DashboardResponse.model_validate(serialization.dashboard(result))
    # Управленческие данные меняются импортом и закрытием периодов: браузер их не кеширует.
    response.headers.update(NO_STORE)
    return body


@router.get(
    "/dashboard/export",
    summary="Выгрузка текущего аналитического среза в XLSX",
    description=(
        "Те же числа, что в ответе `GET /api/v1/dashboard`, разложенные по листам: сводка, "
        "план-факт, сравнение периодов, драйверы и детализация. Фильтр записан в файл."
    ),
    response_class=Response,
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        200: {"content": {XLSX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
        401: {"model": ErrorResponse, "description": "Нет действующей сессии"},
        403: {"model": ErrorResponse, "description": "Нет роли USER или ADMIN"},
        404: {"model": ErrorResponse, "description": "Год или значение фильтра недоступны"},
        409: {"model": ErrorResponse, "description": "Состояние данных несогласовано"},
        500: {"model": ErrorResponse, "description": "Внутренняя ошибка"},
    },
)
def export_dashboard(
    engine: Annotated[Engine, Depends(get_engine)],
    year: Annotated[int, Query(ge=YEAR_MIN, le=YEAR_MAX, description="Календарный год")],
    month: Annotated[int | None, Query(ge=1, le=12, description="Месяц 1–12")] = None,
    quarter: Annotated[int | None, Query(ge=1, le=4, description="Квартал 1–4")] = None,
    period_from: PeriodFrom = None,
    period_to: PeriodTo = None,
    group: Annotated[str | None, Query(max_length=32, description="Код группы")] = None,
    category: Annotated[str | None, Query(max_length=64, description="Код категории")] = None,
    compare_year: CompareYear = None,
    compare_month: CompareMonth = None,
    compare_quarter: CompareQuarter = None,
) -> Response:
    reject_month_and_quarter(month, quarter)
    period_range = period_range_of(
        year=year, month=month, quarter=quarter, period_from=period_from, period_to=period_to
    )
    compare = comparison_target(
        year=year,
        month=month,
        quarter=quarter,
        compare_year=compare_year,
        compare_month=compare_month,
        compare_quarter=compare_quarter,
        period_range=period_range,
    )
    with snapshot_connection(engine) as connection:
        context = build_calculation_context(connection, year=year)
        selection = build_selection(
            groups=context.groups,
            categories=context.categories,
            group_code=group,
            category_code=category,
        )
        # Выгрузка берёт те же расчёты, что и Dashboard: своей математики у XLSX нет.
        result = dashboard_from_context(
            context,
            month=month,
            quarter=quarter,
            period_range=period_range,
            selection=selection,
            compare=compare,
        )
        details = details_from_context(
            context,
            month=month,
            quarter=quarter,
            period_range=period_range,
            selection=selection,
            limit=DETAILS_MAX_LIMIT,
        )
    content = workbook_bytes(result, details)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name(result)}"',
            "X-Content-Type-Options": "nosniff",
            **NO_STORE,
        },
    )
