# Modified for the Nova BI demo edition. See NOTICE.
"""Контракт сериализации результатов расчётов для Dashboard API v1 (D48, D51).

Бизнес-DTO из `dto.py` остаются внутренними; этот модуль — единственное место, где они
превращаются в стабильное JSON-представление. Endpoints не собирают словари вручную, а
вызывают функции отсюда; Pydantic-модели API (`app/api/v1/schemas`) лишь проверяют и
документируют результат.

Форма ответа: один канонический блок `meta` и блоки данных без повторяющихся метаданных.

Правила контракта версии 1:

| Значение | JSON |
|---|---|
| деньги (`Decimal`, рубли) | строка с 2 знаками после точки: `"5615321000.00"` |
| проценты | строка с 2 знаками: `"44.03"` |
| средняя численность (`average_closed_actual`) | строка с 2 знаками: `"1875.50"` |
| численность людей | целое число |
| год, месяц, ранг, счётчики | целое число |
| период | `"YYYY-MM"` |
| статус периода | `"CLOSED"` / `"OPEN"` / `"NO_DATA"` |
| режим | `"YTD"` / `"MONTH"` |
| коды | стабильные технические строки справочника |
| отсутствие значения, деление на ноль | `null` |

Округление централизовано: `Decimal.quantize` с `ROUND_HALF_UP` — тем же режимом, что и
перевод млн ₽ в рубли при импорте (D4.b). Экспоненциальная запись не допускается, «-0.00»
нормализуется в «0.00». `float` в контракте запрещён: `to_json` проверяет это явно.
"""

import json
from collections.abc import Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from app.services.calculations.catalog import PeriodCatalog
from app.services.calculations.dto import (
    ActualizationState,
    CalculationMetadata,
    Cashflow,
    ComparisonMetric,
    DashboardCalculations,
    DataQuality,
    Drivers,
    DriverSet,
    Dynamics,
    FactDetails,
    FinanceSummary,
    GgeGroupDetail,
    GgeGroupResult,
    GgeMeasures,
    GroupMetrics,
    Headcount,
    LimitArticleDetail,
    LimitArticleResult,
    LimitMeasures,
    LimitsAvailability,
    LimitsMetadata,
    LimitsReport,
    Metrics,
    PeriodComparison,
    PeriodRef,
    PlanFactBreakdown,
    Rankings,
    ReferenceCalculations,
    ReferenceSection,
    Statement,
    Structure,
    TopExpenses,
    YtdSummary,
)
from app.services.calculations.errors import DataStateInconsistentError
from app.services.calculations.structures import (
    STRUCTURE_EXPENSES,
    STRUCTURE_INCOME,
    STRUCTURE_PROJECT,
)

MONEY_EXPONENT: Final = Decimal("0.01")
PERCENT_EXPONENT: Final = Decimal("0.01")
AVERAGE_EXPONENT: Final = Decimal("0.01")
ROUNDING: Final = ROUND_HALF_UP

STRUCTURE_KEYS: Final = {
    STRUCTURE_EXPENSES: "expenses",
    STRUCTURE_INCOME: "income_categories",
    STRUCTURE_PROJECT: "project_categories",
}


class ContractError(ValueError):
    """Значение не может быть представлено в контракте без искажения."""


class DataContractError(ContractError, DataStateInconsistentError):
    """Нарушение контракта, вызванное данными в обход импорта (например, дробная численность)."""


# --- примитивы ------------------------------------------------------------------


def _decimal_string(value: Decimal | None, exponent: Decimal) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise TypeError(f"ожидается Decimal, получено {type(value).__name__}")
    quantized = value.quantize(exponent, rounding=ROUNDING)
    if quantized == 0:
        # «-0.00» — артефакт арифметики, а не отрицательное значение.
        quantized = abs(quantized)
    return format(quantized, "f")


def money(value: Decimal | None) -> str | None:
    """Деньги в рублях: строка с ровно двумя знаками после точки."""
    return _decimal_string(value, MONEY_EXPONENT)


def percentage(value: Decimal | None) -> str | None:
    """Процент: строка с двумя знаками; отсутствие или деление на ноль — `null`."""
    return _decimal_string(value, PERCENT_EXPONENT)


def average(value: Decimal | None) -> str | None:
    """Среднее значение (например, средняя численность): строка с двумя знаками."""
    return _decimal_string(value, AVERAGE_EXPONENT)


def people(value: Decimal | None) -> int | None:
    """Численность людей — целое число. Дробное значение молча не усекается."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise TypeError(f"ожидается Decimal, получено {type(value).__name__}")
    if value != value.to_integral_value():
        # Импорт пропускает только целые значения: дробь в БД — нарушенный инвариант данных.
        raise DataContractError(f"численность должна быть целой: {value}")
    return int(value)


def period(period_id: int | None) -> str | None:
    """Период `yyyymm` → `"YYYY-MM"`."""
    if period_id is None:
        return None
    year, month = divmod(period_id, 100)
    if not 1 <= month <= 12:
        raise ContractError(f"некорректный период: {period_id}")
    return f"{year:04d}-{month:02d}"


# --- составные части -------------------------------------------------------------


def _range_bound(year: int, period_range: tuple[int, int] | None, index: int) -> str | None:
    """Граница выбранного диапазона как `гггг-мм`; `None` — режим не `RANGE` (D140)."""
    if period_range is None:
        return None
    return period(year * 100 + period_range[index])


def period_meta(
    *,
    year: int,
    month: int | None,
    quarter: int | None,
    period_range: tuple[int, int] | None,
    finance_meta: CalculationMetadata,
) -> dict[str, Any]:
    """Канонические метаданные периода: общие для Dashboard и Справки.

    Период, статус и граница YTD — по `FIN_FACT`: это состояние финансовых блоков. Блок
    численности несёт собственное состояние по `HEADCOUNT_FACT` (`headcount()`).
    """
    # Режим называет сам контекст периода: месяц, квартал, диапазон (D140) или год.
    mode = finance_meta.mode
    return {
        "year": year,
        "month": month,
        "quarter": quarter,
        "period_from": _range_bound(year, period_range, 0),
        "period_to": _range_bound(year, period_range, 1),
        "mode": mode,
        "requested_period": period(finance_meta.period_id),
        "requested_periods": [period(item) for item in finance_meta.periods],
        "requested_period_statuses": [
            {"period": period(item), "status": status}
            for item, status in finance_meta.period_statuses
        ],
        "requested_period_status": finance_meta.period_status,
        "preliminary": finance_meta.preliminary,
        "last_closed_period": period(finance_meta.last_closed_period),
        "fact_through_period": period(finance_meta.fact_through_period),
        "plan_version_code": finance_meta.plan_version_code,
        "opening_balance_confirmed": finance_meta.opening_balance_confirmed,
        "limits_available": finance_meta.limits_available,
        "limits_reason": finance_meta.limits_reason,
        "actualization": actualization(finance_meta.actualization),
    }


def meta(result: DashboardCalculations) -> dict[str, Any]:
    """Метаданные ответа Dashboard."""
    return period_meta(
        year=result.year,
        month=result.month,
        quarter=result.quarter,
        period_range=result.period_range,
        finance_meta=result.finance.metadata,
    )


def metrics(values: Metrics) -> dict[str, str | None]:
    return {
        "fact": money(values.fact),
        "plan": money(values.plan),
        "variance_amount": money(values.variance_amount),
        "variance_pct": percentage(values.variance_pct),
        "progress_pct": percentage(values.progress_pct),
        "pct_reason": values.pct_reason,
    }


def _group(item: GroupMetrics) -> dict[str, Any]:
    return {
        "code": item.code,
        "name": item.name,
        "kind": item.kind,
        **metrics(item.metrics),
        # Доля группы в итоге расходов (D157); у доходной группы доли нет.
        "share_pct": percentage(item.share_pct),
    }


def finance_summary(result: FinanceSummary) -> dict[str, Any]:
    return {
        "groups": [_group(item) for item in result.groups],
        "totals": {
            "income": metrics(result.total_income),
            "expenses": metrics(result.total_expenses),
            "net_cashflow": metrics(result.net_cashflow),
        },
        "full_year_plan": [
            {
                "code": item.code,
                "name": item.name,
                "kind": item.kind,
                "plan": money(item.metrics.plan),
            }
            for item in result.full_year_plan
        ],
    }


def plan_fact(result: PlanFactBreakdown) -> dict[str, Any]:
    return {
        "groups": [
            {
                "code": group.code,
                "name": group.name,
                "kind": group.kind,
                "plan_level": group.plan_level,
                **metrics(group.metrics),
                "categories": [
                    {
                        "code": category.code,
                        "name": category.name,
                        "sort_order": category.sort_order,
                        **metrics(category.metrics),
                    }
                    for category in group.categories
                ],
            }
            for group in result.groups
        ],
    }


def cashflow(result: Cashflow) -> dict[str, Any]:
    return {
        "opening_balance": money(result.opening_balance),
        "opening_balance_confirmed": result.opening_balance_confirmed,
        "closing_balance": money(result.closing_balance),
        "periods": [
            {
                "period": period(item.period_id),
                "status": item.status,
                "preliminary": item.preliminary,
                "opening_balance": money(item.opening_balance),
                "income": money(item.income),
                "expenses": money(item.expenses),
                "net_cashflow": money(item.net_cashflow),
                "closing_balance": money(item.closing_balance),
            }
            for item in result.periods
        ],
    }


def structure(result: Structure) -> dict[str, Any]:
    return {
        "total": money(result.total),
        "items": [
            {
                "code": item.code,
                "name": item.name,
                "amount": money(item.amount),
                "share_pct": percentage(item.share_pct),
            }
            for item in result.items
        ],
    }


def structures(result: Mapping[str, Structure]) -> dict[str, Any]:
    return {STRUCTURE_KEYS[kind]: structure(value) for kind, value in result.items()}


def top_expenses(result: TopExpenses) -> dict[str, Any]:
    return {
        "limit": result.limit,
        "total_expenses": money(result.total_expenses),
        "excluded_zero": result.excluded_zero,
        "negative_included": result.negative_included,
        "items": [
            {
                "rank": item.rank,
                "group_code": item.group_code,
                "group_name": item.group_name,
                "category_code": item.category_code,
                "category_name": item.category_name,
                "amount": money(item.amount),
                "share_pct": percentage(item.share_pct),
            }
            for item in result.items
        ],
    }


def dynamics(result: Dynamics) -> dict[str, Any]:
    return {
        "periods": [
            {
                "period": period(item.period_id),
                "status": item.status,
                "preliminary": item.preliminary,
                "income_fact": money(item.income_fact),
                "expenses_fact": money(item.expenses_fact),
                "net_cashflow_fact": money(item.net_cashflow_fact),
                "income_plan": money(item.income_plan),
                "expenses_plan": money(item.expenses_plan),
                "net_cashflow_plan": money(item.net_cashflow_plan),
                "closing_balance_fact": money(item.closing_balance_fact),
                "income_fact_cumulative": money(item.income_fact_cumulative),
                "expenses_fact_cumulative": money(item.expenses_fact_cumulative),
                "net_cashflow_fact_cumulative": money(item.net_cashflow_fact_cumulative),
                "income_plan_cumulative": money(item.income_plan_cumulative),
                "expenses_plan_cumulative": money(item.expenses_plan_cumulative),
                "net_cashflow_plan_cumulative": money(item.net_cashflow_plan_cumulative),
            }
            for item in result.periods
        ],
    }


def headcount(result: Headcount) -> dict[str, Any]:
    # Состояние периода блока — по статусам `HEADCOUNT_FACT`, а не `FIN_FACT` из `meta`:
    # закрытие численности и финансов независимо, поэтому поля названы так же, но относятся
    # только к численности.
    # Внутреннее `average_actual` публикуется как `average_closed_actual`: это среднее факта
    # только по CLOSED-периодам с существующим фактом (D49), а не среднее выбранного месяца —
    # в режиме месяца значение то же, что и в режиме года. Месяцы среднего — `average_periods`.
    # В режиме RANGE (D140) усредняются выбранные месяцы с существующим фактом, а не цепочка
    # закрытых: срез выбрал пользователь. Какие именно месяцы вошли, по-прежнему говорит
    # `average_periods` — читать среднее без него нельзя.
    state = result.metadata
    return {
        "requested_period_status": state.period_status,
        "preliminary": state.preliminary,
        "last_closed_period": period(state.last_closed_period),
        "average_closed_actual": [
            {"code": code, "average": average(value)}
            for code, value in result.average_actual.items()
        ],
        "average_periods": [period(item) for item in result.average_periods],
        "periods": [
            {
                "period": period(item.period_id),
                "status": item.status,
                "preliminary": item.preliminary,
                "groups": [
                    {
                        "code": group.code,
                        "name": group.name,
                        "parent_code": group.parent_code,
                        "plan": people(group.plan),
                        "fact": people(group.fact),
                        "variance_count": people(group.variance_count),
                        "variance_pct": percentage(group.variance_pct),
                    }
                    for group in item.groups
                ],
            }
            for item in result.periods
        ],
    }


def period_ref(value: PeriodRef | None) -> dict[str, Any] | None:
    """Период расчёта: месяц, квартал или YTD вместе с состоянием."""
    if value is None:
        return None
    return {
        "mode": value.mode,
        "period": period(value.period_id),
        "quarter": value.quarter,
        "periods": [period(item) for item in value.periods],
        "status": value.status,
        "preliminary": value.preliminary,
        "has_fact": value.has_fact,
    }


def ytd(result: YtdSummary | None) -> dict[str, Any] | None:
    """Накопленный итог года для выбранного периода: только закрытые месяцы (D46)."""
    if result is None:
        return None
    return {
        "periods": [period(item) for item in result.periods],
        "period_from": period(result.periods[0]) if result.periods else None,
        "period_to": period(result.periods[-1]) if result.periods else None,
        "totals": {
            "income": metrics(result.total_income),
            "expenses": metrics(result.total_expenses),
            "net_cashflow": metrics(result.net_cashflow),
        },
        "groups": [_group(item) for item in result.groups],
    }


def _comparison_metric(item: ComparisonMetric) -> dict[str, Any]:
    return {
        "key": item.key,
        "name": item.name,
        "kind": item.kind,
        "current": money(item.current),
        "previous": money(item.previous),
        "delta": money(item.delta),
        "delta_pct": percentage(item.delta_pct),
        "direction": item.direction,
        "delta_pct_reason": item.delta_pct_reason,
    }


def comparison(result: PeriodComparison | None) -> dict[str, Any] | None:
    """Сравнение периодов. Недоступность — состояние с причиной, а не ошибка."""
    if result is None:
        return None
    return {
        "available": result.available,
        "reason": result.reason,
        "basis": result.basis,
        "adjacent": result.adjacent,
        "current": period_ref(result.current),
        "previous": period_ref(result.previous),
        "totals": [_comparison_metric(item) for item in result.totals],
        "groups": [_comparison_metric(item) for item in result.groups],
    }


def _driver_set(value: DriverSet) -> dict[str, Any]:
    return {
        "kind": value.kind,
        "available": value.available,
        "reason": value.reason,
        "total": money(value.total),
        "attributed": money(value.attributed),
        "unattributed": money(value.unattributed),
        "items": [
            {
                "group_code": item.group_code,
                "group_name": item.group_name,
                "kind": item.kind,
                "category_code": item.category_code,
                "category_name": item.category_name,
                "level": item.level,
                "base": money(item.base),
                "current": money(item.current),
                "contribution": money(item.contribution),
                "share_pct": percentage(item.share_pct),
            }
            for item in value.items
        ],
    }


def drivers(result: Drivers | None) -> dict[str, Any] | None:
    """Разложение отклонения от плана и изменения к предыдущему периоду."""
    if result is None:
        return None
    return {"variance": _driver_set(result.variance), "comparison": _driver_set(result.comparison)}


def rankings(result: Rankings | None) -> dict[str, Any] | None:
    """Сортировки поверх вкладов: отклонение, рост и снижение."""
    if result is None:
        return None

    def items(rows: Any) -> list[dict[str, Any]]:
        return [
            {
                "group_code": item.group_code,
                "group_name": item.group_name,
                "kind": item.kind,
                "category_code": item.category_code,
                "category_name": item.category_name,
                "level": item.level,
                "base": money(item.base),
                "current": money(item.current),
                "contribution": money(item.contribution),
                "share_pct": percentage(item.share_pct),
            }
            for item in rows
        ]

    return {
        "limit": result.limit,
        "variance": items(result.variance),
        "growth": items(result.growth),
        "decline": items(result.decline),
    }


def data_quality(result: DataQuality | None) -> dict[str, Any] | None:
    """Происхождение и актуальность данных снимка."""
    if result is None:
        return None
    return {
        "plan_version_code": result.plan_version_code,
        "opening_balance_confirmed": result.opening_balance_confirmed,
        "last_applied_at": result.last_applied_at,
        "last_applied_dataset": result.last_applied_dataset,
        "datasets": [
            {
                "dataset_type": item.dataset_type,
                "active_periods": item.active_periods,
                "first_period": period(item.first_period),
                "last_period": period(item.last_period),
                "last_applied_at": item.last_applied_at,
            }
            for item in result.datasets
        ],
        "period_statuses": [
            {"period": period(item), "status": status} for item, status in result.period_statuses
        ],
    }


def statements(result: tuple[Statement, ...]) -> list[dict[str, Any]]:
    """Детерминированные утверждения: код, важность и машинные значения."""
    return [
        {"code": item.code, "severity": item.severity, "values": dict(item.values)}
        for item in result
    ]


def fact_details(result: FactDetails) -> dict[str, Any]:
    """Детализация факта: даты — ISO, суммы — строки контракта."""
    return {
        "selected_period": period_ref(result.period),
        "total_rows": result.total_rows,
        "limit": result.limit,
        "offset": result.offset,
        "filters": dict(result.filters),
        "rows": [
            {
                "period": period(row.period_id),
                "operation_date": row.operation_date.isoformat(),
                "group_code": row.group_code,
                "group_name": row.group_name,
                "category_code": row.category_code,
                "category_name": row.category_name,
                "site_code": row.site_code,
                "site_name": row.site_name,
                "amount": money(row.amount),
                "source_ref": row.source_ref,
                "description": row.description,
            }
            for row in result.rows
        ],
    }


def limits(result: LimitsAvailability) -> dict[str, Any]:
    return {"available": result.available, "reason": result.reason, "details": result.details}


def _reference_section(section: ReferenceSection) -> dict[str, Any]:
    return {
        "kind": section.kind,
        "total": money(section.total),
        "groups": [
            {
                "code": group.code,
                "name": group.name,
                "amount": money(group.amount),
                "share_pct": percentage(group.share_pct),
                "items": [
                    {
                        "code": item.code,
                        "name": item.name,
                        "amount": money(item.amount),
                        "share_pct": percentage(item.share_pct),
                    }
                    for item in group.items
                ],
            }
            for group in section.groups
        ],
    }


def reference(result: ReferenceCalculations) -> dict[str, Any]:
    """Полный ответ «Справки» (2.5E)."""
    return {
        "meta": period_meta(
            year=result.year,
            month=result.month,
            quarter=result.quarter,
            period_range=result.period_range,
            finance_meta=result.finance.metadata,
        ),
        "income": _reference_section(result.income),
        "expenses": _reference_section(result.expenses),
    }


def dashboard(result: DashboardCalculations) -> dict[str, Any]:
    """Полный ответ Dashboard API v1."""
    return {
        "meta": meta(result),
        "finance_summary": finance_summary(result.finance),
        "plan_fact": plan_fact(result.plan_fact),
        "cashflow": cashflow(result.cashflow),
        "structures": structures(result.structures),
        "top_expenses": top_expenses(result.top_expenses),
        "dynamics": dynamics(result.dynamics),
        "headcount": headcount(result.headcount),
        "limits": limits(result.limits),
        "selected_period": period_ref(result.period),
        "ytd": ytd(result.ytd),
        "comparison": comparison(result.comparison),
        "drivers": drivers(result.drivers),
        "rankings": rankings(result.rankings),
        "data_quality": data_quality(result.data_quality),
        "insights": statements(result.insights),
        "alerts": statements(result.alerts),
        "filters": dict(result.filters),
    }


# --- JSON ------------------------------------------------------------------------


def _reject_floats(value: Any, path: str = "$") -> None:
    if isinstance(value, float):
        raise ContractError(f"float недопустим в контракте: {path}")
    if isinstance(value, Decimal):
        raise ContractError(f"Decimal должен быть сериализован строкой: {path}")
    if isinstance(value, Mapping):
        for key, item in value.items():
            _reject_floats(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            _reject_floats(item, f"{path}[{index}]")


def to_json(payload: Mapping[str, Any]) -> str:
    """JSON-строка контракта. Числа с плавающей точкой и сырые Decimal отклоняются."""
    _reject_floats(payload)
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)


def period_catalog(result: PeriodCatalog) -> dict[str, Any]:
    """Каталог периодов по годам: месяцы по порядку, у каждого — статус и наличие факта."""
    years = []
    for year in result.years:
        months = [item for item in result.periods if item.year == year]
        years.append(
            {
                "year": year,
                "has_fact": any(item.has_fact for item in months),
                "months": [
                    {
                        "period": period(item.period_id),
                        "month": item.month,
                        "quarter": item.quarter,
                        "status": item.status,
                        "has_fact": item.has_fact,
                    }
                    for item in months
                ],
            }
        )
    return {"dataset_type": result.dataset_type, "years": years}


# --- лимиты и ГГЭ (фаза 2.3C) ------------------------------------------------------------


def iso_date(value: date | None) -> str | None:
    """Дата `YYYY-MM-DD` или `null`."""
    return None if value is None else value.isoformat()


def actualization(state: ActualizationState) -> dict[str, Any]:
    """Состояние актуализации периода (D155) — одинаковое на всех экранах."""
    return {
        "status": state.status,
        "effective_date": state.effective_date,
        "missing_periods": [period(item) for item in state.missing_periods],
    }


def limits_meta(result: LimitsMetadata) -> dict[str, Any]:
    """Метаданные лимитов: дата актуальности, дата исторического факта и границы факта.

    Время загрузки не отдаётся: бизнес-датой оно не является.
    """
    return {
        "year": result.year,
        "as_of_period": period(result.as_of_period),
        "available": result.available,
        "reason": result.reason,
        "limits_input_batch_id": result.limits_input_batch_id,
        "limits_input_version_no": result.limits_input_version_no,
        "limits_as_of_date": iso_date(result.limits_as_of_date),
        "historical_actual_date": iso_date(result.historical_actual_date),
        "official_actual_through": period(result.official_actual_through),
        "preliminary_actual_through": period(result.preliminary_actual_through),
        "official_periods": [period(item) for item in result.official_periods],
        "preliminary_periods": [period(item) for item in result.preliminary_periods],
        "actualization": actualization(result.actualization),
    }


def _article_measures(prefix: str, result: LimitMeasures) -> dict[str, Any]:
    return {
        f"{prefix}_current_actual_rub": money(result.current_actual),
        f"{prefix}_accumulated_rub": money(result.accumulated),
        f"{prefix}_remaining_rub": money(result.remaining),
        f"{prefix}_remaining_pct": percentage(result.remaining_pct),
        f"{prefix}_utilization_pct": percentage(result.utilization_pct),
        f"{prefix}_exceedance_pct": percentage(result.exceedance_pct),
        f"{prefix}_status": result.status,
        f"{prefix}_status_reason": result.status_reason,
        f"{prefix}_warning": result.warning,
        f"{prefix}_through_period": period(result.through_period),
    }


def limit_article(result: LimitArticleResult) -> dict[str, Any]:
    """Строка статьи лимита: входные значения и показатели официального и предварительного факта."""
    return {
        "code": result.code,
        "name": result.name,
        "section": result.section,
        "sort_order": result.sort_order,
        "gge_group_code": result.gge_group_code,
        "in_limits_input": result.in_limits_input,
        "budget_rub": money(result.budget),
        "historical_actual_rub": money(result.historical_actual),
        "historical_actual_date": iso_date(result.historical_actual_date),
        "note": result.note,
        "flags": list(result.flags),
        **_article_measures("official", result.official),
        **_article_measures("preliminary", result.preliminary),
    }


def _gge_measures(prefix: str, result: GgeMeasures) -> dict[str, Any]:
    return {
        f"{prefix}_current_actual_rub": money(result.current_actual),
        f"{prefix}_accumulated_rub": money(result.accumulated),
        f"{prefix}_remaining_rub": money(result.remaining),
        f"{prefix}_utilization_pct": percentage(result.utilization_pct),
        f"{prefix}_exceedance_pct": percentage(result.exceedance_pct),
        f"{prefix}_status": result.status,
        f"{prefix}_status_reason": result.status_reason,
        f"{prefix}_missing_members": list(result.missing_members),
    }


def gge_group(result: GgeGroupResult) -> dict[str, Any]:
    """Строка группы ГГЭ: итоговый лимит, корректировка источника (только показ) и показатели."""
    return {
        "code": result.code,
        "name": result.name,
        "sort_order": result.sort_order,
        "members": list(result.members),
        "limit_rub": money(result.limit),
        "adjustment_rub": money(result.adjustment),
        "adjustment_note": result.adjustment_note,
        **_gge_measures("official", result.official),
        **_gge_measures("preliminary", result.preliminary),
    }


def limits_report(result: LimitsReport) -> dict[str, Any]:
    """Ответ `GET /api/v1/limits`: итога по всем статьям нет — сумма статей не бюджет проекта."""
    return {
        "meta": limits_meta(result.meta),
        "articles": [limit_article(item) for item in result.articles],
        "gge_groups": [gge_group(item) for item in result.gge_groups],
    }


def limit_article_detail(result: LimitArticleDetail) -> dict[str, Any]:
    """Ответ `GET /api/v1/limits/articles/{code}`: статья, маппинг и помесячная разбивка."""
    return {
        "meta": limits_meta(result.meta),
        "article": limit_article(result.article),
        "mapping": [
            {
                "category_code": rule.category_code,
                "category_name": rule.category_name,
                "share": format(rule.share, "f"),
                "site_code": rule.site_code,
                "valid_from": iso_date(rule.valid_from),
                "valid_to": iso_date(rule.valid_to),
            }
            for rule in result.article.mapping
        ],
        "months": [
            {
                "period": period(month.period_id),
                "status": month.status,
                "in_window": month.in_window,
                "in_official": month.in_official,
                "in_preliminary": month.in_preliminary,
                "current_actual_rub": money(month.current_actual),
                "categories": [
                    {
                        "category_code": item.category_code,
                        "category_name": item.category_name,
                        "amount_rub": money(item.amount),
                    }
                    for item in month.categories
                ],
            }
            for month in result.months
        ],
    }


def gge_group_detail(result: GgeGroupDetail) -> dict[str, Any]:
    """Ответ `GET /api/v1/limits/gge-groups/{code}`: группа и строки статей-членов."""
    return {
        "meta": limits_meta(result.meta),
        "group": gge_group(result.group),
        "members": [limit_article(item) for item in result.members],
    }
