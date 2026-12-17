# Modified for the Nova BI demo edition. See NOTICE.
"""Публичный контракт ответа `GET /api/v1/dashboard` (D51).

Значения формирует `app.services.calculations.serialization`; модели здесь проверяют их и
описывают в OpenAPI. Деньги, проценты и средние — строки с двумя знаками после точки
(D48), а не `Decimal`/`float`: так FastAPI не может сериализовать их иначе.

Модели строгие (`strict`, `extra="forbid"`): лишнее или переименованное поле — ошибка
сервера, а не молча изменившийся контракт.
"""

from datetime import date as datetime_date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MONEY_PATTERN = r"^-?\d+\.\d{2}$"
PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

Money = Annotated[
    str, Field(pattern=MONEY_PATTERN, description="Рубли, 2 знака", examples=["5615321000.00"])
]
Percent = Annotated[
    str, Field(pattern=MONEY_PATTERN, description="Проценты, 2 знака", examples=["44.03"])
]
Average = Annotated[
    str, Field(pattern=MONEY_PATTERN, description="Среднее, 2 знака", examples=["1875.50"])
]
Period = Annotated[str, Field(pattern=PERIOD_PATTERN, examples=["2026-08"])]

PeriodStatus = Literal["CLOSED", "OPEN", "NO_DATA"]
# Почему процент к базе не рассчитан при известных значениях (D59): нулевая база, разные
# знаки значения и базы, нулевое значение при отрицательной базе.
PctReason = Literal["ZERO_BASE", "SIGN_MISMATCH", "ZERO_VALUE"]
DashboardMode = Literal["YTD", "MONTH", "QUARTER", "RANGE"]
# Актуализирован ли выбранный период целиком (D153).
ActualizationStatus = Literal["COMPLETE", "INCOMPLETE", "NONE"]
Direction = Literal["UP", "DOWN", "FLAT"]
Severity = Literal["INFO", "ATTENTION"]
DriverLevel = Literal["GROUP", "CATEGORY"]
GroupKind = Literal["income", "expense"]
PlanLevel = Literal["GROUP", "CATEGORY", "NONE"]
# База сравнения: предыдущий период по умолчанию или выбранный пользователем.
ComparisonBasis = Literal["PREVIOUS", "SELECTED"]


class ContractModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


# --- meta -------------------------------------------------------------------------


class RequestedPeriodStatus(ContractModel):
    """Статус одного запрошенного периода: из чего сложился итог среза (D140)."""

    period: Period
    status: PeriodStatus


class Actualization(ContractModel):
    """Дата актуализации выбранного периода (D153).

    `COMPLETE` — период актуализирован целиком, `effective_date` — самая старая из дат его
    месяцев: до неё период актуален весь. `INCOMPLETE` — часть месяцев без даты, общей даты
    нет, `missing_periods` называет эти месяцы. `NONE` — период ни разу не актуализировали.
    """

    status: ActualizationStatus
    effective_date: datetime_date | None
    missing_periods: list[Period] = []


class DashboardMeta(ContractModel):
    """Состояние данных ответа; период и граница YTD — по статусам `FIN_FACT`."""

    year: int
    month: int | None
    quarter: int | None = None
    #: Границы выбранного диапазона месяцев; заполнены только в режиме `RANGE` (D140).
    period_from: Period | None = None
    period_to: Period | None = None
    mode: DashboardMode
    requested_period: Period | None
    requested_periods: list[Period] = []
    requested_period_statuses: list[RequestedPeriodStatus] = []
    requested_period_status: PeriodStatus | None
    preliminary: bool
    last_closed_period: Period | None
    fact_through_period: Period | None
    plan_version_code: str | None
    opening_balance_confirmed: bool | None
    limits_available: bool
    limits_reason: str | None
    actualization: Actualization


# --- финансы ----------------------------------------------------------------------


# Метрики перечислены в каждой модели явно, а не наследуются: при наследовании Pydantic
# выводит поля родителя первыми, и `code`/`name` оказались бы в JSON после сумм.


class MetricValues(ContractModel):
    fact: Money | None
    plan: Money | None
    variance_amount: Money | None
    variance_pct: Percent | None
    progress_pct: Percent | None
    pct_reason: PctReason | None


class FinanceGroup(ContractModel):
    """Группа сводки; `share_pct` — доля расходной группы в итоге расходов (D157).

    У доходной группы доли нет (`null`): на Dashboard доход отдельным показателем не
    выводится, а доля от итога расходов для него бессмысленна.
    """

    code: str
    name: str
    kind: GroupKind
    fact: Money | None
    plan: Money | None
    variance_amount: Money | None
    variance_pct: Percent | None
    progress_pct: Percent | None
    pct_reason: PctReason | None
    share_pct: Percent | None


class FinanceTotals(ContractModel):
    income: MetricValues
    expenses: MetricValues
    net_cashflow: MetricValues


class FullYearPlanItem(ContractModel):
    code: str
    name: str
    kind: GroupKind
    plan: Money | None


class FinanceSummaryResponse(ContractModel):
    """Пять групп и итоги за месяц или YTD; полный годовой план — отдельно."""

    groups: list[FinanceGroup]
    totals: FinanceTotals
    full_year_plan: list[FullYearPlanItem]


class PlanFactCategory(ContractModel):
    code: str
    name: str
    sort_order: int
    fact: Money | None
    plan: Money | None
    variance_amount: Money | None
    variance_pct: Percent | None
    progress_pct: Percent | None
    pct_reason: PctReason | None


class PlanFactGroup(ContractModel):
    code: str
    name: str
    kind: GroupKind
    plan_level: PlanLevel
    fact: Money | None
    plan: Money | None
    variance_amount: Money | None
    variance_pct: Percent | None
    progress_pct: Percent | None
    pct_reason: PctReason | None
    categories: list[PlanFactCategory]


class PlanFactResponse(ContractModel):
    """Дерево «группа → категории»; план группы по категориям не размазывается."""

    groups: list[PlanFactGroup]


# --- денежный поток и динамика ------------------------------------------------------


class CashflowPeriod(ContractModel):
    period: Period
    status: PeriodStatus
    preliminary: bool
    opening_balance: Money | None
    income: Money | None
    expenses: Money | None
    net_cashflow: Money | None
    closing_balance: Money | None


class CashflowResponse(ContractModel):
    """Цепочка остатка: YTD — закрытые месяцы; режим месяца — только выбранный месяц."""

    opening_balance: Money | None
    opening_balance_confirmed: bool | None
    closing_balance: Money | None
    periods: list[CashflowPeriod]


class DynamicsPeriod(ContractModel):
    period: Period
    status: PeriodStatus
    preliminary: bool
    income_fact: Money | None
    expenses_fact: Money | None
    net_cashflow_fact: Money | None
    income_plan: Money | None
    expenses_plan: Money | None
    net_cashflow_plan: Money | None
    closing_balance_fact: Money | None
    income_fact_cumulative: Money | None = None
    expenses_fact_cumulative: Money | None = None
    net_cashflow_fact_cumulative: Money | None = None
    income_plan_cumulative: Money | None = None
    expenses_plan_cumulative: Money | None = None
    net_cashflow_plan_cumulative: Money | None = None


class DynamicsResponse(ContractModel):
    """Всегда 12 месяцев года независимо от режима."""

    periods: list[DynamicsPeriod]


# --- структуры и Top-N --------------------------------------------------------------


class StructureItem(ContractModel):
    code: str
    name: str
    amount: Money
    share_pct: Percent | None


class Structure(ContractModel):
    total: Money | None
    items: list[StructureItem]


class StructuresResponse(ContractModel):
    expenses: Structure
    income_categories: Structure
    project_categories: Structure


class TopExpenseItem(ContractModel):
    rank: int
    group_code: str
    group_name: str
    category_code: str
    category_name: str
    amount: Money
    share_pct: Percent | None


class TopExpensesResponse(ContractModel):
    limit: int
    total_expenses: Money | None
    excluded_zero: int
    negative_included: int
    items: list[TopExpenseItem]


# --- численность и лимиты -----------------------------------------------------------


class HeadcountAverage(ContractModel):
    code: str
    average: Average | None


class HeadcountGroup(ContractModel):
    code: str
    name: str
    parent_code: str | None
    plan: int | None
    fact: int | None
    variance_count: int | None
    variance_pct: Percent | None


class HeadcountPeriod(ContractModel):
    period: Period
    status: PeriodStatus
    preliminary: bool
    groups: list[HeadcountGroup]


class HeadcountResponse(ContractModel):
    """Численность; состояние периода блока — по статусам `HEADCOUNT_FACT`."""

    requested_period_status: PeriodStatus | None
    preliminary: bool
    last_closed_period: Period | None
    average_closed_actual: list[HeadcountAverage] = Field(
        description="Среднее факта только по CLOSED-месяцам с фактом; не среднее выбранного месяца"
    )
    average_periods: list[Period]
    periods: list[HeadcountPeriod]


class LimitsResponse(ContractModel):
    available: bool
    reason: str | None
    details: str | None


# --- аналитика ------------------------------------------------------------------------


class PeriodRefResponse(ContractModel):
    """Период расчёта: месяц, квартал или YTD вместе с его состоянием."""

    mode: DashboardMode
    period: Period | None
    quarter: int | None
    periods: list[Period]
    status: PeriodStatus | None
    preliminary: bool
    has_fact: bool


class YtdTotals(ContractModel):
    income: MetricValues
    expenses: MetricValues
    net_cashflow: MetricValues


class YtdResponse(ContractModel):
    """Накопленный итог года: непрерывная цепочка CLOSED от января до конца выбранного периода.

    Открытый и NO_DATA-месяц в итог не входят (D46); пустая цепочка — null, а не ноль.
    """

    periods: list[Period]
    period_from: Period | None
    period_to: Period | None
    totals: YtdTotals
    groups: list[FinanceGroup]


class ComparisonMetricResponse(ContractModel):
    """Показатель в сравнении периодов: сравнивается факт с фактом, план сюда не входит."""

    key: str
    name: str
    kind: GroupKind | None
    current: Money | None
    previous: Money | None
    delta: Money | None
    delta_pct: Percent | None
    direction: Direction | None
    delta_pct_reason: PctReason | None


class ComparisonResponse(ContractModel):
    """Сравнение периода A с базой B; недоступность — состояние, не ошибка.

    `previous` — база сравнения B: предыдущий сопоставимый период (`basis = PREVIOUS`) или
    период, выбранный пользователем (`basis = SELECTED`). `adjacent` — B непосредственно
    предшествует A: только тогда изменение можно называть MoM/QoQ.
    """

    available: bool
    reason: str | None
    basis: ComparisonBasis
    adjacent: bool
    current: PeriodRefResponse
    previous: PeriodRefResponse | None
    totals: list[ComparisonMetricResponse]
    groups: list[ComparisonMetricResponse]


class DriverItemResponse(ContractModel):
    """Вклад строки справочника: арифметика, а не причина."""

    group_code: str
    group_name: str
    kind: GroupKind
    category_code: str | None
    category_name: str | None
    level: DriverLevel
    base: Money | None
    current: Money | None
    contribution: Money
    share_pct: Percent | None


class DriverSetResponse(ContractModel):
    """Разложение одного отклонения; `unattributed` — часть без плана, а не ноль."""

    kind: Literal["VARIANCE", "COMPARISON"]
    available: bool
    reason: str | None
    total: Money | None
    attributed: Money | None
    unattributed: Money | None
    items: list[DriverItemResponse]


class DriversResponse(ContractModel):
    variance: DriverSetResponse
    comparison: DriverSetResponse


class RankingsResponse(ContractModel):
    """Сортировки поверх вкладов: отрицательные значения не отбрасываются (DQ-13)."""

    limit: int
    variance: list[DriverItemResponse]
    growth: list[DriverItemResponse]
    decline: list[DriverItemResponse]


class DatasetStateResponse(ContractModel):
    dataset_type: str
    active_periods: int
    first_period: Period | None
    last_period: Period | None
    last_applied_at: str | None


class PeriodStatusResponse(ContractModel):
    period: Period
    status: PeriodStatus


class DataQualityResponse(ContractModel):
    """Происхождение и актуальность показанных данных."""

    plan_version_code: str | None
    opening_balance_confirmed: bool | None
    last_applied_at: str | None
    last_applied_dataset: str | None
    datasets: list[DatasetStateResponse]
    period_statuses: list[PeriodStatusResponse]


class StatementResponse(ContractModel):
    """Детерминированное утверждение: код, важность и машинные значения.

    Текст собирает клиент по коду: форматирование денег и процентов живёт на фронтенде.
    """

    code: str
    severity: Severity
    values: dict[str, str | int | None]


class FiltersResponse(ContractModel):
    group: str | None
    category: str | None


# --- ответ ----------------------------------------------------------------------------


class DashboardResponse(ContractModel):
    meta: DashboardMeta
    finance_summary: FinanceSummaryResponse
    plan_fact: PlanFactResponse
    cashflow: CashflowResponse
    structures: StructuresResponse
    top_expenses: TopExpensesResponse
    dynamics: DynamicsResponse
    headcount: HeadcountResponse
    limits: LimitsResponse
    selected_period: PeriodRefResponse | None = None
    ytd: YtdResponse | None = None
    comparison: ComparisonResponse | None = None
    drivers: DriversResponse | None = None
    rankings: RankingsResponse | None = None
    data_quality: DataQualityResponse | None = None
    insights: list[StatementResponse] = []
    alerts: list[StatementResponse] = []
    filters: FiltersResponse | None = None
