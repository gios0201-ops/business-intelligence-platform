"""Численность персонала: план, факт, отклонения и средние.

Иерархия берётся из справочника (`parent_id`), а не задаётся в коде. Значение узла — его
собственная строка, если она есть; иначе сумма дочерних узлов. Поэтому «рабочие =
строители + водители» нигде не записано: план собирается из детей, а факт, загруженный
сразу по родителю, используется как есть.

Среднее считается только по закрытым месяцам, где факт действительно существует:
`OPEN`, `NO_DATA` и пустые значения в знаменатель не попадают.
"""

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import (
    Headcount,
    HeadcountGroupMetrics,
    HeadcountPeriod,
    percent,
)
from app.services.calculations.period_context import DATASET_HEADCOUNT_FACT

AVERAGE_EXPONENT = Decimal("0.01")


def resolve_value(
    groups: Sequence[queries.PersonnelGroupRef],
    values: Mapping[tuple[int, int], Decimal | None],
    *,
    period: int,
    group_id: int,
) -> Decimal | None:
    """Значение узла: собственное, иначе агрегат детей; иначе данных нет."""
    own = values.get((period, group_id))
    if own is not None:
        return own
    children = [group for group in groups if group.parent_id == group_id]
    if not children:
        return None
    collected = [
        resolve_value(groups, values, period=period, group_id=child.id) for child in children
    ]
    present = [value for value in collected if value is not None]
    return sum(present, Decimal(0)) if present else None


def headcount_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    period_range: tuple[int, int] | None = None,
) -> Headcount:
    """Численность помесячно и средние: по закрытым месяцам года или по выбранному диапазону."""
    period = context.period_context(
        month, period_range=period_range, dataset_type=DATASET_HEADCOUNT_FACT
    )
    groups = context.personnel_groups
    periods: tuple[int, ...]
    if period.is_range:
        periods = period.requested_periods
    elif period.is_ytd:
        periods = period.full_year_periods
    elif period.requested_period_id is not None:
        periods = (period.requested_period_id,)
    else:
        periods = ()

    plan_values = context.headcount_plan
    fact_values = context.headcount_fact
    by_id = {group.id: group for group in groups}

    rendered: list[HeadcountPeriod] = []
    for month_period in periods:
        metrics: list[HeadcountGroupMetrics] = []
        for group in groups:
            plan = resolve_value(groups, plan_values, period=month_period, group_id=group.id)
            fact = resolve_value(groups, fact_values, period=month_period, group_id=group.id)
            variance = None if plan is None or fact is None else fact - plan
            metrics.append(
                HeadcountGroupMetrics(
                    code=group.code,
                    name=group.name,
                    parent_code=None if group.parent_id is None else by_id[group.parent_id].code,
                    plan=plan,
                    fact=fact,
                    variance_count=variance,
                    variance_pct=percent(variance, plan),
                )
            )
        rendered.append(
            HeadcountPeriod(
                period_id=month_period,
                status=period.status_of(month_period),
                preliminary=period.is_preliminary_period(month_period),
                groups=tuple(metrics),
            )
        )

    # Среднее за год считается по закрытым месяцам (D46), за диапазон — по выбранным: это
    # явный пользовательский срез, а не накопленный итог. Месяцы без факта в знаменатель не
    # входят ни там, ни там.
    average_periods = period.requested_periods if period.is_range else period.closed_periods_ytd
    averages: dict[str, Decimal | None] = {}
    for group in groups:
        present = [
            value
            for value in (
                resolve_value(groups, fact_values, period=closed, group_id=group.id)
                for closed in average_periods
            )
            if value is not None
        ]
        averages[group.code] = (
            (sum(present, Decimal(0)) / len(present)).quantize(
                AVERAGE_EXPONENT, rounding=ROUND_HALF_UP
            )
            if present
            else None
        )

    return Headcount(
        metadata=context.metadata(period),
        periods=tuple(rendered),
        average_actual=averages,
        average_periods=average_periods,
    )


def calculate_headcount(
    connection: Connection,
    *,
    year: int,
    month: int | None = None,
    period_range: tuple[int, int] | None = None,
) -> Headcount:
    """Отдельный расчёт численности; для набора расчётов используйте общий контекст."""
    return headcount_from_context(
        build_calculation_context(connection, year=year), month=month, period_range=period_range
    )
