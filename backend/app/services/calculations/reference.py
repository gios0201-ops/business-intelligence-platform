"""«Справка»: полный состав доходов и расходов за выбранный период (2.5E, D143).

Справка ничего не пересчитывает по-своему. Итоги разделов и суммы групп берутся из той же
сводки финансов, что и Dashboard (`finance.py`), а состав группы — из факта по категориям
того же снимка данных. Поэтому Справка, Dashboard и выгрузка XLSX разойтись не могут.

Режим периода — общий `PeriodContext`: месяц, квартал, произвольный диапазон месяцев (D140)
и «весь год» (YTD по непрерывной цепочке закрытых месяцев, D46). Собственной арифметики
периодов здесь нет.

Доля считается от итога своего раздела: расходная группа и её статьи — от итога расходов,
доходная — от итога доходов. Сначала суммируются деньги всех выбранных месяцев и только
потом считается процент: среднее помесячных долей дало бы другое число (D144).

Отсутствие данных остаётся отсутствием: у группы без факта сумма `None`, а не ноль (D45).
Если итог раздела нулевой или его нет, доля не определена (`None`): деление на ноль не
подменяется нулём. Статьи без факта в состав не попадают — показывать нечего; группа
остаётся в Справке всегда, чтобы «нет данных» отличалось от «группы нет».

Состав полный: ограничения «топ-N» в Справке нет, ни одна статья не скрыта.
"""

from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import (
    ReferenceCalculations,
    ReferenceGroup,
    ReferenceLine,
    ReferenceSection,
    percent,
)
from app.services.calculations.finance import finance_summary_from_context
from app.services.calculations.period_context import PeriodContext
from app.services.calculations.plan_rules import fact_sum
from app.services.calculations.selection import Selection, all_of

SECTION_INCOME = "INCOME"
SECTION_EXPENSES = "EXPENSES"


def _lines(
    context: CalculationContext,
    period: PeriodContext,
    selection: Selection,
    *,
    group_id: int,
    total: Decimal | None,
) -> tuple[ReferenceLine, ...]:
    """Статьи группы с фактом; доля — от итога раздела, а не от итога группы."""
    lines = []
    for category in selection.categories_of(group_id):
        amount = fact_sum(context.fact_by_category, period.fact_periods, category.id)
        if amount is None:
            continue
        lines.append(
            ReferenceLine(
                code=category.code,
                name=category.name,
                amount=amount,
                share_pct=percent(amount, total),
            )
        )
    return tuple(lines)


def _section(
    context: CalculationContext,
    period: PeriodContext,
    selection: Selection,
    *,
    kind: str,
    total: Decimal | None,
    amounts: dict[str, Decimal | None],
    expense: bool,
) -> ReferenceSection:
    groups = selection.expense_groups if expense else selection.income_groups
    return ReferenceSection(
        kind=kind,
        total=total,
        groups=tuple(
            ReferenceGroup(
                code=group.code,
                name=group.name,
                amount=amounts.get(group.code),
                share_pct=percent(amounts.get(group.code), total),
                items=_lines(context, period, selection, group_id=group.id, total=total),
            )
            for group in groups
        ),
    )


def reference_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
) -> ReferenceCalculations:
    """Справка за месяц, квартал, диапазон месяцев или год на общем контексте расчётов."""
    chosen = selection or all_of(context.groups, context.categories)
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    finance = finance_summary_from_context(
        context, month=month, quarter=quarter, period_range=period_range, selection=chosen
    )
    amounts = {group.code: group.metrics.fact for group in finance.groups}
    return ReferenceCalculations(
        year=context.year,
        month=month,
        quarter=quarter,
        period_range=period_range,
        finance=finance,
        income=_section(
            context,
            period,
            chosen,
            kind=SECTION_INCOME,
            total=finance.total_income.fact,
            amounts=amounts,
            expense=False,
        ),
        expenses=_section(
            context,
            period,
            chosen,
            kind=SECTION_EXPENSES,
            total=finance.total_expenses.fact,
            amounts=amounts,
            expense=True,
        ),
    )


def calculate_reference(
    connection: Connection,
    *,
    year: int,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
) -> ReferenceCalculations:
    """Отдельный расчёт Справки; для набора расчётов используйте общий контекст."""
    return reference_from_context(
        build_calculation_context(connection, year=year),
        month=month,
        quarter=quarter,
        period_range=period_range,
    )
