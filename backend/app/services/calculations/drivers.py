"""Драйверы отклонения: арифметическая декомпозиция уже посчитанных величин.

Блок отвечает на вопрос «из чего сложилось отклонение», а не «почему оно возникло».
Никаких причин, гипотез и факторного анализа здесь нет и быть не может: вклад строки —
это разность двух её собственных чисел.

Два разложения:

* `VARIANCE` — вклад в отклонение факта от плана за выбранный период;
* `COMPARISON` — вклад в изменение факта к базе сравнения: предыдущему сопоставимому
  периоду по умолчанию или периоду, выбранному пользователем (в том числе другого года).

Правило уровня разложения повторяет правило плана (D9): если план группы задан по
категориям, вклад считается по категориям; если план существует только на уровне группы
(так заведены доходы), группа даёт одну строку и по категориям не раскладывается —
искусственного плана категории не существует.

Категории с фактом, но без плана, в разложение отклонения не попадают: подставить им
план 0 значило бы нарушить «NULL ≠ 0». Их суммарный вклад виден отдельным полем
`unattributed`, чтобы декомпозиция оставалась честной и сходилась с итогом.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Final

from app.services.calculations import queries
from app.services.calculations.comparison import ComparisonBase
from app.services.calculations.context import CalculationContext
from app.services.calculations.dto import DriverItem, Drivers, DriverSet, Rankings, percent
from app.services.calculations.period_context import PeriodContext
from app.services.calculations.plan_rules import (
    PLAN_LEVEL_CATEGORY,
    PLAN_LEVEL_GROUP,
    category_plan,
    fact_sum,
    group_plan,
    sum_optional,
)
from app.services.calculations.selection import Selection, group_fact_rows

KIND_VARIANCE: Final = "VARIANCE"
KIND_COMPARISON: Final = "COMPARISON"

REASON_NO_FACT: Final = "NO_FACT_IN_PERIOD"
REASON_NO_PLAN: Final = "NO_PLAN_FOR_PERIOD"
REASON_NO_COMPARISON: Final = "NO_COMPARABLE_PERIOD"
REASON_NO_COMPARISON_FACT: Final = "NO_FACT_IN_COMPARISON_PERIOD"

DEFAULT_RANKING_LIMIT: Final = 10

_SortKey = tuple[Decimal, int, int, str]


def _sorted_items(rows: Sequence[tuple[_SortKey, DriverItem]]) -> tuple[DriverItem, ...]:
    """Сортировка по модулю вклада; ничьи разрешаются порядком справочника."""
    return tuple(item for _key, item in sorted(rows, key=lambda row: row[0]))


def _sort_key(contribution: Decimal, group_order: int, category_order: int, code: str) -> _SortKey:
    return (-abs(contribution), group_order, category_order, code)


def variance_drivers(
    context: CalculationContext, period: PeriodContext, selection: Selection
) -> DriverSet:
    """Вклад строк справочника в отклонение факта от плана."""
    if not period.has_fact:
        return DriverSet(kind=KIND_VARIANCE, available=False, reason=REASON_NO_FACT)

    fact_periods = period.fact_periods
    plan_periods = period.plan_periods
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=selection,
    )

    collected: list[tuple[_SortKey, DriverItem]] = []
    group_variances: list[Decimal | None] = []
    attributed = Decimal(0)
    has_plan = False

    for group in selection.groups:
        plan = group_plan(
            group_id=group.id,
            periods=plan_periods,
            group_plan_rows=context.plan_group_rows,
            category_plan_rows=context.plan_category_rows,
            categories=selection.categories,
        )
        group_fact = fact_sum(rows, fact_periods, group.id)
        if plan.amount is not None:
            has_plan = True
        group_variances.append(
            None if group_fact is None or plan.amount is None else group_fact - plan.amount
        )

        if plan.level == PLAN_LEVEL_GROUP:
            if group_fact is None or plan.amount is None:
                continue
            contribution = group_fact - plan.amount
            attributed += contribution
            collected.append(
                (
                    _sort_key(contribution, group.sort_order, -1, group.code),
                    DriverItem(
                        group_code=group.code,
                        group_name=group.name,
                        kind=group.kind,
                        level=PLAN_LEVEL_GROUP,
                        contribution=contribution,
                        share_pct=None,
                        base=plan.amount,
                        current=group_fact,
                    ),
                )
            )
            continue

        if plan.level != PLAN_LEVEL_CATEGORY:
            continue

        for category in selection.categories_of(group.id):
            category_fact = fact_sum(context.fact_by_category, fact_periods, category.id)
            planned = category_plan(
                category_id=category.id,
                periods=plan_periods,
                category_plan_rows=context.plan_category_rows,
            )
            if category_fact is None or planned is None:
                continue
            contribution = category_fact - planned
            attributed += contribution
            collected.append(
                (
                    _sort_key(contribution, group.sort_order, category.sort_order, category.code),
                    DriverItem(
                        group_code=group.code,
                        group_name=group.name,
                        kind=group.kind,
                        level=PLAN_LEVEL_CATEGORY,
                        contribution=contribution,
                        share_pct=None,
                        base=planned,
                        current=category_fact,
                        category_code=category.code,
                        category_name=category.name,
                    ),
                )
            )

    if not has_plan:
        return DriverSet(kind=KIND_VARIANCE, available=False, reason=REASON_NO_PLAN)

    total = sum_optional(group_variances)
    items = _sorted_items(collected)
    items = tuple(
        DriverItem(
            group_code=item.group_code,
            group_name=item.group_name,
            kind=item.kind,
            level=item.level,
            contribution=item.contribution,
            share_pct=percent(item.contribution, total),
            base=item.base,
            current=item.current,
            category_code=item.category_code,
            category_name=item.category_name,
        )
        for item in items
    )
    return DriverSet(
        kind=KIND_VARIANCE,
        available=True,
        total=total,
        attributed=attributed,
        unattributed=None if total is None else total - attributed,
        items=items,
    )


def comparison_drivers(
    context: CalculationContext,
    period: PeriodContext,
    base: ComparisonBase | None,
    selection: Selection,
) -> DriverSet:
    """Вклад категорий в изменение факта к базе сравнения B (предыдущей или выбранной).

    Вклад категории — `A − B`; факт B читается из контекста её года, поэтому база может
    относиться к другому году.
    """
    if base is None:
        return DriverSet(kind=KIND_COMPARISON, available=False, reason=REASON_NO_COMPARISON)
    if not period.has_fact:
        return DriverSet(kind=KIND_COMPARISON, available=False, reason=REASON_NO_FACT)
    if not base.period.has_fact:
        return DriverSet(kind=KIND_COMPARISON, available=False, reason=REASON_NO_COMPARISON_FACT)

    groups: dict[int, queries.GroupRef] = {group.id: group for group in selection.groups}
    collected: list[tuple[_SortKey, DriverItem]] = []
    total = Decimal(0)

    for category in selection.categories:
        group = groups.get(category.group_id)
        if group is None:
            continue
        current = fact_sum(context.fact_by_category, period.fact_periods, category.id)
        before = fact_sum(base.context.fact_by_category, base.period.fact_periods, category.id)
        if current is None or before is None:
            continue
        contribution = current - before
        total += contribution
        collected.append(
            (
                _sort_key(contribution, group.sort_order, category.sort_order, category.code),
                DriverItem(
                    group_code=group.code,
                    group_name=group.name,
                    kind=group.kind,
                    level=PLAN_LEVEL_CATEGORY,
                    contribution=contribution,
                    share_pct=None,
                    base=before,
                    current=current,
                    category_code=category.code,
                    category_name=category.name,
                ),
            )
        )

    items = tuple(
        DriverItem(
            group_code=item.group_code,
            group_name=item.group_name,
            kind=item.kind,
            level=item.level,
            contribution=item.contribution,
            share_pct=percent(item.contribution, total),
            base=item.base,
            current=item.current,
            category_code=item.category_code,
            category_name=item.category_name,
        )
        for item in _sorted_items(collected)
    )
    return DriverSet(
        kind=KIND_COMPARISON,
        available=True,
        total=total,
        attributed=total,
        unattributed=Decimal(0),
        items=items,
    )


def rankings_of(drivers: Drivers, *, limit: int = DEFAULT_RANKING_LIMIT) -> Rankings:
    """Сортировки поверх вкладов: наибольшее отклонение, рост и снижение.

    Отрицательные значения не отбрасываются (DQ-13): они попадают в «снижение» и в
    разложение отклонения, а не исчезают из выдачи.
    """
    variance = drivers.variance.items[:limit] if drivers.variance.available else ()
    growth: tuple[DriverItem, ...] = ()
    decline: tuple[DriverItem, ...] = ()
    if drivers.comparison.available:
        positive = [item for item in drivers.comparison.items if item.contribution > 0]
        negative = [item for item in drivers.comparison.items if item.contribution < 0]
        growth = tuple(sorted(positive, key=lambda item: -item.contribution)[:limit])
        decline = tuple(sorted(negative, key=lambda item: item.contribution)[:limit])
    return Rankings(limit=limit, variance=variance, growth=growth, decline=decline)
