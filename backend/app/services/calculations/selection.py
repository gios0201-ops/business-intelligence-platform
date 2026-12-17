"""Фильтр аналитики по группе и категории.

Фильтр не меняет правил расчёта: он только сужает набор строк справочника, по которым
берутся факт и план. Все инварианты сохраняются — план уровня группы по категориям не
размазывается (D9), `NULL` не превращается в ноль (D45), проценты считаются той же
формулой (D59).

Чему фильтр НЕ подчиняется и почему:

* денежный поток и остаток — величины организации целиком, а не статьи; отфильтрованный
  «остаток по категории» не имеет смысла;
* численность — собственный набор данных со своими группами персонала;
* полный годовой план в сводке считается по тем же отобранным группам, что и остальное.

Выбор категории автоматически означает и её группу: иерархия берётся из справочника,
а не додумывается.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.services.calculations import queries
from app.services.calculations.errors import DimensionNotAvailableError

DIMENSION_GROUP: Final = "group"
DIMENSION_CATEGORY: Final = "category"


@dataclass(frozen=True, slots=True)
class Selection:
    """Отобранные группы и категории одного запроса."""

    groups: tuple[queries.GroupRef, ...]
    categories: tuple[queries.CategoryRef, ...]
    group_code: str | None = None
    category_code: str | None = None

    @property
    def is_filtered(self) -> bool:
        return self.group_code is not None or self.category_code is not None

    @property
    def income_groups(self) -> tuple[queries.GroupRef, ...]:
        return tuple(group for group in self.groups if not group.is_expense)

    @property
    def expense_groups(self) -> tuple[queries.GroupRef, ...]:
        return tuple(group for group in self.groups if group.is_expense)

    @property
    def category_ids(self) -> frozenset[int]:
        return frozenset(category.id for category in self.categories)

    def categories_of(self, group_id: int) -> tuple[queries.CategoryRef, ...]:
        return tuple(category for category in self.categories if category.group_id == group_id)


def all_of(
    groups: Sequence[queries.GroupRef], categories: Sequence[queries.CategoryRef]
) -> Selection:
    """Выборка без фильтра: весь справочник."""
    return Selection(groups=tuple(groups), categories=tuple(categories))


def build_selection(
    *,
    groups: Sequence[queries.GroupRef],
    categories: Sequence[queries.CategoryRef],
    group_code: str | None = None,
    category_code: str | None = None,
) -> Selection:
    """Выборка по кодам справочника.

    Raises:
        DimensionNotAvailableError: неизвестный код или категория не из указанной группы.
    """
    if category_code is None and group_code is None:
        return all_of(groups, categories)

    if category_code is not None:
        category = next((item for item in categories if item.code == category_code), None)
        if category is None:
            raise DimensionNotAvailableError(DIMENSION_CATEGORY, category_code)
        group = next((item for item in groups if item.id == category.group_id), None)
        if group is None:
            raise DimensionNotAvailableError(DIMENSION_CATEGORY, category_code)
        if group_code is not None and group.code != group_code:
            raise DimensionNotAvailableError(
                DIMENSION_CATEGORY,
                category_code,
                reason=f"категория «{category_code}» не входит в группу «{group_code}»",
            )
        return Selection(
            groups=(group,),
            categories=(category,),
            group_code=group.code,
            category_code=category.code,
        )

    assert group_code is not None
    group = next((item for item in groups if item.code == group_code), None)
    if group is None:
        raise DimensionNotAvailableError(DIMENSION_GROUP, group_code)
    return Selection(
        groups=(group,),
        categories=tuple(item for item in categories if item.group_id == group.id),
        group_code=group.code,
    )


def group_fact_rows(
    *,
    fact_by_category: Mapping[tuple[int, int], Decimal],
    fact_by_group: Mapping[tuple[int, int], Decimal],
    categories: Sequence[queries.CategoryRef],
    selection: Selection,
) -> Mapping[tuple[int, int], Decimal]:
    """Факт групп с учётом фильтра.

    Без фильтра возвращается уже посчитанный контекстом агрегат; с фильтром сумма
    пересобирается из факта отобранных категорий — новых запросов к БД при этом нет.
    """
    if not selection.is_filtered:
        return fact_by_group
    allowed = selection.category_ids
    group_of = {category.id: category.group_id for category in categories}
    totals: dict[tuple[int, int], Decimal] = {}
    for (period, category_id), amount in fact_by_category.items():
        if category_id not in allowed:
            continue
        key = (period, group_of[category_id])
        totals[key] = totals.get(key, Decimal(0)) + amount
    return totals
