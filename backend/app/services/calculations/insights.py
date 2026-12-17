"""Детерминированные утверждения и уведомления по уже посчитанным числам.

Здесь нет ни модели, ни эвристик, ни объяснения причин: каждое утверждение — это факт
арифметики, который либо подтверждается числами, либо не выводится вовсе. Никакой LLM.

Backend отдаёт код утверждения и машинные значения, а не готовую фразу. Текст собирает
клиент: форматирование денег и процентов живёт на фронтенде (точная строковая арифметика),
и дублировать его в двух местах нельзя — иначе одна и та же сумма будет выглядеть по-разному.

Пороги уведомлений — **технические**, а не бизнес-правила: бизнес-порогов отклонения в
системе нет (D59 и пороги отклонений остаются PENDING BUSINESS). Поэтому уровни нейтральны:
`INFO` — просто состояние, `ATTENTION` — «посмотрите на это число», и ни одно из них не
означает «хорошо» или «плохо».
"""

from decimal import Decimal
from typing import Final

from app.services.calculations.dto import (
    SEVERITY_ATTENTION,
    SEVERITY_INFO,
    DataQuality,
    Drivers,
    FinanceSummary,
    Metrics,
    PeriodComparison,
    PeriodRef,
    Statement,
    direction,
)
from app.services.calculations.serialization import money, percentage
from app.services.calculations.serialization import period as period_label

# `period_id` — год × 100 + месяц (`period_context.period_id`).
PERIOD_YEAR_FACTOR: Final = 100

# Технические пороги внимания: не бизнес-правила и не оценка «хорошо/плохо».
ATTENTION_VARIANCE_PCT: Final = Decimal("10")
ATTENTION_COMPARISON_PCT: Final = Decimal("20")
MAX_INSIGHTS: Final = 5

CODE_NO_FACT: Final = "PERIOD_NO_FACT"
CODE_PRELIMINARY: Final = "PERIOD_PRELIMINARY"
CODE_PLAN_VARIANCE: Final = "PLAN_VARIANCE"
CODE_PLAN_MISSING: Final = "PLAN_MISSING"
CODE_COMPARISON_CHANGE: Final = "COMPARISON_CHANGE"
CODE_COMPARISON_UNAVAILABLE: Final = "COMPARISON_UNAVAILABLE"
CODE_TOP_VARIANCE_DRIVER: Final = "TOP_VARIANCE_DRIVER"
CODE_TOP_GROWTH_DRIVER: Final = "TOP_GROWTH_DRIVER"
CODE_TOP_DECLINE_DRIVER: Final = "TOP_DECLINE_DRIVER"
CODE_VARIANCE_UNATTRIBUTED: Final = "VARIANCE_UNATTRIBUTED"
CODE_OPENING_BALANCE_UNCONFIRMED: Final = "OPENING_BALANCE_UNCONFIRMED"
CODE_LARGE_PLAN_VARIANCE: Final = "LARGE_PLAN_VARIANCE"
CODE_LARGE_COMPARISON_CHANGE: Final = "LARGE_COMPARISON_CHANGE"

METRIC_INCOME: Final = "income"
METRIC_EXPENSES: Final = "expenses"


def _variance_statement(metric: str, values: Metrics) -> Statement | None:
    if values.variance_amount is None:
        return None
    return Statement(
        code=CODE_PLAN_VARIANCE,
        severity=SEVERITY_INFO,
        values={
            "metric": metric,
            "amount": money(values.variance_amount),
            "pct": percentage(values.variance_pct),
            "fact": money(values.fact),
            "plan": money(values.plan),
            "direction": direction(values.variance_amount),
        },
    )


def _year_of(ref: PeriodRef | None) -> int | None:
    """Год периода: у квартала нет `period_id`, но есть его месяцы."""
    if ref is None or not ref.periods:
        return None
    return ref.periods[0] // PERIOD_YEAR_FACTOR


def comparison_periods(comparison: PeriodComparison) -> dict[str, str | int | None]:
    """Какие периоды сравниваются: A, B, их годы и основание выбора B.

    Нужны клиенту, чтобы сказать «чем в марте 2026», а не «чем в предыдущем периоде»,
    когда пользователь сам выбрал несоседний период, в том числе другого года.
    """
    previous = comparison.previous
    return {
        "basis": comparison.basis,
        "current_period": period_label(comparison.current.period_id),
        "previous_period": None if previous is None else period_label(previous.period_id),
        "current_quarter": comparison.current.quarter,
        "previous_quarter": None if previous is None else previous.quarter,
        "current_year": _year_of(comparison.current),
        "previous_year": _year_of(previous),
    }


def _comparison_statement(comparison: PeriodComparison, metric_key: str) -> Statement | None:
    if not comparison.available or comparison.previous is None:
        return None
    metric = next((item for item in comparison.totals if item.key == metric_key), None)
    if metric is None or metric.delta is None:
        return None
    return Statement(
        code=CODE_COMPARISON_CHANGE,
        severity=SEVERITY_INFO,
        values={
            "metric": metric_key,
            "amount": money(metric.delta),
            "pct": percentage(metric.delta_pct),
            **comparison_periods(comparison),
            "direction": metric.direction,
        },
    )


def _driver_statement(
    code: str,
    drivers: Drivers,
    *,
    growth: bool | None = None,
    comparison: PeriodComparison | None = None,
) -> Statement | None:
    source = drivers.variance if growth is None else drivers.comparison
    if not source.available or not source.items:
        return None
    if growth is None:
        item = source.items[0]
    else:
        if growth:
            candidates = [entry for entry in source.items if entry.contribution > 0]
        else:
            candidates = [entry for entry in source.items if entry.contribution < 0]
        if not candidates:
            return None
        item = max(candidates, key=lambda entry: abs(entry.contribution))
    return Statement(
        code=code,
        severity=SEVERITY_INFO,
        values={
            "group_code": item.group_code,
            "group_name": item.group_name,
            "category_code": item.category_code,
            "category_name": item.category_name,
            "level": item.level,
            "amount": money(item.contribution),
            "share_pct": percentage(item.share_pct),
            "direction": direction(item.contribution),
            # Рост и снижение считаются к базе сравнения: клиент называет её период.
            **({} if comparison is None else comparison_periods(comparison)),
        },
    )


def insights_of(
    *,
    finance: FinanceSummary,
    comparison: PeriodComparison,
    drivers: Drivers,
    has_fact: bool,
    preliminary: bool,
) -> tuple[Statement, ...]:
    """До пяти утверждений о выбранном периоде в порядке убывания важности."""
    statements: list[Statement] = []
    metadata = finance.metadata

    if not has_fact:
        statements.append(
            Statement(
                code=CODE_NO_FACT,
                severity=SEVERITY_INFO,
                values={
                    "period": period_label(metadata.period_id),
                    "status": metadata.period_status,
                    "quarter": metadata.quarter,
                },
            )
        )
    if preliminary:
        statements.append(
            Statement(
                code=CODE_PRELIMINARY,
                severity=SEVERITY_INFO,
                values={
                    "period": period_label(metadata.period_id),
                    "quarter": metadata.quarter,
                },
            )
        )

    for metric_key, values in (
        (METRIC_EXPENSES, finance.total_expenses),
        (METRIC_INCOME, finance.total_income),
    ):
        statement = _variance_statement(metric_key, values)
        if statement is not None:
            statements.append(statement)
        elif values.plan is None and values.fact is not None:
            statements.append(
                Statement(
                    code=CODE_PLAN_MISSING,
                    severity=SEVERITY_INFO,
                    values={"metric": metric_key, "period": period_label(metadata.period_id)},
                )
            )

    change = _comparison_statement(comparison, METRIC_EXPENSES)
    if change is not None:
        statements.append(change)

    top_variance = _driver_statement(CODE_TOP_VARIANCE_DRIVER, drivers)
    if top_variance is not None:
        statements.append(top_variance)

    top_growth = _driver_statement(
        CODE_TOP_GROWTH_DRIVER, drivers, growth=True, comparison=comparison
    )
    if top_growth is not None:
        statements.append(top_growth)

    if drivers.variance.available and drivers.variance.unattributed not in (None, Decimal(0)):
        statements.append(
            Statement(
                code=CODE_VARIANCE_UNATTRIBUTED,
                severity=SEVERITY_INFO,
                values={
                    "amount": money(drivers.variance.unattributed),
                    "total": money(drivers.variance.total),
                },
            )
        )

    return tuple(statements[:MAX_INSIGHTS])


def alerts_of(
    *,
    finance: FinanceSummary,
    comparison: PeriodComparison,
    quality: DataQuality,
    has_fact: bool,
    preliminary: bool,
) -> tuple[Statement, ...]:
    """Уведомления по объяснимым правилам с нейтральным уровнем важности."""
    alerts: list[Statement] = []
    metadata = finance.metadata

    if not has_fact:
        alerts.append(
            Statement(
                code=CODE_NO_FACT,
                severity=SEVERITY_INFO,
                values={
                    "period": period_label(metadata.period_id),
                    "status": metadata.period_status,
                    "quarter": metadata.quarter,
                },
            )
        )
    if preliminary:
        alerts.append(
            Statement(
                code=CODE_PRELIMINARY,
                severity=SEVERITY_INFO,
                values={
                    "period": period_label(metadata.period_id),
                    "quarter": metadata.quarter,
                },
            )
        )

    for metric_key, values in (
        (METRIC_EXPENSES, finance.total_expenses),
        (METRIC_INCOME, finance.total_income),
    ):
        if values.variance_pct is None:
            continue
        if abs(values.variance_pct) >= ATTENTION_VARIANCE_PCT:
            alerts.append(
                Statement(
                    code=CODE_LARGE_PLAN_VARIANCE,
                    severity=SEVERITY_ATTENTION,
                    values={
                        "metric": metric_key,
                        "amount": money(values.variance_amount),
                        "pct": percentage(values.variance_pct),
                        "threshold_pct": percentage(ATTENTION_VARIANCE_PCT),
                        "direction": direction(values.variance_amount),
                    },
                )
            )

    if comparison.available:
        for metric in comparison.totals:
            if metric.delta_pct is None or metric.key == "net_cashflow":
                continue
            if abs(metric.delta_pct) >= ATTENTION_COMPARISON_PCT:
                alerts.append(
                    Statement(
                        code=CODE_LARGE_COMPARISON_CHANGE,
                        severity=SEVERITY_ATTENTION,
                        values={
                            "metric": metric.key,
                            "amount": money(metric.delta),
                            "pct": percentage(metric.delta_pct),
                            "threshold_pct": percentage(ATTENTION_COMPARISON_PCT),
                            "direction": metric.direction,
                            **comparison_periods(comparison),
                        },
                    )
                )
    elif comparison.reason is not None:
        alerts.append(
            Statement(
                code=CODE_COMPARISON_UNAVAILABLE,
                severity=SEVERITY_INFO,
                values={"reason": comparison.reason},
            )
        )

    if quality.opening_balance_confirmed is False:
        alerts.append(
            Statement(
                code=CODE_OPENING_BALANCE_UNCONFIRMED,
                severity=SEVERITY_INFO,
                values={"year": metadata.year},
            )
        )

    return tuple(alerts)
