"""План и факт по группам с детализацией до категорий.

План уровня группы по категориям не размазывается: если у группы есть только групповой
план, категории показываются с фактом и `plan = NULL`. Придуманного плана категории не
существует.

Категории возвращаются в порядке `sort_order` справочника.
"""

from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import (
    CategoryMetrics,
    GroupBreakdown,
    Metrics,
    PlanFactBreakdown,
)
from app.services.calculations.plan_rules import (
    category_plan,
    fact_sum,
    group_plan,
    sum_optional,
)
from app.services.calculations.selection import Selection, all_of


def plan_fact_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
) -> PlanFactBreakdown:
    """Дерево «группа → категории» с планом, фактом и отклонениями."""
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or all_of(context.groups, context.categories)
    fact_periods = period.fact_periods
    plan_periods = period.plan_periods

    breakdown: list[GroupBreakdown] = []
    for group in chosen.groups:
        plan = group_plan(
            group_id=group.id,
            periods=plan_periods,
            group_plan_rows=context.plan_group_rows,
            category_plan_rows=context.plan_category_rows,
            categories=chosen.categories,
        )
        category_metrics: list[CategoryMetrics] = []
        facts: list[Decimal | None] = []
        for category in chosen.categories_of(group.id):
            fact = fact_sum(context.fact_by_category, fact_periods, category.id)
            facts.append(fact)
            category_metrics.append(
                CategoryMetrics(
                    code=category.code,
                    name=category.name,
                    sort_order=category.sort_order,
                    metrics=Metrics.of(
                        fact,
                        category_plan(
                            category_id=category.id,
                            periods=plan_periods,
                            category_plan_rows=context.plan_category_rows,
                        ),
                    ),
                )
            )
        breakdown.append(
            GroupBreakdown(
                code=group.code,
                name=group.name,
                kind=group.kind,
                metrics=Metrics.of(sum_optional(facts), plan.amount),
                plan_level=plan.level,
                categories=tuple(category_metrics),
            )
        )

    return PlanFactBreakdown(metadata=context.metadata(period), groups=tuple(breakdown))


def calculate_plan_fact(
    connection: Connection, *, year: int, month: int | None = None
) -> PlanFactBreakdown:
    """Отдельный расчёт дерева; для набора расчётов используйте общий контекст."""
    return plan_fact_from_context(build_calculation_context(connection, year=year), month=month)
