"""Сводка финансов: пять групп, итоги расходов, доходов и денежного результата.

Коды групп берутся из справочника, а не задаются в коде: расходными считаются все группы
с `kind = 'expense'`, доходной — с `kind = 'income'`. Отображаемые названия тоже приходят
из справочника.

Режимы:

* месяц — факт и план выбранного периода;
* «весь год» — YTD: факт и план по непрерывной цепочке `CLOSED` от января, плюс отдельный
  полный годовой план за все 12 месяцев. Фактический результат части года никогда не
  называется годовым фактом.

Для месяца и квартала рядом со сводкой выбранного периода считается накопленный итог года
(`ytd_summary_from_context`) — по тем же правилам D46, что и режим «весь год».
"""

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import (
    FinanceSummary,
    GroupMetrics,
    Metrics,
    YtdSummary,
    percent,
)
from app.services.calculations.plan_rules import fact_sum, group_plan, sum_optional
from app.services.calculations.selection import Selection, all_of, group_fact_rows


def _group_metrics(
    group: queries.GroupRef, *, fact: Decimal | None, plan: Decimal | None
) -> GroupMetrics:
    return GroupMetrics(
        code=group.code, name=group.name, kind=group.kind, metrics=Metrics.of(fact, plan)
    )


def _difference(income: Decimal | None, expenses: Decimal | None) -> Decimal | None:
    if income is None and expenses is None:
        return None
    return (income or Decimal(0)) - (expenses or Decimal(0))


def _totals_over(
    context: CalculationContext,
    *,
    fact_periods: Sequence[int],
    plan_periods: Sequence[int],
    selection: Selection,
) -> tuple[tuple[GroupMetrics, ...], Metrics, Metrics, Metrics]:
    """Группы и итоги за заданные периоды факта и плана — общая арифметика сводок."""
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=selection,
    )
    groups: list[GroupMetrics] = []
    income_fact: Decimal | None = None
    income_plan: Decimal | None = None
    expense_facts: list[Decimal | None] = []
    expense_plans: list[Decimal | None] = []

    for group in selection.groups:
        fact = fact_sum(rows, fact_periods, group.id)
        plan = group_plan(
            group_id=group.id,
            periods=plan_periods,
            group_plan_rows=context.plan_group_rows,
            category_plan_rows=context.plan_category_rows,
            categories=selection.categories,
        ).amount
        groups.append(_group_metrics(group, fact=fact, plan=plan))
        if group.is_expense:
            expense_facts.append(fact)
            expense_plans.append(plan)
        else:
            income_fact = sum_optional([income_fact, fact])
            income_plan = sum_optional([income_plan, plan])

    total_expenses = Metrics.of(sum_optional(expense_facts), sum_optional(expense_plans))
    total_income = Metrics.of(income_fact, income_plan)
    # Доля расходной группы считается от уже собранного точного итога расходов (D157):
    # сумма сначала, процент потом. Усреднять месячные проценты нельзя — итог не средний.
    groups = [
        replace(group, share_pct=percent(group.metrics.fact, total_expenses.fact))
        if group.kind == queries.GROUP_KIND_EXPENSE
        else group
        for group in groups
    ]
    net = Metrics.of(
        _difference(total_income.fact, total_expenses.fact),
        _difference(total_income.plan, total_expenses.plan),
    )
    return tuple(groups), total_income, total_expenses, net


def finance_summary_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
) -> FinanceSummary:
    """Сводка по группам за месяц, квартал или YTD с отдельным полным годовым планом."""
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or all_of(context.groups, context.categories)
    groups, total_income, total_expenses, net = _totals_over(
        context,
        fact_periods=period.fact_periods,
        plan_periods=period.plan_periods,
        selection=chosen,
    )
    full_year_plan = tuple(
        _group_metrics(
            group,
            fact=None,
            plan=group_plan(
                group_id=group.id,
                periods=period.full_year_periods,
                group_plan_rows=context.plan_group_rows,
                category_plan_rows=context.plan_category_rows,
                categories=chosen.categories,
            ).amount,
        )
        for group in chosen.groups
    )
    return FinanceSummary(
        metadata=context.metadata(period),
        groups=groups,
        total_income=total_income,
        total_expenses=total_expenses,
        net_cashflow=net,
        full_year_plan=full_year_plan,
    )


def ytd_summary_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
) -> YtdSummary:
    """Накопленный итог года для выбранного месяца или квартала (D46).

    Факт и план берутся по одним и тем же периодам — закрытой цепочке от января,
    обрезанной концом выбранного периода. Открытый и `NO_DATA`-месяц в итог не входят.
    Считается по уже загруженным агрегатам контекста: новых запросов к БД нет.
    """
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or all_of(context.groups, context.categories)
    periods = period.ytd_periods
    groups, total_income, total_expenses, net = _totals_over(
        context, fact_periods=periods, plan_periods=periods, selection=chosen
    )
    return YtdSummary(
        periods=periods,
        total_income=total_income,
        total_expenses=total_expenses,
        net_cashflow=net,
        groups=groups,
    )


def calculate_finance_summary(
    connection: Connection, *, year: int, month: int | None = None
) -> FinanceSummary:
    """Отдельный расчёт сводки; для набора расчётов используйте общий контекст."""
    return finance_summary_from_context(
        build_calculation_context(connection, year=year), month=month
    )
