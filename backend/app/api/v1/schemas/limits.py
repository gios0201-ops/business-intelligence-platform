"""Публичный контракт API лимитов и ГГЭ (фаза 2.3C, D118–D123).

Значения формирует `app.services.calculations.serialization`; модели проверяют их и описывают
в OpenAPI. Деньги и проценты — строки с двумя знаками (D48), отсутствие значения — `null`,
а не ноль. Показатели статьи и группы отдаются парами: `official_*` — только непрерывная
цепочка закрытых месяцев, `preliminary_*` — закрытые и открытые месяцы; предварительный факт
официальный не подменяет. Итога по всем статьям нет: сумма статей — не бюджет проекта.
"""

from typing import Annotated, Literal

from pydantic import Field

from app.api.v1.schemas.dashboard import (
    Actualization,
    ContractModel,
    Money,
    Percent,
    Period,
    PeriodStatus,
)

IsoDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2026-01-01"])]
Share = Annotated[str, Field(pattern=r"^\d+\.\d{6}$", examples=["1.000000"])]
LimitStatus = Literal["WITHIN_LIMIT", "EXCEEDED", "NO_DATA"]
LimitSection = Literal["PERSONNEL", "TMC", "SUBCONTRACT", "OTHER"]
ArticleReason = Literal[
    "NO_LIMITS_INPUT",
    "NOT_IN_LIMITS_INPUT",
    "NO_BUDGET",
    "ZERO_BUDGET",
    "NO_CONFIRMED_MAPPING",
    "NO_FACT_PERIODS",
    "NO_HISTORICAL_ACTUAL",
]
GgeReason = Literal["NO_LIMITS_INPUT", "NO_GGE_LIMIT", "EMPTY_GROUP", "MEMBER_NO_DATA"]
ArticleFlag = Literal["HISTORICAL_DATE_MISSING", "HISTORICAL_DATE_NOT_MONTH_BOUNDARY"]


class LimitsMetaResponse(ContractModel):
    """Состояние данных: входные значения, граница исторического факта и границы факта года."""

    year: int
    as_of_period: Period | None = Field(
        default=None,
        description="Дата актуальности BI: месяц, по который показан факт; null — весь год",
    )
    available: bool = Field(description="Есть активная загрузка LIMITS_INPUT этого года")
    reason: Literal["NO_LIMITS_INPUT"] | None
    limits_input_batch_id: int | None
    limits_input_version_no: int | None
    limits_as_of_date: IsoDate | None = Field(
        description="Дата актуальности файла прежней версии шаблона; null — файл её не несёт"
    )
    historical_actual_date: IsoDate | None = Field(
        description="Дата исторического факта, если она одна у всех статей загрузки"
    )
    official_actual_through: Period | None = Field(
        description="Последний месяц непрерывной цепочки закрытых месяцев"
    )
    preliminary_actual_through: Period | None = Field(
        description="Последний месяц с фактом (открытый или закрытый)"
    )
    official_periods: list[Period]
    preliminary_periods: list[Period]
    actualization: Actualization = Field(
        description=(
            "На какую дату актуальны месяцы, чей факт показан (D155). Это не «дата "
            "актуальности BI»: та говорит, какие месяцы смотрят, а эта — когда их обновляли"
        )
    )


class LimitArticleResponse(ContractModel):
    """Статья лимита: накопленный факт (исторический + текущий) против бюджета."""

    code: str
    name: str
    section: LimitSection
    sort_order: int
    gge_group_code: str | None
    in_limits_input: bool
    budget_rub: Money | None
    historical_actual_rub: Money | None
    historical_actual_date: IsoDate | None
    note: str | None
    flags: list[ArticleFlag]
    official_current_actual_rub: Money | None
    official_accumulated_rub: Money | None
    official_remaining_rub: Money | None
    official_remaining_pct: Percent | None
    official_utilization_pct: Percent | None
    official_exceedance_pct: Percent | None
    official_status: LimitStatus
    official_status_reason: ArticleReason | None
    official_warning: bool | None
    official_through_period: Period | None
    preliminary_current_actual_rub: Money | None
    preliminary_accumulated_rub: Money | None
    preliminary_remaining_rub: Money | None
    preliminary_remaining_pct: Percent | None
    preliminary_utilization_pct: Percent | None
    preliminary_exceedance_pct: Percent | None
    preliminary_status: LimitStatus
    preliminary_status_reason: ArticleReason | None
    preliminary_warning: bool | None
    preliminary_through_period: Period | None


class GgeGroupResponse(ContractModel):
    """Группа ГГЭ: сумма накопленных фактов статей против итогового лимита загрузки."""

    code: str
    name: str
    sort_order: int
    members: list[str]
    limit_rub: Money | None = Field(description="Итоговый лимит ГГЭ, уже с корректировкой")
    adjustment_rub: Money | None = Field(description="Корректировка источника, только для показа")
    adjustment_note: str | None
    official_current_actual_rub: Money | None
    official_accumulated_rub: Money | None
    official_remaining_rub: Money | None
    official_utilization_pct: Percent | None
    official_exceedance_pct: Percent | None
    official_status: LimitStatus
    official_status_reason: GgeReason | None
    official_missing_members: list[str]
    preliminary_current_actual_rub: Money | None
    preliminary_accumulated_rub: Money | None
    preliminary_remaining_rub: Money | None
    preliminary_utilization_pct: Percent | None
    preliminary_exceedance_pct: Percent | None
    preliminary_status: LimitStatus
    preliminary_status_reason: GgeReason | None
    preliminary_missing_members: list[str]


class LimitsResponse(ContractModel):
    """Ответ `GET /api/v1/limits`."""

    meta: LimitsMetaResponse
    articles: list[LimitArticleResponse]
    gge_groups: list[GgeGroupResponse]


class LimitMappingResponse(ContractModel):
    """Подтверждённое правило маппинга статьи, действующее в году."""

    category_code: str
    category_name: str
    share: Share
    site_code: str | None
    valid_from: IsoDate
    valid_to: IsoDate | None


class CategoryContributionResponse(ContractModel):
    category_code: str
    category_name: str
    amount_rub: Money


class LimitMonthResponse(ContractModel):
    """Месяц года: статус, вхождение в официальный и предварительный факт статьи."""

    period: Period
    status: PeriodStatus
    in_window: bool = Field(description="Месяц после даты исторического факта")
    in_official: bool
    in_preliminary: bool
    current_actual_rub: Money | None
    categories: list[CategoryContributionResponse]


class LimitArticleDetailResponse(ContractModel):
    """Ответ `GET /api/v1/limits/articles/{code}`."""

    meta: LimitsMetaResponse
    article: LimitArticleResponse
    mapping: list[LimitMappingResponse]
    months: list[LimitMonthResponse]


class GgeGroupDetailResponse(ContractModel):
    """Ответ `GET /api/v1/limits/gge-groups/{code}`: вклад члена — его показатели."""

    meta: LimitsMetaResponse
    group: GgeGroupResponse
    members: list[LimitArticleResponse]
