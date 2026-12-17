"""Аналитика Modern BI на каноническом синтетическом годе.

Ожидаемые значения выведены из того же независимого оракула, что и остальные расчёты:
январь 1000/650, февраль 1000/520, март 500/730 (все CLOSED), апрель 100/310 (OPEN),
май–декабрь — NO_DATA с планом 1000/300.

Проверяются именно правила, а не «оно что-то посчитало»: отсутствие сопоставимого периода,
`NULL` вместо нуля, предварительность открытого месяца, сходимость разложения и то, что
фильтр сужает выборку, ничего не досчитывая.
"""

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection

from app.services.calculations.comparison import (
    REASON_NO_CURRENT_FACT,
    REASON_NO_PREVIOUS,
    REASON_YTD,
    ComparisonBase,
    comparison_from_context,
)
from app.services.calculations.context import build_calculation_context
from app.services.calculations.dashboard import dashboard_from_context
from app.services.calculations.details import details_from_context
from app.services.calculations.drivers import comparison_drivers, variance_drivers
from app.services.calculations.errors import DimensionNotAvailableError
from app.services.calculations.selection import build_selection
from tests.integration import synthetic_year_oracle as oracle
from tests.integration.synthetic_year import SyntheticYear

YEAR = oracle.YEAR

pytestmark = pytest.mark.usefixtures("synthetic_year")


def context(conn: Connection) -> Any:
    return build_calculation_context(conn, year=YEAR)


def money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


# --- сравнение периодов ---------------------------------------------------------------------


def test_month_is_compared_with_the_previous_month(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=2)

    assert result.available is True
    assert result.current.period_id == 202502
    assert result.previous is not None and result.previous.period_id == 202501
    values = {item.key: item for item in result.totals}
    assert (money(values["income"].delta), values["income"].delta_pct) == ("0.00", Decimal("0.00"))
    assert values["income"].direction == "FLAT"
    assert (money(values["expenses"].delta), values["expenses"].delta_pct) == (
        "-130.00",
        Decimal("-20.00"),
    )
    assert values["expenses"].direction == "DOWN"
    # Денежный результат: 480 против 350 → +130, 37.14 %.
    assert (money(values["net_cashflow"].delta), values["net_cashflow"].delta_pct) == (
        "130.00",
        Decimal("37.14"),
    )


def test_january_has_no_comparable_previous_month(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=1)

    assert (result.available, result.reason) == (False, REASON_NO_PREVIOUS)
    assert result.previous is None
    assert result.totals == ()


def test_open_month_is_compared_but_marked_preliminary(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=4)

    assert result.available is True
    assert result.current.preliminary is True
    assert result.previous is not None
    assert (result.previous.period_id, result.previous.preliminary) == (202503, False)
    expenses = next(item for item in result.totals if item.key == "expenses")
    assert (money(expenses.delta), expenses.delta_pct) == ("-420.00", Decimal("-57.53"))


def test_month_without_fact_is_not_compared_with_zero(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=5)

    assert (result.available, result.reason) == (False, REASON_NO_CURRENT_FACT)
    assert result.totals == ()


def test_ytd_has_no_comparable_period(conn: Connection) -> None:
    result = comparison_from_context(context(conn))

    assert (result.available, result.reason) == (False, REASON_YTD)


# --- квартал ---------------------------------------------------------------------------------


def test_closed_quarter_sums_only_its_months(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), quarter=1)

    totals = result.finance
    assert money(totals.total_income.fact) == "2500.00"
    assert money(totals.total_expenses.fact) == "1900.00"
    # План квартала — по всем трём месяцам: 1200 + 900 + 600 и 780 + 700 + 940.
    assert money(totals.total_income.plan) == "2700.00"
    assert money(totals.total_expenses.plan) == "2420.00"
    assert result.period is not None
    assert result.period.mode == "QUARTER"
    assert result.period.preliminary is False


def test_quarter_with_open_month_is_preliminary_and_skips_no_data(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), quarter=2)

    assert result.period is not None and result.period.preliminary is True
    # Факт есть только у апреля: май и июнь NO_DATA и нулями не становятся.
    assert money(result.finance.total_income.fact) == "100.00"
    assert money(result.finance.total_expenses.fact) == "310.00"
    # План квартала считается по всем трём месяцам: 100 + 1000 + 1000 и 510 + 300 + 300.
    assert money(result.finance.total_income.plan) == "2100.00"
    assert money(result.finance.total_expenses.plan) == "1110.00"


def test_quarter_without_fact_keeps_null_and_shows_plan(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), quarter=3)

    assert result.period is not None and result.period.has_fact is False
    assert result.finance.total_income.fact is None
    assert result.finance.total_expenses.fact is None
    assert money(result.finance.total_income.plan) == "3000.00"
    assert money(result.finance.total_expenses.plan) == "900.00"


def test_quarter_is_compared_with_the_previous_quarter(conn: Connection) -> None:
    result = comparison_from_context(context(conn), quarter=2)

    assert result.available is True
    assert result.previous is not None and result.previous.quarter == 1
    expenses = next(item for item in result.totals if item.key == "expenses")
    # 310 против 1900 → −1590, −83.68 %.
    assert (money(expenses.delta), expenses.delta_pct) == ("-1590.00", Decimal("-83.68"))


# --- накопительный итог ------------------------------------------------------------------------


def test_cumulative_fact_stops_at_the_first_month_without_data(conn: Connection) -> None:
    dynamics = dashboard_from_context(context(conn)).dynamics

    income = [money(item.income_fact_cumulative) for item in dynamics.periods]
    expenses = [money(item.expenses_fact_cumulative) for item in dynamics.periods]

    assert income[:4] == ["1000.00", "2000.00", "2500.00", "2600.00"]
    assert expenses[:4] == ["650.00", "1170.00", "1900.00", "2210.00"]
    # Май — NO_DATA: накопление обрывается и не перепрыгивает через пропуск.
    assert income[4:] == [None] * 8
    assert expenses[4:] == [None] * 8


def test_cumulative_plan_covers_the_whole_year(conn: Connection) -> None:
    dynamics = dashboard_from_context(context(conn)).dynamics

    plan = [money(item.income_plan_cumulative) for item in dynamics.periods]

    assert plan[:5] == ["1200.00", "2100.00", "2700.00", "2800.00", "3800.00"]
    assert plan[-1] == oracle.FULL_YEAR_PLAN["INCOME"]


# --- драйверы ------------------------------------------------------------------------------------


def test_variance_drivers_add_up_to_the_total_variance(conn: Connection) -> None:
    ctx = context(conn)
    period = ctx.period_context()
    selection = build_selection(groups=ctx.groups, categories=ctx.categories)

    drivers = variance_drivers(ctx, period, selection)

    # Сумма отклонений групп YTD: −200 − 70 − 220 − 250 + 20.
    assert money(drivers.total) == "-720.00"
    assert drivers.attributed is not None and drivers.unattributed is not None
    assert drivers.attributed + drivers.unattributed == drivers.total
    # Доходы разложены на уровне группы: плана категорий у них нет и придумывать его нельзя.
    income = next(item for item in drivers.items if item.group_code == "INCOME")
    assert (income.level, income.category_code) == ("GROUP", None)
    payroll = [item.category_code for item in drivers.items if item.group_code == "PAYROLL"]
    assert sorted(payroll) == ["SALARY", "SOCIAL_INS"]


def test_variance_drivers_are_sorted_by_absolute_contribution(conn: Connection) -> None:
    ctx = context(conn)
    drivers = variance_drivers(
        ctx, ctx.period_context(), build_selection(groups=ctx.groups, categories=ctx.categories)
    )

    contributions = [abs(item.contribution) for item in drivers.items]
    assert contributions == sorted(contributions, reverse=True)


def test_comparison_drivers_decompose_the_change_completely(conn: Connection) -> None:
    ctx = context(conn)
    period = ctx.period_context(2)
    previous = ctx.period_context(1)
    selection = build_selection(groups=ctx.groups, categories=ctx.categories)

    drivers = comparison_drivers(ctx, period, ComparisonBase(ctx, previous), selection)

    assert drivers.available is True
    # Доходы не изменились, расходы −130: суммарное изменение факта −130.
    assert money(drivers.total) == "-130.00"
    assert money(drivers.unattributed) == "0.00"
    assert sum((item.contribution for item in drivers.items), Decimal(0)) == drivers.total


def test_drivers_are_unavailable_without_fact(conn: Connection) -> None:
    ctx = context(conn)
    selection = build_selection(groups=ctx.groups, categories=ctx.categories)

    drivers = variance_drivers(ctx, ctx.period_context(5), selection)

    assert (drivers.available, drivers.reason) == (False, "NO_FACT_IN_PERIOD")
    assert drivers.items == ()


# --- фильтры -------------------------------------------------------------------------------------


def test_group_filter_narrows_every_financial_block(conn: Connection) -> None:
    ctx = context(conn)
    selection = build_selection(groups=ctx.groups, categories=ctx.categories, group_code="PAYROLL")

    result = dashboard_from_context(ctx, selection=selection)

    assert [group.code for group in result.finance.groups] == ["PAYROLL"]
    assert money(result.finance.total_expenses.fact) == oracle.YTD_GROUPS["PAYROLL"][0]
    # В выборке нет доходных групп: итог доходов отсутствует, а не равен нулю.
    assert result.finance.total_income.fact is None
    assert [group.code for group in result.plan_fact.groups] == ["PAYROLL"]
    assert result.filters == {"group": "PAYROLL", "category": None}
    assert result.drivers is not None
    assert money(result.drivers.variance.total) == oracle.YTD_GROUPS["PAYROLL"][2]


def test_category_filter_keeps_only_that_category(conn: Connection) -> None:
    ctx = context(conn)
    selection = build_selection(
        groups=ctx.groups, categories=ctx.categories, category_code="SALARY"
    )

    result = dashboard_from_context(ctx, selection=selection)

    group = result.plan_fact.groups[0]
    assert [category.code for category in group.categories] == ["SALARY"]
    assert money(group.metrics.fact) == oracle.CATEGORIES_YTD["PAYROLL"]["SALARY"][0]
    assert result.filters == {"group": "PAYROLL", "category": "SALARY"}


def test_cashflow_and_headcount_ignore_the_filter(conn: Connection) -> None:
    ctx = context(conn)
    selection = build_selection(groups=ctx.groups, categories=ctx.categories, group_code="PAYROLL")

    filtered = dashboard_from_context(ctx, selection=selection)
    whole = dashboard_from_context(ctx)

    # Остаток и штат относятся к организации целиком: фильтр по статье их не меняет.
    assert filtered.cashflow.periods == whole.cashflow.periods
    assert filtered.headcount.periods == whole.headcount.periods


def test_unknown_filter_value_is_rejected(conn: Connection) -> None:
    ctx = context(conn)

    with pytest.raises(DimensionNotAvailableError):
        build_selection(groups=ctx.groups, categories=ctx.categories, group_code="NO_SUCH_GROUP")


# --- качество данных и утверждения ----------------------------------------------------------------


def test_data_quality_reports_snapshot_origin(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    result = dashboard_from_context(context(conn), month=2)

    quality = result.data_quality
    assert quality is not None
    assert quality.plan_version_code == oracle.PLAN_VERSION_CODE
    assert quality.opening_balance_confirmed is False
    datasets = {item.dataset_type: item for item in quality.datasets}
    assert "FIN_FACT" in datasets
    assert datasets["FIN_FACT"].active_periods >= 3
    assert len(quality.period_statuses) == 12
    assert dict(quality.period_statuses)[202504] == "OPEN"


def test_insights_and_alerts_state_only_confirmed_facts(conn: Connection) -> None:
    open_month = dashboard_from_context(context(conn), month=4)
    empty_month = dashboard_from_context(context(conn), month=5)

    open_codes = [item.code for item in open_month.insights]
    empty_codes = [item.code for item in empty_month.insights]

    assert "PERIOD_PRELIMINARY" in open_codes
    assert "PERIOD_NO_FACT" in empty_codes
    assert "PERIOD_PRELIMINARY" not in empty_codes
    assert all(item.severity in ("INFO", "ATTENTION") for item in open_month.alerts)
    # Утверждения не содержат готового текста: только код и машинные значения.
    assert all(not hasattr(item, "text") for item in open_month.insights)


# --- детализация ---------------------------------------------------------------------------


def test_details_rows_sum_to_the_category_fact(conn: Connection) -> None:
    ctx = context(conn)
    selection = build_selection(
        groups=ctx.groups, categories=ctx.categories, category_code="SALARY"
    )

    details = details_from_context(ctx, month=2, selection=selection, limit=500)
    plan_fact = dashboard_from_context(ctx, month=2, selection=selection).plan_fact

    category = plan_fact.groups[0].categories[0]
    assert details.total_rows == len(details.rows)
    assert sum((row.amount for row in details.rows), Decimal(0)) == category.metrics.fact
    assert all(row.category_code == "SALARY" for row in details.rows)


def test_details_are_empty_for_a_period_without_fact(conn: Connection) -> None:
    details = details_from_context(context(conn), month=5)

    assert (details.total_rows, details.rows) == (0, ())


def test_details_paginate_in_a_stable_order(conn: Connection) -> None:
    ctx = context(conn)

    first = details_from_context(ctx, limit=2, offset=0)
    second = details_from_context(ctx, limit=2, offset=2)
    whole = details_from_context(ctx, limit=500)

    assert first.total_rows == whole.total_rows
    assert [row.period_id for row in whole.rows][:4] == [
        *[row.period_id for row in first.rows],
        *[row.period_id for row in second.rows],
    ]
    assert len(first.rows) == 2


def test_details_reject_impossible_page_size(conn: Connection) -> None:
    with pytest.raises(ValueError):
        details_from_context(context(conn), limit=0)


# --- накопленный итог года для месяца и квартала (D46) ---------------------------------------
# Синтетический год: январь–март CLOSED, апрель OPEN, май–декабрь NO_DATA.
# Цепочка CLOSED от января: январь, февраль, март.


def ytd_of(conn: Connection, **kwargs: Any) -> Any:
    result = dashboard_from_context(context(conn), **kwargs)
    assert result.ytd is not None
    return result


def test_closed_month_ytd_runs_through_the_selected_month(conn: Connection) -> None:
    result = ytd_of(conn, month=2)

    assert result.ytd.periods == (202501, 202502)
    # Январь + февраль: доходы 1000 + 1000, расходы 650 + 520; план 1200 + 900 и 780 + 700.
    assert money(result.ytd.total_income.fact) == "2000.00"
    assert money(result.ytd.total_expenses.fact) == "1170.00"
    assert money(result.ytd.total_income.plan) == "2100.00"
    assert money(result.ytd.total_expenses.plan) == "1480.00"
    # Выбранный месяц — отдельно: только февраль.
    assert money(result.finance.total_expenses.fact) == "520.00"


def test_open_month_ytd_stops_at_the_previous_closed_month(conn: Connection) -> None:
    result = ytd_of(conn, month=4)

    assert result.period is not None and result.period.preliminary is True
    # Апрель OPEN: его факт показан отдельно, но в накопленный итог не входит.
    assert money(result.finance.total_expenses.fact) == "310.00"
    assert result.ytd.periods == (202501, 202502, 202503)
    assert money(result.ytd.total_income.fact) == oracle.YTD_TOTALS["income"][0]
    assert money(result.ytd.total_expenses.fact) == oracle.YTD_TOTALS["expenses"][0]
    assert money(result.ytd.total_expenses.plan) == oracle.YTD_TOTALS["expenses"][1]


def test_no_data_month_keeps_null_and_the_closed_chain(conn: Connection) -> None:
    result = ytd_of(conn, month=5)

    # Факт выбранного месяца отсутствует и нулём не становится.
    assert result.finance.total_income.fact is None
    assert result.finance.total_expenses.fact is None
    # Накопленный итог — прежняя закрытая цепочка январь–март.
    assert result.ytd.periods == (202501, 202502, 202503)
    assert money(result.ytd.net_cashflow.fact) == oracle.YTD_TOTALS["net_cashflow"][0]


def test_closed_quarter_ytd_matches_the_chain(conn: Connection) -> None:
    result = ytd_of(conn, quarter=1)

    assert result.ytd.periods == (202501, 202502, 202503)
    assert money(result.ytd.total_income.fact) == "2500.00"
    assert money(result.ytd.total_income.plan) == "2700.00"


def test_quarter_with_open_month_excludes_it_from_ytd(conn: Connection) -> None:
    result = ytd_of(conn, quarter=2)

    # Выбранный квартал II предварителен и содержит апрель, итог года — только январь–март.
    assert result.period is not None and result.period.preliminary is True
    assert money(result.finance.total_expenses.fact) == "310.00"
    assert result.ytd.periods == (202501, 202502, 202503)
    assert money(result.ytd.total_expenses.fact) == "1900.00"


def test_ytd_of_the_whole_year_equals_the_ytd_mode(conn: Connection) -> None:
    result = ytd_of(conn)

    assert result.ytd.periods == (202501, 202502, 202503)
    assert result.ytd.total_income == result.finance.total_income
    assert result.ytd.total_expenses == result.finance.total_expenses
    assert result.ytd.net_cashflow == result.finance.net_cashflow


def test_ytd_keeps_plan_zero_without_percentages(conn: Connection) -> None:
    result = ytd_of(conn, month=1)

    other = next(group for group in result.ytd.groups if group.code == "OTHER")
    # Январь, OTHER: план 0 → отклонение определено, процентов нет, причина — нулевая база.
    assert (
        money(other.metrics.fact),
        money(other.metrics.plan),
        money(other.metrics.variance_amount),
        other.metrics.variance_pct,
        other.metrics.progress_pct,
        other.metrics.pct_reason,
    ) == oracle.JANUARY_OTHER


def test_ytd_follows_the_filter(conn: Connection) -> None:
    ctx = context(conn)
    selection = build_selection(groups=ctx.groups, categories=ctx.categories, group_code="PAYROLL")

    result = dashboard_from_context(ctx, month=4, selection=selection)

    assert result.ytd is not None
    assert [group.code for group in result.ytd.groups] == ["PAYROLL"]
    assert money(result.ytd.total_expenses.fact) == oracle.YTD_GROUPS["PAYROLL"][0]
    # В выборке нет доходов: итог доходов отсутствует, а не равен нулю.
    assert result.ytd.total_income.fact is None
