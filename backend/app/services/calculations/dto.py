"""Типизированные результаты расчётов.

Наружу отдаются только эти структуры, а не ORM-модели. Деньги — `Decimal` в рублях;
`None` означает «данных нет» и никогда не подменяется нулём.

Проценты квантуются до 0,01 процентного пункта: это делает результаты детерминированными
для тестов и не является форматированием для показа.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Literal

PERCENT_EXPONENT: Final = Decimal("0.01")
HUNDRED: Final = Decimal("100")


def percent(numerator: Decimal | None, denominator: Decimal | None) -> Decimal | None:
    """Доля в процентах. `None`, если делить не на что или нечего.

    Ноль в знаменателе не превращается в бесконечность и не подменяется нулём:
    процент просто не определён.
    """
    if numerator is None or denominator is None or denominator == 0:
        return None
    return (numerator / denominator * HUNDRED).quantize(PERCENT_EXPONENT, rounding=ROUND_HALF_UP)


# Почему процент к базе не рассчитан (D59). Это не отсутствие данных: сумма отклонения в рублях
# есть, а процент был бы бессмысленным или вводил бы в заблуждение знаком.
PCT_ZERO_BASE: Final = "ZERO_BASE"
PCT_SIGN_MISMATCH: Final = "SIGN_MISMATCH"
PCT_ZERO_VALUE: Final = "ZERO_VALUE"


@dataclass(frozen=True, slots=True)
class BasePercents:
    """Изменение к базе и отношение к базе в процентах либо причина, по которой их нет."""

    change_pct: Decimal | None = None
    ratio_pct: Decimal | None = None
    reason: str | None = None


def base_percents(value: Decimal | None, base: Decimal | None) -> BasePercents:
    """Проценты значения к базе, которая может быть отрицательной (D59, вариант D).

    База — план (план-факт) или период сравнения:

    * база > 0, значение ≥ 0 — обычные формулы: `(value − base) / base`, `value / base`
      (нулевое значение при положительной базе — осмысленные −100 % и 0 %);
    * база < 0, значение < 0 — изменение делится на модуль базы, чтобы знак процента совпадал
      с направлением изменения в рублях: `(value − base) / |base|`; отношение `value / base`
      остаётся сопоставимым (дефицит 105 % от планового);
    * база = 0 — `ZERO_BASE`; значение другого знака, чем база, — `SIGN_MISMATCH`; нулевое
      значение при отрицательной базе — `ZERO_VALUE`: процентов нет, причина передаётся дальше.

    Нет значения или базы — процентов нет и причины нет: это отсутствие данных, а не D59.
    """
    if value is None or base is None:
        return BasePercents()
    if base == 0:
        return BasePercents(reason=PCT_ZERO_BASE)
    if base > 0:
        if value < 0:
            return BasePercents(reason=PCT_SIGN_MISMATCH)
        return BasePercents(change_pct=percent(value - base, base), ratio_pct=percent(value, base))
    if value == 0:
        return BasePercents(reason=PCT_ZERO_VALUE)
    if value > 0:
        return BasePercents(reason=PCT_SIGN_MISMATCH)
    return BasePercents(change_pct=percent(value - base, abs(base)), ratio_pct=percent(value, base))


@dataclass(frozen=True, slots=True)
class Metrics:
    """Факт, план и производные показатели одной строки отчёта.

    `pct_reason` — почему нет процентов отклонения и выполнения при известных факте и плане
    (D59); `None`, если проценты посчитаны или данных нет.
    """

    fact: Decimal | None = None
    plan: Decimal | None = None
    variance_amount: Decimal | None = None
    variance_pct: Decimal | None = None
    progress_pct: Decimal | None = None
    pct_reason: str | None = None

    @classmethod
    def of(cls, fact: Decimal | None, plan: Decimal | None) -> "Metrics":
        variance = None if fact is None or plan is None else fact - plan
        percents = base_percents(fact, plan)
        return cls(
            fact=fact,
            plan=plan,
            variance_amount=variance,
            variance_pct=percents.change_pct,
            progress_pct=percents.ratio_pct,
            pct_reason=percents.reason,
        )


@dataclass(frozen=True, slots=True)
class GroupMetrics:
    """Показатели группы статей.

    `share_pct` — доля группы в итоге своего вида за тот же период: у расходной группы это
    доля от итога расходов (D157). Считается от точных сумм периода, а не усреднением
    месячных процентов. `None` — доли нет: итог неизвестен или равен нулю (NULL ≠ 0), либо
    вид группы долю не считает (доход на Dashboard отдельным показателем не выводится).
    """

    code: str
    name: str
    kind: str
    metrics: Metrics
    share_pct: Decimal | None = None


@dataclass(frozen=True, slots=True)
class CategoryMetrics:
    """Показатели категории внутри группы."""

    code: str
    name: str
    sort_order: int
    metrics: Metrics


@dataclass(frozen=True, slots=True)
class GroupBreakdown:
    """Группа с разбивкой по категориям (план может существовать только у группы)."""

    code: str
    name: str
    kind: str
    metrics: Metrics
    plan_level: str
    categories: tuple[CategoryMetrics, ...] = ()


ActualizationStatus = Literal["COMPLETE", "INCOMPLETE", "NONE"]


@dataclass(frozen=True, slots=True)
class ActualizationState:
    """Дата актуализации выбранного периода (D153).

    `COMPLETE` — все данные периода актуализированы, `effective_date` — самая старая из дат:
    период целиком актуален только до неё. `INCOMPLETE` — часть месяцев без даты, общей даты
    не существует, и `missing_periods` называет эти месяцы. `NONE` — дат нет нигде.
    """

    status: ActualizationStatus
    effective_date: date | None
    missing_periods: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CalculationMetadata:
    """Состояние данных, по которому будущий API строит предупреждения."""

    year: int
    period_id: int | None
    period_status: str | None
    preliminary: bool
    last_closed_period: int | None
    fact_through_period: int | None
    opening_balance_confirmed: bool | None
    limits_available: bool
    limits_reason: str | None = None
    plan_version_code: str | None = None
    mode: str = "YTD"
    quarter: int | None = None
    periods: tuple[int, ...] = ()
    #: Статус каждого запрошенного периода: пользователь видит, из чего сложился итог.
    period_statuses: tuple[tuple[int, str], ...] = ()
    #: Дата актуализации выбранного периода (D153).
    actualization: ActualizationState = ActualizationState(
        status="NONE", effective_date=None, missing_periods=()
    )


@dataclass(frozen=True, slots=True)
class FinanceSummary:
    """Сводка доходов и расходов за период или YTD."""

    metadata: CalculationMetadata
    groups: tuple[GroupMetrics, ...]
    total_income: Metrics
    total_expenses: Metrics
    net_cashflow: Metrics
    full_year_plan: tuple[GroupMetrics, ...] = ()

    def group(self, code: str) -> GroupMetrics | None:
        return next((item for item in self.groups if item.code == code), None)


@dataclass(frozen=True, slots=True)
class ReferenceLine:
    """Статья состава «Справки»: сумма факта и доля от итога раздела (D143)."""

    code: str
    name: str
    amount: Decimal | None
    share_pct: Decimal | None


@dataclass(frozen=True, slots=True)
class ReferenceGroup:
    """Группа справочника со своим полным составом статей."""

    code: str
    name: str
    amount: Decimal | None
    share_pct: Decimal | None
    items: tuple[ReferenceLine, ...]


@dataclass(frozen=True, slots=True)
class ReferenceSection:
    """Раздел Справки: итог — знаменатель всех долей раздела (D144)."""

    kind: str
    total: Decimal | None
    groups: tuple[ReferenceGroup, ...]


@dataclass(frozen=True, slots=True)
class ReferenceCalculations:
    """Справка за выбранный период: те же числа, что у Dashboard за тот же период."""

    year: int
    month: int | None
    quarter: int | None
    period_range: tuple[int, int] | None
    finance: FinanceSummary
    income: ReferenceSection
    expenses: ReferenceSection


@dataclass(frozen=True, slots=True)
class PlanFactBreakdown:
    """План и факт по группам с детализацией до категорий."""

    metadata: CalculationMetadata
    groups: tuple[GroupBreakdown, ...]


@dataclass(frozen=True, slots=True)
class CashflowPeriod:
    """Денежный поток одного месяца."""

    period_id: int
    status: str
    preliminary: bool
    opening_balance: Decimal | None
    income: Decimal | None
    expenses: Decimal | None
    net_cashflow: Decimal | None
    closing_balance: Decimal | None


@dataclass(frozen=True, slots=True)
class Cashflow:
    """Цепочка денежного потока и происхождение начального остатка."""

    metadata: CalculationMetadata
    periods: tuple[CashflowPeriod, ...]
    opening_balance: Decimal | None
    opening_balance_confirmed: bool | None
    closing_balance: Decimal | None


@dataclass(frozen=True, slots=True)
class StructureItem:
    """Элемент структуры: сумма и доля от итога."""

    code: str
    name: str
    amount: Decimal
    share_pct: Decimal | None


@dataclass(frozen=True, slots=True)
class Structure:
    """Структура факта по группам или категориям."""

    kind: str
    total: Decimal | None
    items: tuple[StructureItem, ...]


@dataclass(frozen=True, slots=True)
class TopExpense:
    """Строка Top-N расходов."""

    rank: int
    group_code: str
    group_name: str
    category_code: str
    category_name: str
    amount: Decimal
    share_pct: Decimal | None


@dataclass(frozen=True, slots=True)
class TopExpenses:
    """Top-N категорий расходов с итогом, от которого считаются доли."""

    metadata: CalculationMetadata
    limit: int
    total_expenses: Decimal | None
    items: tuple[TopExpense, ...]
    excluded_zero: int = 0
    negative_included: int = 0


@dataclass(frozen=True, slots=True)
class DynamicsPeriod:
    """Месяц годовой динамики: факт, план и статус."""

    period_id: int
    status: str
    preliminary: bool
    income_fact: Decimal | None
    expenses_fact: Decimal | None
    net_cashflow_fact: Decimal | None
    income_plan: Decimal | None
    expenses_plan: Decimal | None
    net_cashflow_plan: Decimal | None
    closing_balance_fact: Decimal | None
    income_fact_cumulative: Decimal | None = None
    expenses_fact_cumulative: Decimal | None = None
    net_cashflow_fact_cumulative: Decimal | None = None
    income_plan_cumulative: Decimal | None = None
    expenses_plan_cumulative: Decimal | None = None
    net_cashflow_plan_cumulative: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Dynamics:
    """Помесячная динамика за год (всегда 12 периодов)."""

    metadata: CalculationMetadata
    periods: tuple[DynamicsPeriod, ...]


@dataclass(frozen=True, slots=True)
class HeadcountGroupMetrics:
    """Численность одной группы персонала."""

    code: str
    name: str
    parent_code: str | None
    plan: Decimal | None
    fact: Decimal | None
    variance_count: Decimal | None
    variance_pct: Decimal | None


@dataclass(frozen=True, slots=True)
class HeadcountPeriod:
    """Численность за один месяц."""

    period_id: int
    status: str
    preliminary: bool
    groups: tuple[HeadcountGroupMetrics, ...]


@dataclass(frozen=True, slots=True)
class Headcount:
    """Численность: помесячный ряд и средние по закрытым месяцам с фактом."""

    metadata: CalculationMetadata
    periods: tuple[HeadcountPeriod, ...]
    average_actual: dict[str, Decimal | None] = field(default_factory=dict)
    average_periods: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class LimitsAvailability:
    """Доступность лимитов года: есть ли активная загрузка `LIMITS_INPUT` этого года (D118)."""

    available: bool
    reason: str | None = None
    details: str | None = None


# --- лимиты и ГГЭ (фаза 2.3C, D118–D123) ----------------------------------------------

LIMIT_STATUS_WITHIN: Final = "WITHIN_LIMIT"
LIMIT_STATUS_EXCEEDED: Final = "EXCEEDED"
LIMIT_STATUS_NO_DATA: Final = "NO_DATA"


@dataclass(frozen=True, slots=True)
class LimitMeasures:
    """Показатели статьи по одному набору месяцев: официальному или предварительному.

    `current_actual` — факт года по маппингу за месяцы набора после даты исторического факта;
    `accumulated` — исторический + текущий. Проценты считаются от бюджета; у статуса
    `NO_DATA` проценты и предупреждение — `None`, `status_reason` объясняет почему.
    """

    current_actual: Decimal | None
    accumulated: Decimal | None
    remaining: Decimal | None
    remaining_pct: Decimal | None
    utilization_pct: Decimal | None
    exceedance_pct: Decimal | None
    status: str
    status_reason: str | None
    warning: bool | None
    periods: tuple[int, ...]

    @property
    def through_period(self) -> int | None:
        return self.periods[-1] if self.periods else None


@dataclass(frozen=True, slots=True)
class LimitMappingRule:
    """Подтверждённое правило маппинга статьи на категорию, как оно применяется."""

    category_code: str
    category_name: str
    share: Decimal
    site_code: str | None
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class LimitArticleResult:
    """Статья лимита: входные значения активной загрузки и расчёт от активного факта."""

    code: str
    name: str
    section: str
    sort_order: int
    gge_group_code: str | None
    in_limits_input: bool
    budget: Decimal | None
    historical_actual: Decimal | None
    historical_actual_date: date | None
    note: str | None
    flags: tuple[str, ...]
    mapping: tuple[LimitMappingRule, ...]
    official: LimitMeasures
    preliminary: LimitMeasures


@dataclass(frozen=True, slots=True)
class GgeMeasures:
    """Показатели группы ГГЭ по одному набору месяцев; неполная группа — `NO_DATA` (D122)."""

    current_actual: Decimal | None
    accumulated: Decimal | None
    remaining: Decimal | None
    utilization_pct: Decimal | None
    exceedance_pct: Decimal | None
    status: str
    status_reason: str | None
    missing_members: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GgeGroupResult:
    """Группа ГГЭ: итоговый лимит загрузки, корректировка для показа и расчёт по членам."""

    code: str
    name: str
    sort_order: int
    members: tuple[str, ...]
    limit: Decimal | None
    adjustment: Decimal | None
    adjustment_note: str | None
    official: GgeMeasures
    preliminary: GgeMeasures


@dataclass(frozen=True, slots=True)
class LimitsMetadata:
    """Состояние данных расчёта лимитов года; дата загрузки бизнес-датой не является."""

    year: int
    available: bool
    reason: str | None
    limits_input_batch_id: int | None
    limits_input_version_no: int | None
    limits_as_of_date: date | None
    historical_actual_date: date | None
    official_periods: tuple[int, ...]
    preliminary_periods: tuple[int, ...]
    #: Месяц, по который смотрят лимиты (дата актуальности BI, D147); `None` — весь год.
    as_of_period: int | None = None
    #: На какую дату актуальны месяцы, чей факт показан (D155). Это не «дата актуальности
    #: BI» (D147): та говорит, какие месяцы смотрят, а эта — когда их данные обновляли.
    actualization: ActualizationState = ActualizationState(
        status="NONE", effective_date=None, missing_periods=()
    )

    @property
    def official_actual_through(self) -> int | None:
        return self.official_periods[-1] if self.official_periods else None

    @property
    def preliminary_actual_through(self) -> int | None:
        return self.preliminary_periods[-1] if self.preliminary_periods else None


@dataclass(frozen=True, slots=True)
class LimitsReport:
    """Сводка лимитов года: статьи и группы ГГЭ одного снимка данных."""

    meta: LimitsMetadata
    articles: tuple[LimitArticleResult, ...]
    gge_groups: tuple[GgeGroupResult, ...]


@dataclass(frozen=True, slots=True)
class CategoryContribution:
    """Вклад категории в факт статьи за месяц (с долей правила маппинга)."""

    category_code: str
    category_name: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class LimitMonth:
    """Месяц года в детализации статьи: статус, вхождение в наборы и факт по маппингу."""

    period_id: int
    status: str
    in_window: bool
    in_official: bool
    in_preliminary: bool
    current_actual: Decimal | None
    categories: tuple[CategoryContribution, ...]


@dataclass(frozen=True, slots=True)
class LimitArticleDetail:
    """Статья лимита с маппингом и помесячной разбивкой факта."""

    meta: LimitsMetadata
    article: LimitArticleResult
    months: tuple[LimitMonth, ...]


@dataclass(frozen=True, slots=True)
class GgeGroupDetail:
    """Группа ГГЭ со строками статей-членов (их вклад — их показатели)."""

    meta: LimitsMetadata
    group: GgeGroupResult
    members: tuple[LimitArticleResult, ...]


DIRECTION_UP: Final = "UP"
DIRECTION_DOWN: Final = "DOWN"
DIRECTION_FLAT: Final = "FLAT"

SEVERITY_INFO: Final = "INFO"
SEVERITY_ATTENTION: Final = "ATTENTION"


def direction(delta: Decimal | None) -> str | None:
    """Направление изменения. Нейтрально: «больше/меньше», а не «лучше/хуже»."""
    if delta is None:
        return None
    if delta > 0:
        return DIRECTION_UP
    if delta < 0:
        return DIRECTION_DOWN
    return DIRECTION_FLAT


@dataclass(frozen=True, slots=True)
class PeriodRef:
    """Период расчёта: месяц, квартал, диапазон или YTD вместе с его состоянием."""

    mode: str
    periods: tuple[int, ...]
    period_id: int | None = None
    quarter: int | None = None
    status: str | None = None
    preliminary: bool = False
    has_fact: bool = False


@dataclass(frozen=True, slots=True)
class ComparisonMetric:
    """Показатель в сравнении двух периодов: только факт, план сюда не входит.

    Процент изменения считается к базе B по тем же правилам, что план-факт (D59):
    `delta_pct_reason` объясняет, почему его нет при известных значениях обоих периодов.
    """

    key: str
    name: str
    kind: str | None
    current: Decimal | None
    previous: Decimal | None
    delta: Decimal | None
    delta_pct: Decimal | None
    direction: str | None
    delta_pct_reason: str | None = None

    @classmethod
    def of(
        cls,
        *,
        key: str,
        name: str,
        kind: str | None,
        current: Decimal | None,
        previous: Decimal | None,
    ) -> "ComparisonMetric":
        delta = None if current is None or previous is None else current - previous
        percents = base_percents(current, previous)
        return cls(
            key=key,
            name=name,
            kind=kind,
            current=current,
            previous=previous,
            delta=delta,
            delta_pct=percents.change_pct,
            direction=direction(delta),
            delta_pct_reason=percents.reason,
        )


@dataclass(frozen=True, slots=True)
class YtdSummary:
    """Накопленный итог года для выбранного периода: только закрытые месяцы (D46).

    Существует рядом с показателями выбранного периода и не подменяет их: у открытого
    сентября факт выбранного периода предварительный, а итог года заканчивается августом.
    Пустая цепочка — `NULL`, а не ноль.
    """

    periods: tuple[int, ...]
    total_income: Metrics
    total_expenses: Metrics
    net_cashflow: Metrics
    groups: tuple[GroupMetrics, ...] = ()


@dataclass(frozen=True, slots=True)
class PeriodComparison:
    """Сравнение периода A с базой B: предыдущим сопоставимым или выбранным пользователем.

    Недоступность — нормальное состояние: у января нет предыдущего месяца в году,
    у режима «весь год» сопоставимого периода нет вовсе. Поле `previous` — это база
    сравнения B в обоих случаях (имя сохранено ради обратной совместимости контракта).
    """

    available: bool
    reason: str | None
    current: PeriodRef
    previous: PeriodRef | None = None
    totals: tuple[ComparisonMetric, ...] = ()
    groups: tuple[ComparisonMetric, ...] = ()
    # `PREVIOUS` — предыдущий период по умолчанию, `SELECTED` — выбран пользователем.
    basis: str = "PREVIOUS"
    # B — непосредственно предыдущий период A: только тогда уместны термины MoM/QoQ.
    adjacent: bool = False


@dataclass(frozen=True, slots=True)
class DriverItem:
    """Вклад строки справочника в отклонение. Это арифметика, а не причина."""

    group_code: str
    group_name: str
    kind: str
    level: str
    contribution: Decimal
    share_pct: Decimal | None
    base: Decimal | None
    current: Decimal | None
    category_code: str | None = None
    category_name: str | None = None


@dataclass(frozen=True, slots=True)
class DriverSet:
    """Разложение одного отклонения по строкам справочника."""

    kind: str
    available: bool
    reason: str | None = None
    total: Decimal | None = None
    attributed: Decimal | None = None
    unattributed: Decimal | None = None
    items: tuple[DriverItem, ...] = ()


@dataclass(frozen=True, slots=True)
class Drivers:
    """Драйверы отклонения от плана и изменения к предыдущему периоду."""

    variance: DriverSet
    comparison: DriverSet


@dataclass(frozen=True, slots=True)
class Rankings:
    """Сортировки поверх уже посчитанных вкладов, без новых правил."""

    limit: int
    variance: tuple[DriverItem, ...] = ()
    growth: tuple[DriverItem, ...] = ()
    decline: tuple[DriverItem, ...] = ()


@dataclass(frozen=True, slots=True)
class DatasetState:
    """Состояние набора данных в снимке расчёта."""

    dataset_type: str
    active_periods: int
    first_period: int | None
    last_period: int | None
    last_applied_at: str | None


@dataclass(frozen=True, slots=True)
class DataQuality:
    """Происхождение и актуальность показанных данных."""

    plan_version_code: str | None
    opening_balance_confirmed: bool | None
    last_applied_at: str | None
    last_applied_dataset: str | None
    datasets: tuple[DatasetState, ...] = ()
    period_statuses: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Statement:
    """Детерминированное утверждение: код, уровень и машинные значения.

    Текст собирает клиент по коду: форматирование денег и процентов живёт на фронтенде
    (точная арифметика строк), а backend отвечает за сами числа и за то, что утверждение
    вообще применимо. Никаких причин и предположений — только то, что подтверждено цифрами.
    """

    code: str
    severity: str
    values: Mapping[str, str | int | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FactDetailRow:
    """Строка детализации факта: только поля, которые действительно есть в источнике."""

    period_id: int
    operation_date: date
    group_code: str
    group_name: str
    category_code: str
    category_name: str
    site_code: str | None
    site_name: str | None
    amount: Decimal
    source_ref: str | None
    description: str | None


@dataclass(frozen=True, slots=True)
class FactDetails:
    """Страница детализации факта за выбранный период.

    Суточной аналитики здесь нет и быть не может: в источнике `operation_date` фактически
    месячная, поэтому детализация останавливается на строке факта.
    """

    metadata: CalculationMetadata
    period: PeriodRef
    total_rows: int
    limit: int
    offset: int
    rows: tuple[FactDetailRow, ...] = ()
    filters: Mapping[str, str | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DashboardCalculations:
    """Согласованный набор расчётов одного запроса: все построены из одного контекста."""

    year: int
    month: int | None
    finance: FinanceSummary
    plan_fact: PlanFactBreakdown
    cashflow: Cashflow
    structures: Mapping[str, Structure]
    top_expenses: TopExpenses
    dynamics: Dynamics
    headcount: Headcount
    limits: LimitsAvailability
    quarter: int | None = None
    #: Границы выбранного диапазона месяцев `(первый, последний)` — режим `RANGE` (D140).
    period_range: tuple[int, int] | None = None
    period: PeriodRef | None = None
    ytd: YtdSummary | None = None
    comparison: PeriodComparison | None = None
    drivers: Drivers | None = None
    rankings: Rankings | None = None
    data_quality: DataQuality | None = None
    insights: tuple[Statement, ...] = ()
    alerts: tuple[Statement, ...] = ()
    filters: Mapping[str, str | None] = field(default_factory=dict)
