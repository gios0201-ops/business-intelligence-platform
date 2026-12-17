"""Top-N категорий расходов.

В отличие от исходной книги, где «ТОП-20» выводился без сортировки, здесь список
действительно отсортирован по убыванию суммы. При равных суммах порядок стабилен:
группа, затем `sort_order` категории, затем код — одинаковый вход всегда даёт одинаковый
вывод.

Доходные группы в расчёт не входят. Нулевые категории по умолчанию исключаются;
отрицательные значения legacy остаются и считаются наравне с остальными — их
существование задокументировано (DQ-13), молча отбрасывать их нельзя.
"""

from decimal import Decimal
from typing import Final

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import TopExpense, TopExpenses, percent
from app.services.calculations.plan_rules import fact_sum
from app.services.calculations.selection import Selection, all_of, group_fact_rows

DEFAULT_LIMIT: Final = 20


def top_expenses_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    limit: int = DEFAULT_LIMIT,
    include_zero: bool = False,
    selection: Selection | None = None,
) -> TopExpenses:
    """Top-N расходных категорий с долей от итога расходов."""
    if limit <= 0:
        raise ValueError("размер Top-N должен быть положительным")

    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or all_of(context.groups, context.categories)
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=chosen,
    )
    fact_periods = period.fact_periods
    groups = {group.id: group for group in chosen.groups}
    expense_group_ids = {group.id for group in chosen.expense_groups}

    total_expenses = None
    if fact_periods:
        total_expenses = sum(
            (
                fact_sum(rows, fact_periods, group_id) or Decimal(0)
                for group_id in expense_group_ids
            ),
            Decimal(0),
        )

    scored: list[tuple[Decimal, queries.CategoryRef]] = []
    excluded_zero = 0
    negative = 0
    for category in chosen.categories:
        if category.group_id not in expense_group_ids:
            continue
        amount = fact_sum(context.fact_by_category, fact_periods, category.id)
        if amount is None:
            continue
        if amount == 0 and not include_zero:
            excluded_zero += 1
            continue
        if amount < 0:
            negative += 1
        scored.append((amount, category))

    scored.sort(
        key=lambda item: (
            -item[0],
            groups[item[1].group_id].sort_order,
            item[1].sort_order,
            item[1].code,
        )
    )

    return TopExpenses(
        metadata=context.metadata(period),
        limit=limit,
        total_expenses=total_expenses,
        items=tuple(
            TopExpense(
                rank=index,
                group_code=groups[category.group_id].code,
                group_name=groups[category.group_id].name,
                category_code=category.code,
                category_name=category.name,
                amount=amount,
                share_pct=percent(amount, total_expenses),
            )
            for index, (amount, category) in enumerate(scored[:limit], start=1)
        ),
        excluded_zero=excluded_zero,
        negative_included=negative,
    )


def calculate_top_expenses(
    connection: Connection,
    *,
    year: int,
    month: int | None = None,
    limit: int = DEFAULT_LIMIT,
    include_zero: bool = False,
) -> TopExpenses:
    """Отдельный расчёт Top-N; для набора расчётов используйте общий контекст."""
    return top_expenses_from_context(
        build_calculation_context(connection, year=year),
        month=month,
        limit=limit,
        include_zero=include_zero,
    )
