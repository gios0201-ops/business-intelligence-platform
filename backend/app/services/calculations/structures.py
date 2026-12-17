"""Структуры факта: расходы по группам, доходы и проект по категориям.

Считаются только по факту. Доля элемента — от итога соответствующей структуры; если итог
нулевой или отсутствует, доля не определена и равна `None`, а не нулю.

Группа для структуры задаётся техническим кодом справочника: коды стабильны, а
отображаемые названия могут меняться.
"""

from decimal import Decimal
from typing import Final

from sqlalchemy import Connection

from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import Structure, StructureItem, percent
from app.services.calculations.period_context import PeriodContext
from app.services.calculations.plan_rules import fact_sum
from app.services.calculations.selection import Selection, all_of, group_fact_rows

STRUCTURE_EXPENSES: Final = "EXPENSES"
STRUCTURE_INCOME: Final = "INCOME_CATEGORIES"
STRUCTURE_PROJECT: Final = "PROJECT_CATEGORIES"

PROJECT_GROUP_CODE: Final = "PROJECT"


def _structure(kind: str, values: list[tuple[str, str, Decimal]]) -> Structure:
    total = sum((item[2] for item in values), Decimal(0)) if values else None
    return Structure(
        kind=kind,
        total=total,
        items=tuple(
            StructureItem(code=code, name=name, amount=amount, share_pct=percent(amount, total))
            for code, name, amount in values
        ),
    )


def expense_structure(
    context: CalculationContext, period: PeriodContext, selection: Selection | None = None
) -> Structure:
    """Расходы по группам: ФОТ, персонал, проект, прочие."""
    chosen = selection or all_of(context.groups, context.categories)
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=chosen,
    )
    values: list[tuple[str, str, Decimal]] = []
    for group in chosen.expense_groups:
        amount = fact_sum(rows, period.fact_periods, group.id)
        if amount is not None:
            values.append((group.code, group.name, amount))
    return _structure(STRUCTURE_EXPENSES, values)


def category_structure(
    context: CalculationContext,
    period: PeriodContext,
    *,
    group_code: str,
    kind: str,
    selection: Selection | None = None,
) -> Structure:
    """Категории одной группы с долями от её итога."""
    chosen = selection or all_of(context.groups, context.categories)
    group = next((item for item in chosen.groups if item.code == group_code), None)
    if group is None:
        return Structure(kind=kind, total=None, items=())

    values: list[tuple[str, str, Decimal]] = []
    for category in chosen.categories_of(group.id):
        amount = fact_sum(context.fact_by_category, period.fact_periods, category.id)
        if amount is not None:
            values.append((category.code, category.name, amount))
    return _structure(kind, values)


def structures_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
) -> dict[str, Structure]:
    """Три структуры факта за месяц, квартал или YTD."""
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or all_of(context.groups, context.categories)
    income_group = next(iter(chosen.income_groups), None)
    return {
        STRUCTURE_EXPENSES: expense_structure(context, period, chosen),
        STRUCTURE_INCOME: category_structure(
            context,
            period,
            group_code="" if income_group is None else income_group.code,
            kind=STRUCTURE_INCOME,
            selection=chosen,
        ),
        STRUCTURE_PROJECT: category_structure(
            context,
            period,
            group_code=PROJECT_GROUP_CODE,
            kind=STRUCTURE_PROJECT,
            selection=chosen,
        ),
    }


def calculate_structures(
    connection: Connection, *, year: int, month: int | None = None
) -> dict[str, Structure]:
    """Отдельный расчёт структур; для набора расчётов используйте общий контекст."""
    return structures_from_context(build_calculation_context(connection, year=year), month=month)
