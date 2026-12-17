"""Сравнение периодов: факт выбранного периода A с фактом периода B.

Это отдельный вопрос от план-фактного анализа: здесь сравнивается **факт с фактом**,
а не факт с планом. Плановые значения в блок не входят.

База сравнения B:

* **по умолчанию** — предыдущий сопоставимый период того же года: месяц — предыдущий месяц,
  квартал — предыдущий квартал. У января и первого квартала его нет, у режима «весь год»
  сопоставимого периода не существует;
* **по выбору пользователя** (`ComparisonTarget`) — любой период того же типа: месяц
  сравнивается только с месяцем, квартал — только с кварталом. Год не обязан совпадать:
  для периода другого года строится контекст этого года в том же снимке данных, поэтому
  «август 2026 к августу 2025» заработает, как только в системе появятся данные 2025 года.

Изменение — `A − B`, относительное изменение — та же функция `percent`, что и везде
(D59 не меняется). Термин MoM/QoQ применим только к непосредственно предыдущему
периоду; признак `adjacent` говорит клиенту, соседние ли A и B.

Недоступность — нормальное состояние с машинным кодом причины, а не ошибка. Если в одном
из периодов нет факта (`NO_DATA`), сравнение не проводится: отсутствие данных не равно нулю.
Открытый период сравнивается, но помечается предварительным — и A, и B.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.services.calculations import queries
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import ComparisonMetric, PeriodComparison, PeriodRef
from app.services.calculations.errors import YearNotAvailableError
from app.services.calculations.period_context import (
    MONTHS_IN_QUARTER,
    MONTHS_IN_YEAR,
    PeriodContext,
)
from app.services.calculations.plan_rules import fact_sum, sum_optional
from app.services.calculations.selection import Selection, group_fact_rows

BASIS_PREVIOUS: Final = "PREVIOUS"
BASIS_SELECTED: Final = "SELECTED"

REASON_YTD: Final = "NOT_APPLICABLE_FOR_YTD"
# Диапазон — явный срез пользователя: базу сравнения за него система не придумывает (D140).
REASON_RANGE: Final = "NOT_APPLICABLE_FOR_RANGE"
REASON_NO_PREVIOUS: Final = "NO_PREVIOUS_PERIOD_IN_YEAR"
REASON_NO_PREVIOUS_FACT: Final = "PREVIOUS_PERIOD_NO_FACT"
REASON_NO_CURRENT_FACT: Final = "CURRENT_PERIOD_NO_FACT"
REASON_NO_COMPARISON_FACT: Final = "COMPARISON_PERIOD_NO_FACT"
REASON_COMPARISON_NOT_AVAILABLE: Final = "COMPARISON_PERIOD_NOT_AVAILABLE"

KEY_INCOME: Final = "income"
KEY_EXPENSES: Final = "expenses"
KEY_NET: Final = "net_cashflow"

NAME_INCOME: Final = "Доходы"
NAME_EXPENSES: Final = "Расходы"
NAME_NET: Final = "Денежный результат"

QUARTERS_IN_YEAR: Final = MONTHS_IN_YEAR // MONTHS_IN_QUARTER


class InvalidComparisonError(ValueError):
    """Запрошенное сравнение противоречиво, а не просто недоступно.

    Месяц с кварталом, сравнение в режиме «весь год» или периода с самим собой — ошибка
    запроса (HTTP 422), а не состояние данных.
    """


@dataclass(frozen=True, slots=True)
class ComparisonTarget:
    """Период B, выбранный пользователем: месяц или квартал указанного года."""

    year: int
    month: int | None = None
    quarter: int | None = None

    def __post_init__(self) -> None:
        if (self.month is None) == (self.quarter is None):
            raise InvalidComparisonError("период сравнения — это либо месяц, либо квартал")


@dataclass(frozen=True, slots=True)
class ComparisonBase:
    """Период B вместе с контекстом его года: факт B читается из этого контекста."""

    context: CalculationContext
    period: PeriodContext


@dataclass(frozen=True, slots=True)
class ResolvedComparison:
    """Итог выбора базы сравнения: сама база или причина, по которой её нет."""

    basis: str
    base: ComparisonBase | None = None
    reason: str | None = None


def validate_target(
    *,
    year: int,
    month: int | None,
    quarter: int | None,
    target: ComparisonTarget | None,
    period_range: tuple[int, int] | None = None,
) -> None:
    """Типы периодов A и B совпадают, и это разные периоды.

    Raises:
        InvalidComparisonError: сравнение противоречиво.
    """
    if target is None:
        return
    if period_range is not None:
        raise InvalidComparisonError("для выбранного диапазона сравнение периодов не применяется")
    if month is None and quarter is None:
        raise InvalidComparisonError("в режиме «весь год» сравнение периодов не применяется")
    if month is not None and target.month is None:
        raise InvalidComparisonError("месяц сравнивается только с месяцем")
    if quarter is not None and target.quarter is None:
        raise InvalidComparisonError("квартал сравнивается только с кварталом")
    if (target.year, target.month, target.quarter) == (year, month, quarter):
        raise InvalidComparisonError("период нельзя сравнить с самим собой")


def previous_period_context(
    context: CalculationContext, period: PeriodContext
) -> PeriodContext | None:
    """Предыдущий сопоставимый период того же года или `None`."""
    if period.is_range:
        return None
    if period.is_quarter:
        assert period.requested_quarter is not None
        if period.requested_quarter == 1:
            return None
        return context.period_context(quarter=period.requested_quarter - 1)
    if period.requested_month is None:
        return None
    if period.requested_month == 1:
        return None
    return context.period_context(period.requested_month - 1)


def resolve_comparison(
    context: CalculationContext,
    period: PeriodContext,
    target: ComparisonTarget | None = None,
) -> ResolvedComparison:
    """База сравнения для периода A: предыдущая по умолчанию или выбранная пользователем.

    Период другого года читается в том же снимке (`context.connection`): контекст года
    строится только когда он действительно нужен, поэтому сравнение внутри года не добавляет
    запросов. Года нет в календаре — сравнение недоступно, а не ошибка всего Dashboard.

    Raises:
        InvalidComparisonError: сравнение противоречиво (см. `validate_target`).
    """
    if target is None:
        if period.is_range:
            return ResolvedComparison(basis=BASIS_PREVIOUS, reason=REASON_RANGE)
        if period.is_ytd:
            return ResolvedComparison(basis=BASIS_PREVIOUS, reason=REASON_YTD)
        previous = previous_period_context(context, period)
        if previous is None:
            return ResolvedComparison(basis=BASIS_PREVIOUS, reason=REASON_NO_PREVIOUS)
        return ResolvedComparison(basis=BASIS_PREVIOUS, base=ComparisonBase(context, previous))

    validate_target(
        year=context.year,
        month=period.requested_month,
        quarter=period.requested_quarter,
        target=target,
        period_range=period.requested_range,
    )
    if target.year == context.year:
        base_context = context
    else:
        try:
            base_context = build_calculation_context(context.connection, year=target.year)
        except YearNotAvailableError:
            return ResolvedComparison(basis=BASIS_SELECTED, reason=REASON_COMPARISON_NOT_AVAILABLE)
    base_period = base_context.period_context(target.month, quarter=target.quarter)
    return ResolvedComparison(basis=BASIS_SELECTED, base=ComparisonBase(base_context, base_period))


def is_adjacent(period: PeriodContext, base: PeriodContext) -> bool:
    """B — непосредственно предыдущий период A (в том числе декабрь → январь следующего года)."""
    if period.is_quarter and base.is_quarter:
        assert period.requested_quarter is not None
        if period.requested_quarter > 1:
            expected = (period.year, period.requested_quarter - 1)
        else:
            expected = (period.year - 1, QUARTERS_IN_YEAR)
        return (base.year, base.requested_quarter) == expected
    if period.requested_month is None or base.requested_month is None:
        return False
    if period.requested_month > 1:
        expected = (period.year, period.requested_month - 1)
    else:
        expected = (period.year - 1, MONTHS_IN_YEAR)
    return (base.year, base.requested_month) == expected


def _totals(
    context: CalculationContext, period: PeriodContext, selection: Selection
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Доходы, расходы и денежный результат факта за период выборки."""
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=selection,
    )
    periods = period.fact_periods
    income = sum_optional([fact_sum(rows, periods, group.id) for group in selection.income_groups])
    expenses = sum_optional(
        [fact_sum(rows, periods, group.id) for group in selection.expense_groups]
    )
    if income is None and expenses is None:
        net = None
    else:
        net = (income or Decimal(0)) - (expenses or Decimal(0))
    return income, expenses, net


def _group_facts(
    context: CalculationContext, period: PeriodContext, selection: Selection
) -> dict[int, Decimal | None]:
    rows = group_fact_rows(
        fact_by_category=context.fact_by_category,
        fact_by_group=context.fact_by_group,
        categories=context.categories,
        selection=selection,
    )
    return {group.id: fact_sum(rows, period.fact_periods, group.id) for group in selection.groups}


def comparison_of(
    context: CalculationContext,
    period: PeriodContext,
    resolved: ResolvedComparison,
    selection: Selection,
) -> PeriodComparison:
    """Сравнение факта периода A с фактом уже выбранной базы B."""
    current_ref = context.period_ref(period)
    base = resolved.base
    if base is None:
        return PeriodComparison(
            available=False,
            reason=resolved.reason,
            current=current_ref,
            previous=None,
            basis=resolved.basis,
        )

    previous_ref: PeriodRef = base.context.period_ref(base.period)
    adjacent = is_adjacent(period, base.period)

    def unavailable(reason: str) -> PeriodComparison:
        return PeriodComparison(
            available=False,
            reason=reason,
            current=current_ref,
            previous=previous_ref,
            basis=resolved.basis,
            adjacent=adjacent,
        )

    if not period.has_fact:
        return unavailable(REASON_NO_CURRENT_FACT)
    if not base.period.has_fact:
        selected = resolved.basis == BASIS_SELECTED
        return unavailable(REASON_NO_COMPARISON_FACT if selected else REASON_NO_PREVIOUS_FACT)

    current_income, current_expenses, current_net = _totals(context, period, selection)
    previous_income, previous_expenses, previous_net = _totals(base.context, base.period, selection)

    totals = (
        ComparisonMetric.of(
            key=KEY_INCOME,
            name=NAME_INCOME,
            kind=queries.GROUP_KIND_INCOME,
            current=current_income,
            previous=previous_income,
        ),
        ComparisonMetric.of(
            key=KEY_EXPENSES,
            name=NAME_EXPENSES,
            kind=queries.GROUP_KIND_EXPENSE,
            current=current_expenses,
            previous=previous_expenses,
        ),
        ComparisonMetric.of(
            key=KEY_NET,
            name=NAME_NET,
            kind=None,
            current=current_net,
            previous=previous_net,
        ),
    )

    current_groups = _group_facts(context, period, selection)
    previous_groups = _group_facts(base.context, base.period, selection)
    groups: Sequence[ComparisonMetric] = tuple(
        ComparisonMetric.of(
            key=group.code,
            name=group.name,
            kind=group.kind,
            current=current_groups.get(group.id),
            previous=previous_groups.get(group.id),
        )
        for group in selection.groups
    )

    return PeriodComparison(
        available=True,
        reason=None,
        current=current_ref,
        previous=previous_ref,
        totals=totals,
        groups=tuple(groups),
        basis=resolved.basis,
        adjacent=adjacent,
    )


def comparison_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
    target: ComparisonTarget | None = None,
) -> PeriodComparison:
    """Сравнение факта выбранного периода с предыдущим сопоставимым или выбранным периодом."""
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or Selection(groups=context.groups, categories=context.categories)
    return comparison_of(context, period, resolve_comparison(context, period, target), chosen)
