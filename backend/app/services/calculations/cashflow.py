"""Денежный поток: остаток на начало, движение за месяц и остаток на конец.

Январь начинается с активного `fact_opening_balance`; каждый следующий месяц начинается с
остатка на конец предыдущего. Цепочка строится последовательно и обрывается на первом
месяце без факта: перепрыгивать через `NO_DATA` нельзя, иначе остаток станет выдумкой.

Открытый месяц можно посмотреть отдельно — тогда его остаток на конец предварительный,
но в цепочку YTD такой месяц не входит.

У месяца без цепочки (`NO_DATA` или цепочка прервана раньше) нет ни остатка на начало, ни на
конец: оба `None`, периодов нет (D58).

Остаток по умолчанию не подтверждён (D14.b): признак передаётся наружу и не скрывается.
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.dto import Cashflow, CashflowPeriod
from app.services.calculations.period_context import PeriodContext
from app.services.calculations.plan_rules import fact_sum


def monthly_totals(
    context: CalculationContext,
    period: PeriodContext,
    periods: Sequence[int],
    *,
    rows: Mapping[tuple[int, int], Decimal] | None = None,
    income_groups: Sequence[queries.GroupRef] | None = None,
    expense_groups: Sequence[queries.GroupRef] | None = None,
) -> dict[int, tuple[Decimal | None, Decimal | None]]:
    """Доходы и расходы по каждому периоду: `None` — периода без факта.

    Наборы групп и агрегат факта можно передать явно: так блок динамики учитывает фильтр,
    а денежный поток остаётся величиной организации целиком и считается без фильтра.
    """
    rows = context.fact_by_group if rows is None else rows
    income_refs = context.income_groups if income_groups is None else income_groups
    expense_refs = context.expense_groups if expense_groups is None else expense_groups
    totals: dict[int, tuple[Decimal | None, Decimal | None]] = {}
    for month_period in periods:
        if not period.has_fact_in(month_period):
            totals[month_period] = (None, None)
            continue
        single = (month_period,)
        income = sum(
            (fact_sum(rows, single, group.id) or Decimal(0) for group in income_refs),
            Decimal(0),
        )
        expenses = sum(
            (fact_sum(rows, single, group.id) or Decimal(0) for group in expense_refs),
            Decimal(0),
        )
        totals[month_period] = (income, expenses)
    return totals


def chain_periods(period: PeriodContext) -> tuple[int, ...]:
    """Периоды цепочки остатка.

    YTD — непрерывная цепочка `CLOSED`. Для выбранного месяца цепочка идёт от января до
    этого месяца и обрывается, если по пути встретился месяц без факта. Для диапазона (D140)
    правило то же: цепочка строится от января до последнего выбранного месяца, поэтому
    остаток на начало апреля — это остаток на конец марта, как и в режиме месяца.
    """
    if period.is_ytd:
        return period.closed_periods_ytd
    last = (
        max(period.requested_periods)
        if period.is_range and period.requested_periods
        else period.requested_period_id
    )
    if last is None:
        return ()
    chain: list[int] = []
    for month_period in period.full_year_periods:
        if not period.has_fact_in(month_period):
            break
        chain.append(month_period)
        if month_period == last:
            return tuple(chain)
    # Последний запрошенный месяц не достигнут: цепочка прервана раньше.
    return tuple(chain) if period.is_range else ()


def cashflow_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    period_range: tuple[int, int] | None = None,
) -> Cashflow:
    """Денежный поток за месяц, диапазон месяцев или по цепочке закрытых периодов."""
    period = context.period_context(month, period_range=period_range)
    balance = context.opening_balance

    periods = chain_periods(period)
    totals = monthly_totals(context, period, periods)

    rendered: list[CashflowPeriod] = []
    running = balance.amount
    for month_period in periods:
        income, expenses = totals[month_period]
        opening = running
        if income is None or expenses is None or opening is None:
            net = None
            closing = None
        else:
            net = income - expenses
            closing = opening + net
        rendered.append(
            CashflowPeriod(
                period_id=month_period,
                status=period.status_of(month_period),
                preliminary=period.is_preliminary_period(month_period),
                opening_balance=opening,
                income=income,
                expenses=expenses,
                net_cashflow=net,
                closing_balance=closing,
            )
        )
        running = closing

    # В режиме месяца и диапазона наружу отдаются только выбранные месяцы; цепочка нужна была,
    # чтобы получить корректный остаток на начало первого из них.
    if period.is_ytd:
        visible = tuple(rendered)
    else:
        chosen = set(period.requested_periods or ())
        visible = tuple(item for item in rendered if item.period_id in chosen)

    if visible:
        opening_balance = visible[0].opening_balance
    elif period.is_ytd:
        # Весь год без закрытых месяцев: остаток на начало года определён.
        opening_balance = balance.amount
    else:
        # Месяц без цепочки остатка (NO_DATA или цепочка прервана раньше): остатка на его
        # начало не существует, а начальный остаток года за него выдавать нельзя (D58).
        opening_balance = None

    return Cashflow(
        metadata=context.metadata(period),
        periods=visible,
        opening_balance=opening_balance,
        opening_balance_confirmed=balance.is_confirmed,
        closing_balance=visible[-1].closing_balance if visible else None,
    )


def calculate_cashflow(
    connection: Connection,
    *,
    year: int,
    month: int | None = None,
    period_range: tuple[int, int] | None = None,
) -> Cashflow:
    """Отдельный расчёт денежного потока; для набора расчётов используйте общий контекст."""
    return cashflow_from_context(
        build_calculation_context(connection, year=year), month=month, period_range=period_range
    )
