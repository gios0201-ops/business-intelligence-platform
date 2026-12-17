"""Правило гранулярности плана (D9).

`fact_plan_finance` допускает план уровня группы (`category_id IS NULL`) и план уровня
категорий. Складывать их вместе нельзя — получится двойной счёт, особенно заметный на
доходах, где план существует только на уровне группы.

Правило для итога группы **в конкретном периоде**:

1. есть прямая строка уровня группы → берётся она;
2. иначе итог = сумма строк уровня категорий этой группы.

Правило применяется по каждому периоду отдельно, а уже потом результаты суммируются:
в одном месяце план может быть задан по группе, а в другом — по категориям.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.services.calculations.queries import CategoryRef

PLAN_LEVEL_GROUP: Final = "GROUP"
PLAN_LEVEL_CATEGORY: Final = "CATEGORY"
PLAN_LEVEL_NONE: Final = "NONE"


@dataclass(frozen=True, slots=True)
class GroupPlan:
    """План группы за набор периодов и уровень, на котором он задан."""

    amount: Decimal | None
    level: str


def _category_total(
    category_plan: Mapping[tuple[int, int], Decimal],
    categories: Sequence[CategoryRef],
    period: int,
) -> Decimal | None:
    values = [
        category_plan[(period, category.id)]
        for category in categories
        if (period, category.id) in category_plan
    ]
    return sum(values, Decimal(0)) if values else None


def group_plan(
    *,
    group_id: int,
    periods: Sequence[int],
    group_plan_rows: Mapping[tuple[int, int], Decimal],
    category_plan_rows: Mapping[tuple[int, int], Decimal],
    categories: Sequence[CategoryRef],
) -> GroupPlan:
    """Итог плана группы за периоды без двойного счёта."""
    group_categories = [category for category in categories if category.group_id == group_id]
    total: Decimal | None = None
    levels: set[str] = set()

    for period in periods:
        direct = group_plan_rows.get((period, group_id))
        if direct is not None:
            period_total: Decimal | None = direct
            levels.add(PLAN_LEVEL_GROUP)
        else:
            period_total = _category_total(category_plan_rows, group_categories, period)
            if period_total is not None:
                levels.add(PLAN_LEVEL_CATEGORY)
        if period_total is None:
            continue
        total = period_total if total is None else total + period_total

    if total is None:
        return GroupPlan(None, PLAN_LEVEL_NONE)
    # Если в разных периодах план задан по-разному, уровень считается категорийным:
    # он детальнее и честнее описывает происхождение итога.
    level = PLAN_LEVEL_GROUP if levels == {PLAN_LEVEL_GROUP} else PLAN_LEVEL_CATEGORY
    return GroupPlan(total, level)


def category_plan(
    *,
    category_id: int,
    periods: Sequence[int],
    category_plan_rows: Mapping[tuple[int, int], Decimal],
) -> Decimal | None:
    """План категории за периоды.

    План уровня группы по категориям не размазывается: искусственного плана категории
    не существует.
    """
    values = [
        category_plan_rows[(period, category_id)]
        for period in periods
        if (period, category_id) in category_plan_rows
    ]
    return sum(values, Decimal(0)) if values else None


def sum_optional(values: Sequence[Decimal | None]) -> Decimal | None:
    """Сумма, в которой отсутствие данных не превращается в ноль."""
    present = [value for value in values if value is not None]
    return sum(present, Decimal(0)) if present else None


def fact_sum(
    rows: Mapping[tuple[int, int], Decimal],
    periods: Sequence[int],
    entity_id: int,
) -> Decimal | None:
    """Факт сущности за периоды.

    Правило «NULL ≠ 0» относится к периоду, а не к строке справочника. Если периодов с
    фактом нет (`NO_DATA`), результат — `None`. Если период с фактом есть, а строк по
    этой группе или категории в нём нет, это настоящий ноль: данные за месяц собраны,
    просто движения по статье не было.
    """
    if not periods:
        return None
    return sum((rows.get((period, entity_id), Decimal(0)) for period in periods), Decimal(0))
