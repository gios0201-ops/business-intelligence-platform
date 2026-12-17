"""`GET /api/v1/limits…` — лимиты и ГГЭ года (фаза 2.3C, D118–D123), только чтение.

Выгрузка XLSX (`/limits/export`, фаза 2.3C3/2.3D) раскладывает по листам тот же результат,
что сводка, без пересчёта (`limits_export.py`).

Маршруты только оркеструют: `snapshot_connection` → контекст лимитов → расчёт → сериализация →
проверка модели ответа. Формул и SQL здесь нет. Изменяющих операций нет: входные значения
лимитов задаются только штатной загрузкой `LIMITS_INPUT`.

Нет активной загрузки `LIMITS_INPUT` года — это бизнес-состояние, а не ошибка: ответ 200,
`meta.available = false`, `meta.reason = "NO_LIMITS_INPUT"`, факт статей всё равно считается.
Доступ — пользователю с ролью USER или ADMIN, как у Dashboard (D63).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import Engine

from app.api.v1.dashboard import DASHBOARD_ROLES, YEAR_MAX, YEAR_MIN
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.dashboard import PERIOD_PATTERN
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.schemas.limits import (
    GgeGroupDetailResponse,
    LimitArticleDetailResponse,
    LimitsResponse,
)
from app.api.v1.security import require_role
from app.core.database import get_engine
from app.services.calculations import serialization
from app.services.calculations.context import snapshot_connection
from app.services.calculations.export import XLSX_MEDIA_TYPE
from app.services.calculations.limits import (
    article_detail_from_context,
    build_limits_context,
    gge_group_detail_from_context,
    limits_report_from_context,
)
from app.services.calculations.limits_export import file_name, workbook_bytes

router = APIRouter(prefix="/limits", tags=["limits"])

Year = Annotated[int, Query(ge=YEAR_MIN, le=YEAR_MAX, description="Календарный год лимитов")]
Code = Annotated[str, Path(min_length=1, max_length=64, description="Код справочника")]
AsOf = Annotated[
    str | None,
    Query(
        pattern=PERIOD_PATTERN,
        alias="as_of",
        description=(
            "Дата актуальности BI `гггг-мм`: месяц, по который показан факт лимитов. "
            "Без неё — год целиком"
        ),
    ),
]


def as_of_period_of(year: int, as_of: str | None) -> int | None:
    """Месяц даты актуальности BI как `гггг`*100+`мм`; `None` — ограничения нет (D147).

    Дата актуальности другого года — противоречие, а не молчаливое расширение периода:
    лимиты считаются внутри одного года, как и вся годовая аналитика.
    """
    if as_of is None:
        return None
    as_of_year, month = (int(part) for part in as_of.split("-"))
    if as_of_year != year:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query", "as_of"),
                    "msg": f"Дата актуальности задаётся внутри года лимитов: ожидался {year}",
                    "input": as_of,
                }
            ]
        )
    return as_of_year * 100 + month


_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Нет действующей сессии"},
    403: {"model": ErrorResponse, "description": "Нет роли USER или ADMIN"},
    409: {"model": ErrorResponse, "description": "Состояние данных несогласовано"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка"},
}


@router.get(
    "",
    response_model=LimitsResponse,
    summary="Лимиты и ГГЭ года",
    description=(
        "Статьи лимитов и группы ГГЭ: накопленный факт (исторический + факт года из активной "
        "версии финансового факта по подтверждённому маппингу) против бюджета статьи и "
        "итогового лимита ГГЭ. `official_*` — непрерывная цепочка закрытых месяцев, "
        "`preliminary_*` — закрытые и открытые месяцы. Итога по всем статьям нет."
    ),
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={**_RESPONSES, 404: {"model": ErrorResponse, "description": "Год недоступен"}},
)
def read_limits(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
    year: Year,
    as_of: AsOf = None,
) -> LimitsResponse:
    as_of_period = as_of_period_of(year, as_of)
    with snapshot_connection(engine) as connection:
        result = limits_report_from_context(
            build_limits_context(connection, year=year, as_of_period=as_of_period)
        )
    body = LimitsResponse.model_validate(serialization.limits_report(result))
    response.headers.update(NO_STORE)
    return body


@router.get(
    "/articles/{code}",
    response_model=LimitArticleDetailResponse,
    summary="Статья лимита: маппинг и помесячный факт",
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        **_RESPONSES,
        404: {"model": ErrorResponse, "description": "Год или статья недоступны"},
    },
)
def read_limit_article(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
    code: Code,
    year: Year,
    as_of: AsOf = None,
) -> LimitArticleDetailResponse:
    as_of_period = as_of_period_of(year, as_of)
    with snapshot_connection(engine) as connection:
        result = article_detail_from_context(
            build_limits_context(connection, year=year, as_of_period=as_of_period), code
        )
    body = LimitArticleDetailResponse.model_validate(serialization.limit_article_detail(result))
    response.headers.update(NO_STORE)
    return body


@router.get(
    "/gge-groups/{code}",
    response_model=GgeGroupDetailResponse,
    summary="Группа ГГЭ: лимит, корректировка и статьи-члены",
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        **_RESPONSES,
        404: {"model": ErrorResponse, "description": "Год или группа недоступны"},
    },
)
def read_gge_group(
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
    code: Code,
    year: Year,
    as_of: AsOf = None,
) -> GgeGroupDetailResponse:
    as_of_period = as_of_period_of(year, as_of)
    with snapshot_connection(engine) as connection:
        result = gge_group_detail_from_context(
            build_limits_context(connection, year=year, as_of_period=as_of_period), code
        )
    body = GgeGroupDetailResponse.model_validate(serialization.gge_group_detail(result))
    response.headers.update(NO_STORE)
    return body


@router.get(
    "/export",
    summary="Выгрузка лимитов и ГГЭ года в XLSX",
    description=(
        "Те же значения, что в ответе `GET /api/v1/limits`: статьи, группы ГГЭ и метаданные. "
        "Официальные и предварительные показатели — в разных столбцах; отсутствие данных — "
        "пустая ячейка, а не ноль; итога по всем статьям нет."
    ),
    response_class=Response,
    dependencies=[Depends(require_role(*DASHBOARD_ROLES))],
    responses={
        200: {"content": {XLSX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
        **_RESPONSES,
        404: {"model": ErrorResponse, "description": "Год недоступен"},
    },
)
def export_limits(
    engine: Annotated[Engine, Depends(get_engine)], year: Year, as_of: AsOf = None
) -> Response:
    as_of_period = as_of_period_of(year, as_of)
    with snapshot_connection(engine) as connection:
        result = limits_report_from_context(
            build_limits_context(connection, year=year, as_of_period=as_of_period)
        )
    return Response(
        content=workbook_bytes(result),
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name(result.meta)}"',
            "X-Content-Type-Options": "nosniff",
            **NO_STORE,
        },
    )
