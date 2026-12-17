"""Сводка финансов, NULL-семантика и правило гранулярности плана."""

from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations.context import build_calculation_context
from app.services.calculations.finance import (
    calculate_finance_summary,
    finance_summary_from_context,
)
from app.services.calculations.plan_fact import calculate_plan_fact
from app.services.calculations.plan_rules import PLAN_LEVEL_CATEGORY, PLAN_LEVEL_GROUP
from tests.integration.calc_fixtures import (
    NO_DATA,
    add_finance_fact,
    add_plan,
    create_plan_version,
    period_of,
)

YEAR = 2026
JANUARY = period_of(YEAR, 1)


# --- C. Финансы ------------------------------------------------------------------


def test_five_groups_totals_and_net(conn: Connection) -> None:
    add_finance_fact(
        conn,
        {
            JANUARY: {
                "ADV_SMR": 1000,
                "SALARY": 300,
                "CATERING": 100,
                "FUEL": 50,
                "VAT": 25,
            }
        },
    )
    summary = calculate_finance_summary(conn, year=YEAR, month=1)

    assert {group.code for group in summary.groups} == {
        "INCOME",
        "PAYROLL",
        "PERSONNEL",
        "PROJECT",
        "OTHER",
    }
    assert summary.total_income.fact == Decimal("1000.00")
    assert summary.total_expenses.fact == Decimal("475.00")
    assert summary.net_cashflow.fact == Decimal("525.00")


def test_variance_and_progress(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(conn, version, {JANUARY: [("PAYROLL", "SALARY", 200)]})
    add_finance_fact(conn, {JANUARY: {"SALARY": 250}})

    payroll = calculate_finance_summary(conn, year=YEAR, month=1).group("PAYROLL")

    assert payroll is not None
    assert payroll.metrics.variance_amount == Decimal("50.00")
    assert payroll.metrics.variance_pct == Decimal("25.00")
    assert payroll.metrics.progress_pct == Decimal("125.00")


def test_missing_plan_gives_null_metrics(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"SALARY": 250}})

    payroll = calculate_finance_summary(conn, year=YEAR, month=1).group("PAYROLL")

    assert payroll is not None
    assert payroll.metrics.fact == Decimal("250.00")
    assert payroll.metrics.plan is None
    assert payroll.metrics.variance_amount is None
    assert payroll.metrics.variance_pct is None
    assert payroll.metrics.progress_pct is None


def test_zero_plan_does_not_divide(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(conn, version, {JANUARY: [("PAYROLL", "SALARY", 0)]})
    add_finance_fact(conn, {JANUARY: {"SALARY": 250}})

    payroll = calculate_finance_summary(conn, year=YEAR, month=1).group("PAYROLL")

    assert payroll is not None
    assert payroll.metrics.plan == Decimal("0.00")
    assert payroll.metrics.variance_amount == Decimal("250.00")
    assert payroll.metrics.progress_pct is None, "деление на ноль недопустимо"
    assert payroll.metrics.variance_pct is None


def test_missing_fact_is_null_not_zero(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(conn, version, {period_of(YEAR, 10): [("PAYROLL", "SALARY", 500)]})

    summary = calculate_finance_summary(conn, year=YEAR, month=10)
    payroll = summary.group("PAYROLL")

    assert summary.metadata.period_status == NO_DATA
    assert payroll is not None
    assert payroll.metrics.fact is None
    assert payroll.metrics.plan == Decimal("500.00")
    assert payroll.metrics.progress_pct is None


def test_group_without_rows_in_closed_period_is_zero(conn: Connection) -> None:
    """У периода данные есть, движения по группе не было — это ноль, а не «нет данных»."""
    add_finance_fact(conn, {JANUARY: {"SALARY": 100}})

    income = calculate_finance_summary(conn, year=YEAR, month=1).group("INCOME")

    assert income is not None
    assert income.metrics.fact == Decimal("0.00")


# --- D. Гранулярность плана ------------------------------------------------------


def test_group_level_plan_only(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(conn, version, {JANUARY: [("INCOME", None, 900)]})
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 100}})

    breakdown = calculate_plan_fact(conn, year=YEAR, month=1)
    income = next(group for group in breakdown.groups if group.code == "INCOME")

    assert income.metrics.plan == Decimal("900.00")
    assert income.plan_level == PLAN_LEVEL_GROUP
    # План уровня группы по категориям не размазывается.
    assert all(category.metrics.plan is None for category in income.categories)


def test_category_level_plan_only(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(
        conn,
        version,
        {JANUARY: [("PAYROLL", "SALARY", 200), ("PAYROLL", "SOCIAL_INS", 60)]},
    )
    add_finance_fact(conn, {JANUARY: {"SALARY": 150}})

    breakdown = calculate_plan_fact(conn, year=YEAR, month=1)
    payroll = next(group for group in breakdown.groups if group.code == "PAYROLL")

    assert payroll.metrics.plan == Decimal("260.00")
    assert payroll.plan_level == PLAN_LEVEL_CATEGORY
    salary = next(item for item in payroll.categories if item.code == "SALARY")
    assert salary.metrics.plan == Decimal("200.00")


def test_group_and_category_plans_are_not_double_counted(conn: Connection) -> None:
    """Прямой план группы выигрывает; складывать его с категориями нельзя."""
    version = create_plan_version(conn, YEAR)
    add_plan(
        conn,
        version,
        {
            JANUARY: [
                ("PAYROLL", None, 500),
                ("PAYROLL", "SALARY", 200),
                ("PAYROLL", "SOCIAL_INS", 60),
            ]
        },
    )
    add_finance_fact(conn, {JANUARY: {"SALARY": 150}})

    summary = calculate_finance_summary(conn, year=YEAR, month=1)
    payroll = summary.group("PAYROLL")

    assert payroll is not None
    assert payroll.metrics.plan == Decimal("500.00"), "должен победить план уровня группы"
    assert payroll.metrics.plan != Decimal("760.00")


def test_plan_level_is_resolved_per_period(conn: Connection) -> None:
    """В январе план задан по группе, в феврале — по категориям; сумма без двойного счёта."""
    version = create_plan_version(conn, YEAR)
    february = period_of(YEAR, 2)
    add_plan(
        conn,
        version,
        {
            JANUARY: [("PAYROLL", None, 500), ("PAYROLL", "SALARY", 999)],
            february: [("PAYROLL", "SALARY", 200), ("PAYROLL", "SOCIAL_INS", 60)],
        },
    )
    add_finance_fact(conn, {JANUARY: {"SALARY": 1}, february: {"SALARY": 1}})

    payroll = calculate_finance_summary(conn, year=YEAR).group("PAYROLL")

    assert payroll is not None
    assert payroll.metrics.plan == Decimal("760.00")


def test_categories_keep_reference_order(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"SALARY": 1}})

    breakdown = calculate_plan_fact(conn, year=YEAR, month=1)
    payroll = next(group for group in breakdown.groups if group.code == "PAYROLL")
    orders = [category.sort_order for category in payroll.categories]

    assert orders == sorted(orders)


# --- C2. Доля расходной группы в итоге расходов (D157) ----------------------------


def test_expense_group_share_is_percent_of_total_expenses(conn: Connection) -> None:
    add_finance_fact(
        conn,
        {JANUARY: {"ADV_SMR": 1000, "SALARY": 300, "CATERING": 100, "FUEL": 75, "VAT": 25}},
    )
    summary = calculate_finance_summary(conn, year=YEAR, month=1)
    shares = {group.code: group.share_pct for group in summary.groups}

    assert summary.total_expenses.fact == Decimal("500.00")
    assert shares["PAYROLL"] == Decimal("60.00")
    assert shares["PERSONNEL"] == Decimal("20.00")
    assert shares["PROJECT"] == Decimal("15.00")
    assert shares["OTHER"] == Decimal("5.00")
    # Доход отдельным показателем на Dashboard не выводится: доли от расходов у него нет.
    assert shares["INCOME"] is None


def test_shares_sum_to_hundred_over_several_months(conn: Connection) -> None:
    """Сначала точная сумма за период, потом процент: месячные проценты не усредняются."""
    february = period_of(YEAR, 2)
    add_finance_fact(
        conn,
        {
            JANUARY: {"SALARY": 900, "CATERING": 100},
            february: {"SALARY": 100, "CATERING": 900},
        },
    )
    summary = finance_summary_from_context(
        build_calculation_context(conn, year=YEAR), period_range=(1, 2)
    )
    shares = {group.code: group.share_pct for group in summary.groups if group.share_pct}

    # Усреднение месячных долей дало бы те же 50 %, а вот при разных итогах месяцев — нет:
    # проверяется именно порядок «сумма → процент».
    assert shares["PAYROLL"] == Decimal("50.00")
    assert shares["PERSONNEL"] == Decimal("50.00")
    assert sum(shares.values()) == Decimal("100.00")


def test_share_of_month_with_unequal_totals_is_not_average_of_months(conn: Connection) -> None:
    february = period_of(YEAR, 2)
    add_finance_fact(
        conn,
        {
            JANUARY: {"SALARY": 100, "CATERING": 100},
            february: {"SALARY": 800, "CATERING": 0},
        },
    )
    summary = finance_summary_from_context(
        build_calculation_context(conn, year=YEAR), period_range=(1, 2)
    )
    payroll = summary.group("PAYROLL")

    assert payroll is not None
    # Среднее месячных долей — (50 % + 100 %) / 2 = 75 %; доля периода — 900 / 1000 = 90 %.
    assert payroll.share_pct == Decimal("90.00")


def test_no_expenses_leaves_share_undefined_not_zero(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 1000}})
    summary = calculate_finance_summary(conn, year=YEAR, month=1)
    payroll = summary.group("PAYROLL")

    assert summary.total_expenses.fact == Decimal("0.00")
    assert payroll is not None
    assert payroll.metrics.fact == Decimal("0.00")
    assert payroll.share_pct is None, "делить на нулевой итог нельзя, ноль долей не бывает"


def test_period_without_fact_has_no_shares(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(conn, version, {period_of(YEAR, 10): [("PAYROLL", "SALARY", 500)]})

    summary = calculate_finance_summary(conn, year=YEAR, month=10)

    assert summary.metadata.period_status == NO_DATA
    assert all(group.share_pct is None for group in summary.groups)
