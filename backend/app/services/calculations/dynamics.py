"""Помесячная динамика за год: всегда 12 периодов.

Факт возвращается для `CLOSED` и `OPEN` (последний — с признаком предварительности), для
`NO_DATA` факт равен `None`, а не нулю. План возвращается независимо от статуса: он
существует и для будущих месяцев, иначе на графике не будет годовой плановой линии.

Остаток на конец месяца считается только там, где цепочка от января не прерывалась.

Накопительный итог факта считается по тому же правилу: он суммируется от января и
обрывается на первом месяце без факта — «пропустить» `NO_DATA` и продолжить нельзя, иначе
кривая накопления будет описывать ряд, которого нет. Накопительный план существует для всех
12 месяцев, потому что план задан на весь год.
"""

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.calculations.cashflow import monthly_totals
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import Dynamics, DynamicsPeriod
from app.services.calculations.plan_rules import group_plan, sum_optional
from app.services.calculations.selection import Selection, all_of, group_fact_rows


def _plan_total(
    context: CalculationContext,
    groups: Sequence[queries.GroupRef],
    *,
    period: int,
    categories: Sequence[queries.CategoryRef],
) -> Decimal | None:
    """План набора групп за один месяц без двойного счёта."""
    return sum_optional(
        [
            group_plan(
                group_id=group.id,
                periods=(period,),
                group_plan_rows=context.plan_group_rows,
                category_plan_rows=context.plan_category_rows,
                categories=categories,
            ).amount
            for group in groups
        ]
    )


def _accumulate(running: Decimal | None, value: Decimal | None, *, broken: bool) -> Decimal | None:
    """Накопительный итог, который не перепрыгивает через месяц без данных."""
    if broken or value is None or running is None:
        return None
    return running + value


def dynamics_from_context(
    context: CalculationContext, *, selection: Selection | None = None
) -> Dynamics:
    """Факт, план и статус по каждому из 12 месяцев года."""
    period = context.period_context()
    chosen = selection or all_of(context.groups, context.categories)
    periods = period.full_year_periods
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=chosen,
    )
    totals = monthly_totals(
        context,
        period,
        periods,
        rows=rows,
        income_groups=chosen.income_groups,
        expense_groups=chosen.expense_groups,
    )
    running = context.opening_balance.amount
    income_running: Decimal | None = Decimal(0)
    expenses_running: Decimal | None = Decimal(0)
    net_running: Decimal | None = Decimal(0)
    income_plan_running: Decimal | None = Decimal(0)
    expenses_plan_running: Decimal | None = Decimal(0)
    net_plan_running: Decimal | None = Decimal(0)
    fact_chain_broken = False

    rendered: list[DynamicsPeriod] = []
    for month_period in periods:
        income_fact, expenses_fact = totals[month_period]
        net_fact = (
            None if income_fact is None or expenses_fact is None else income_fact - expenses_fact
        )
        income_plan = _plan_total(
            context, chosen.income_groups, period=month_period, categories=chosen.categories
        )
        expenses_plan = _plan_total(
            context, chosen.expense_groups, period=month_period, categories=chosen.categories
        )
        net_plan = (
            None
            if income_plan is None and expenses_plan is None
            else (income_plan or Decimal(0)) - (expenses_plan or Decimal(0))
        )

        closing = None
        if running is not None and net_fact is not None:
            closing = running + net_fact
            running = closing
        elif net_fact is None:
            # Цепочка остатка обрывается на первом месяце без факта.
            running = None

        if net_fact is None:
            fact_chain_broken = True
        income_running = _accumulate(income_running, income_fact, broken=fact_chain_broken)
        expenses_running = _accumulate(expenses_running, expenses_fact, broken=fact_chain_broken)
        net_running = _accumulate(net_running, net_fact, broken=fact_chain_broken)
        income_plan_running = _accumulate(income_plan_running, income_plan, broken=False)
        expenses_plan_running = _accumulate(expenses_plan_running, expenses_plan, broken=False)
        net_plan_running = _accumulate(net_plan_running, net_plan, broken=False)

        rendered.append(
            DynamicsPeriod(
                period_id=month_period,
                status=period.status_of(month_period),
                preliminary=period.is_preliminary_period(month_period),
                income_fact=income_fact,
                expenses_fact=expenses_fact,
                net_cashflow_fact=net_fact,
                income_plan=income_plan,
                expenses_plan=expenses_plan,
                net_cashflow_plan=net_plan,
                closing_balance_fact=closing,
                income_fact_cumulative=income_running,
                expenses_fact_cumulative=expenses_running,
                net_cashflow_fact_cumulative=net_running,
                income_plan_cumulative=income_plan_running,
                expenses_plan_cumulative=expenses_plan_running,
                net_cashflow_plan_cumulative=net_plan_running,
            )
        )

    return Dynamics(metadata=context.metadata(period), periods=tuple(rendered))


def calculate_dynamics(connection: Connection, *, year: int) -> Dynamics:
    """Отдельный расчёт динамики; для набора расчётов используйте общий контекст."""
    return dynamics_from_context(build_calculation_context(connection, year=year))
