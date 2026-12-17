"""Аналитический режим RANGE: произвольный диапазон месяцев одного года (D140).

Диапазон — явный выбор пользователя, а не накопленный итог: цепочка `CLOSED` от января (D46)
к нему не применяется, но и не ломается — блок YTD внутри ответа считается по прежним правилам.
"""

from decimal import Decimal

import pytest
from sqlalchemy import Connection

from app.services.calculations.cashflow import cashflow_from_context
from app.services.calculations.comparison import REASON_RANGE
from app.services.calculations.context import build_calculation_context
from app.services.calculations.dashboard import dashboard_from_context
from app.services.calculations.export import export_totals
from app.services.calculations.finance import finance_summary_from_context
from app.services.calculations.headcount import headcount_from_context
from app.services.calculations.period_context import (
    MODE_MONTH,
    MODE_QUARTER,
    MODE_RANGE,
    MODE_YTD,
    period_context_from_statuses,
)
from app.services.calculations.structures import structures_from_context
from app.services.calculations.top_expenses import top_expenses_from_context
from tests.integration.calc_fixtures import (
    CLOSED,
    NO_DATA,
    OPEN,
    add_finance_fact,
    add_headcount,
    add_opening_balance,
    add_plan,
    create_plan_version,
    period_of,
    set_status,
)

YEAR = 2026


def months(*numbers: int) -> tuple[int, ...]:
    return tuple(period_of(YEAR, number) for number in numbers)


def fact_year(conn: Connection, amount_by_month: dict[int, float], **kwargs) -> int:
    """Факт топлива по месяцам: `{номер месяца: сумма}`."""
    return add_finance_fact(
        conn,
        {period_of(YEAR, month): {"FUEL": amount} for month, amount in amount_by_month.items()},
        **kwargs,
    )


def context(conn: Connection):
    return build_calculation_context(conn, year=YEAR)


# --- состав периодов ----------------------------------------------------------------------------


def test_range_mode_and_periods(conn: Connection) -> None:
    fact_year(conn, {month: 10 for month in range(1, 13)})
    period = context(conn).period_context(period_range=(4, 7))

    assert period.mode == MODE_RANGE
    assert period.is_range is True
    assert period.is_ytd is False
    assert period.requested_periods == months(4, 5, 6, 7)
    assert period.fact_periods == months(4, 5, 6, 7)
    assert period.plan_periods == months(4, 5, 6, 7)


def test_single_month_range_matches_month_mode(conn: Connection) -> None:
    fact_year(conn, {3: 15, 4: 25})
    ready = context(conn)

    ranged = finance_summary_from_context(ready, period_range=(3, 3))
    single = finance_summary_from_context(ready, month=3)

    assert ranged.total_expenses.fact == single.total_expenses.fact == Decimal("15.00")
    assert ranged.metadata.mode == MODE_RANGE
    assert single.metadata.mode == MODE_MONTH


def test_range_matches_quarter_for_the_same_months(conn: Connection) -> None:
    fact_year(conn, {4: 10, 5: 20, 6: 30, 7: 40})
    ready = context(conn)

    ranged = finance_summary_from_context(ready, period_range=(4, 6))
    quarter = finance_summary_from_context(ready, quarter=2)

    assert ranged.total_expenses.fact == quarter.total_expenses.fact == Decimal("60.00")
    assert quarter.metadata.mode == MODE_QUARTER


def test_full_year_range_sums_every_month_unlike_ytd(conn: Connection) -> None:
    """Год диапазоном — сумма всех месяцев, даже если цепочка YTD обрывается (D46 не трогаем)."""
    fact_year(
        conn,
        {month: 10 for month in range(1, 13)},
        statuses={period_of(YEAR, 3): OPEN},
    )
    ready = context(conn)

    ranged = finance_summary_from_context(ready, period_range=(1, 12))
    ytd = finance_summary_from_context(ready)

    assert ranged.total_expenses.fact == Decimal("120.00")
    # YTD остаётся непрерывной цепочкой CLOSED от января: январь и февраль.
    assert ytd.metadata.mode == MODE_YTD
    assert ytd.total_expenses.fact == Decimal("20.00")
    assert ready.period_context().closed_periods_ytd == months(1, 2)


def test_ytd_block_inside_range_request_still_follows_d46(conn: Connection) -> None:
    fact_year(conn, {month: 10 for month in range(1, 13)}, statuses={period_of(YEAR, 3): OPEN})

    result = dashboard_from_context(context(conn), period_range=(4, 7))

    assert result.finance.total_expenses.fact == Decimal("40.00")
    assert result.ytd is not None
    assert result.ytd.periods == months(1, 2)


# --- версии данных ------------------------------------------------------------------------------


def test_range_collects_mixed_active_versions(conn: Connection) -> None:
    """Апрель за одной версией, май–июль за другой: диапазон собирает смесь по указателям."""
    first = fact_year(conn, {4: 1, 5: 1, 6: 1, 7: 1})
    second = fact_year(conn, {4: 100, 5: 100, 6: 100, 7: 100}, activate_periods=months(5, 6, 7))
    assert first != second

    summary = finance_summary_from_context(context(conn), period_range=(4, 7))

    assert summary.total_expenses.fact == Decimal("301.00")


# --- NULL и отсутствующие данные ----------------------------------------------------------------


def test_month_without_fact_is_not_zero(conn: Connection) -> None:
    fact_year(conn, {4: 10, 6: 30})
    set_status(conn, "FIN_FACT", period_of(YEAR, 5), NO_DATA)
    ready = context(conn)

    period = ready.period_context(period_range=(4, 6))
    summary = finance_summary_from_context(ready, period_range=(4, 6))

    # Май в факт не входит и нулём не становится; план по нему всё равно берётся.
    assert period.fact_periods == months(4, 6)
    assert period.plan_periods == months(4, 5, 6)
    assert summary.total_expenses.fact == Decimal("40.00")


def test_range_without_any_fact_returns_null(conn: Connection) -> None:
    fact_year(conn, {1: 10})
    ready = context(conn)

    period = ready.period_context(period_range=(6, 8))
    summary = finance_summary_from_context(ready, period_range=(6, 8))

    assert period.has_fact is False
    assert summary.total_expenses.fact is None
    assert summary.total_expenses.variance_amount is None


def test_range_without_plan_keeps_null_variance(conn: Connection) -> None:
    fact_year(conn, {4: 10, 5: 20})

    summary = finance_summary_from_context(context(conn), period_range=(4, 5))

    assert summary.total_expenses.fact == Decimal("30.00")
    assert summary.total_expenses.plan is None
    assert summary.total_expenses.variance_amount is None
    assert summary.total_expenses.variance_pct is None


# --- план и отклонение (D59) --------------------------------------------------------------------


def test_plan_and_variance_are_computed_after_aggregation(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    fact_year(conn, {4: 120, 5: 80})
    add_plan(
        conn,
        version,
        {
            period_of(YEAR, 4): [("PROJECT", None, 100)],
            period_of(YEAR, 5): [("PROJECT", None, 100)],
        },
    )

    summary = finance_summary_from_context(context(conn), period_range=(4, 5))

    # Суммы складываются, и только потом считается отклонение: 200 факта против 200 плана.
    assert summary.total_expenses.fact == Decimal("200.00")
    assert summary.total_expenses.plan == Decimal("200.00")
    assert summary.total_expenses.variance_amount == Decimal("0.00")
    assert summary.total_expenses.variance_pct == Decimal("0.00")


def test_zero_plan_keeps_percent_not_meaningful(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    fact_year(conn, {4: 50})
    add_plan(conn, version, {period_of(YEAR, 4): [("PROJECT", None, 0)]})

    summary = finance_summary_from_context(context(conn), period_range=(4, 4))

    assert summary.total_expenses.plan == Decimal("0.00")
    assert summary.total_expenses.variance_amount == Decimal("50.00")
    # D59: процент от нулевой базы не рассчитывается, а сумма отклонения показывается.
    assert summary.total_expenses.variance_pct is None


# --- структуры, топ расходов --------------------------------------------------------------------


def test_structure_and_top_expenses_use_selected_periods(conn: Connection) -> None:
    add_finance_fact(
        conn,
        {
            period_of(YEAR, 4): {"FUEL": 10, "SALARY": 30},
            period_of(YEAR, 5): {"FUEL": 20, "SALARY": 10},
            period_of(YEAR, 9): {"FUEL": 999, "SALARY": 999},
        },
    )
    ready = context(conn)

    structures = structures_from_context(ready, period_range=(4, 5))
    top = top_expenses_from_context(ready, period_range=(4, 5), limit=5)

    expenses = structures["EXPENSES"]
    assert expenses.total == Decimal("70.00")
    by_category = {item.category_code: item.amount for item in top.items}
    assert by_category["SALARY"] == Decimal("40.00")
    assert all(item.amount < Decimal("999") for item in top.items)


# --- денежный поток -----------------------------------------------------------------------------


def test_cashflow_shows_only_selected_months_with_carried_balance(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(
        conn,
        {
            period_of(YEAR, 1): {"ADV_SMR": 100},
            period_of(YEAR, 2): {"ADV_SMR": 200},
            period_of(YEAR, 3): {"ADV_SMR": 300},
            period_of(YEAR, 4): {"ADV_SMR": 400},
        },
    )

    cashflow = cashflow_from_context(context(conn), period_range=(3, 4))

    assert [item.period_id for item in cashflow.periods] == list(months(3, 4))
    # Остаток на начало марта — это остаток на конец февраля: 1000 + 100 + 200.
    assert cashflow.opening_balance == Decimal("1300.00")
    assert cashflow.periods[0].closing_balance == Decimal("1600.00")
    assert cashflow.closing_balance == Decimal("2000.00")


def test_cashflow_range_without_chain_has_no_balance(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(conn, {period_of(YEAR, 4): {"ADV_SMR": 400}})

    cashflow = cashflow_from_context(context(conn), period_range=(4, 4))

    # Январь–март без факта: цепочка остатка не дошла до апреля (D58).
    assert cashflow.periods == ()
    assert cashflow.opening_balance is None


# --- численность --------------------------------------------------------------------------------


def test_headcount_average_over_selected_months_only(conn: Connection) -> None:
    add_headcount(
        conn,
        "FACT",
        {
            period_of(YEAR, 4): {"WORKERS": 100},
            period_of(YEAR, 5): {"WORKERS": None},
            period_of(YEAR, 6): {"WORKERS": 110},
            period_of(YEAR, 7): {"WORKERS": 120},
            period_of(YEAR, 9): {"WORKERS": 999},
        },
    )

    headcount = headcount_from_context(context(conn), period_range=(4, 7))

    assert [item.period_id for item in headcount.periods] == list(months(4, 5, 6, 7))
    assert headcount.average_periods == months(4, 5, 6, 7)
    # Месяц без значения в знаменатель не входит: (100 + 110 + 120) / 3.
    assert headcount.average_actual["WORKERS"] == Decimal("110.00")


# --- метаданные, сравнение, выгрузка ------------------------------------------------------------


def test_metadata_reports_selected_periods_and_statuses(conn: Connection) -> None:
    fact_year(conn, {4: 10, 5: 20, 6: 30}, statuses={period_of(YEAR, 6): OPEN})

    result = dashboard_from_context(context(conn), period_range=(4, 6))
    meta = result.finance.metadata

    assert meta.mode == MODE_RANGE
    assert meta.periods == months(4, 5, 6)
    assert dict(meta.period_statuses) == {
        period_of(YEAR, 4): CLOSED,
        period_of(YEAR, 5): CLOSED,
        period_of(YEAR, 6): OPEN,
    }
    # Открытый месяц внутри диапазона делает срез предварительным.
    assert meta.preliminary is True


def test_comparison_is_not_invented_for_range(conn: Connection) -> None:
    fact_year(conn, {3: 10, 4: 20, 5: 30})

    result = dashboard_from_context(context(conn), period_range=(4, 5))

    assert result.comparison is not None
    assert result.comparison.available is False
    assert result.comparison.reason == REASON_RANGE


def test_export_totals_match_dashboard(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    fact_year(conn, {4: 40, 5: 50})
    add_plan(
        conn,
        version,
        {period_of(YEAR, 4): [("PROJECT", None, 30)], period_of(YEAR, 5): [("PROJECT", None, 30)]},
    )

    result = dashboard_from_context(context(conn), period_range=(4, 5))
    totals = export_totals(result)

    assert totals["expenses_fact"] == result.finance.total_expenses.fact == Decimal("90.00")
    assert totals["income_fact"] == result.finance.total_income.fact
    assert totals["net_fact"] == result.finance.net_cashflow.fact
    # План в файл попадает из того же расчёта: отдельной математики у выгрузки нет.
    assert result.finance.total_expenses.plan == Decimal("60.00")


# --- ошибки -------------------------------------------------------------------------------------


def test_range_conflicts_with_month_and_quarter(conn: Connection) -> None:
    statuses = {period_of(YEAR, month): CLOSED for month in range(1, 13)}

    with pytest.raises(ValueError, match="взаимоисключающие"):
        period_context_from_statuses(year=YEAR, statuses=statuses, month=4, period_range=(4, 7))
    with pytest.raises(ValueError, match="взаимоисключающие"):
        period_context_from_statuses(year=YEAR, statuses=statuses, quarter=2, period_range=(4, 7))
    with pytest.raises(ValueError, match="начало диапазона позже конца"):
        period_context_from_statuses(year=YEAR, statuses=statuses, period_range=(7, 4))
