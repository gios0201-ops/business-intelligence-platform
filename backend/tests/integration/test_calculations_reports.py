"""Денежный поток, структуры, Top-N, динамика, численность и недоступность лимитов."""

from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations.cashflow import calculate_cashflow
from app.services.calculations.dynamics import calculate_dynamics
from app.services.calculations.headcount import calculate_headcount
from app.services.calculations.limits import calculate_limits
from app.services.calculations.structures import (
    STRUCTURE_EXPENSES,
    STRUCTURE_INCOME,
    STRUCTURE_PROJECT,
    calculate_structures,
)
from app.services.calculations.top_expenses import calculate_top_expenses
from tests.integration.calc_fixtures import (
    NO_DATA,
    OPEN,
    add_finance_fact,
    add_headcount,
    add_opening_balance,
    add_plan,
    create_plan_version,
    period_of,
)

YEAR = 2026
JANUARY = period_of(YEAR, 1)
FEBRUARY = period_of(YEAR, 2)
MARCH = period_of(YEAR, 3)


# --- E. Денежный поток -----------------------------------------------------------


def test_january_opening_comes_from_active_balance(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 500, "SALARY": 200}})

    result = calculate_cashflow(conn, year=YEAR, month=1)
    period = result.periods[0]

    assert period.opening_balance == Decimal("1000.00")
    assert period.income == Decimal("500.00")
    assert period.expenses == Decimal("200.00")
    assert period.closing_balance == Decimal("1300.00")


def test_balance_carries_month_to_month(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(
        conn,
        {
            JANUARY: {"ADV_SMR": 500, "SALARY": 200},
            FEBRUARY: {"ADV_SMR": 100, "SALARY": 400},
        },
    )

    ytd = calculate_cashflow(conn, year=YEAR)

    assert [item.period_id for item in ytd.periods] == [JANUARY, FEBRUARY]
    assert ytd.periods[1].opening_balance == Decimal("1300.00")
    assert ytd.closing_balance == Decimal("1000.00")


def test_open_month_gives_preliminary_closing(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(
        conn,
        {JANUARY: {"ADV_SMR": 500}, FEBRUARY: {"SALARY": 100}},
        statuses={FEBRUARY: OPEN},
    )

    month = calculate_cashflow(conn, year=YEAR, month=2)
    ytd = calculate_cashflow(conn, year=YEAR)

    assert month.periods[0].preliminary is True
    assert month.periods[0].closing_balance == Decimal("1400.00")
    # Открытый месяц не продолжает цепочку YTD.
    assert [item.period_id for item in ytd.periods] == [JANUARY]


def test_opening_balance_confirmation_is_exposed(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000, is_confirmed=False)
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 1}})

    result = calculate_cashflow(conn, year=YEAR, month=1)

    assert result.opening_balance_confirmed is False
    assert result.metadata.opening_balance_confirmed is False


def test_chain_breaks_on_month_without_fact(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 500}, MARCH: {"ADV_SMR": 100}})

    march = calculate_cashflow(conn, year=YEAR, month=3)

    assert march.periods == (), "февраль без факта обрывает цепочку остатка"
    assert march.opening_balance is None, "остаток на начало марта не определён (D58)"
    assert march.closing_balance is None


def test_ytd_without_closed_months_keeps_year_opening_balance(conn: Connection) -> None:
    add_opening_balance(conn, YEAR, 1000)
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 500}}, statuses={JANUARY: OPEN})

    ytd = calculate_cashflow(conn, year=YEAR)

    # Режим года: остаток на начало года определён и без закрытых месяцев.
    assert ytd.periods == ()
    assert ytd.opening_balance == Decimal("1000.00")
    assert ytd.closing_balance is None


# --- F. Структуры ----------------------------------------------------------------


def test_expense_structure_shares(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"SALARY": 600, "CATERING": 300, "FUEL": 100}})

    structures = calculate_structures(conn, year=YEAR, month=1)
    expenses = structures[STRUCTURE_EXPENSES]
    by_code = {item.code: item for item in expenses.items}

    assert expenses.total == Decimal("1000.00")
    assert by_code["PAYROLL"].share_pct == Decimal("60.00")
    assert by_code["PERSONNEL"].share_pct == Decimal("30.00")
    assert by_code["PROJECT"].share_pct == Decimal("10.00")


def test_zero_total_gives_null_shares(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"ADV_SMR": 100}})

    expenses = calculate_structures(conn, year=YEAR, month=1)[STRUCTURE_EXPENSES]

    assert expenses.total == Decimal("0.00")
    assert all(item.share_pct is None for item in expenses.items)


def test_income_and_project_structures(conn: Connection) -> None:
    add_finance_fact(
        conn,
        {JANUARY: {"ADV_SMR": 750, "EXEC_SMR": 250, "FUEL": 40, "MATERIALS": 60}},
    )

    structures = calculate_structures(conn, year=YEAR, month=1)
    income = {item.code: item for item in structures[STRUCTURE_INCOME].items}
    project = {item.code: item for item in structures[STRUCTURE_PROJECT].items}

    assert income["ADV_SMR"].share_pct == Decimal("75.00")
    assert project["MATERIALS"].share_pct == Decimal("60.00")
    assert "SALARY" not in project


# --- G. Top-N --------------------------------------------------------------------


def test_top_expenses_are_sorted_descending(conn: Connection) -> None:
    add_finance_fact(
        conn, {JANUARY: {"SALARY": 100, "CATERING": 300, "FUEL": 200, "ADV_SMR": 9999}}
    )

    top = calculate_top_expenses(conn, year=YEAR, month=1)

    assert [item.category_code for item in top.items] == ["CATERING", "FUEL", "SALARY"]
    assert [item.rank for item in top.items] == [1, 2, 3]
    assert all(item.group_code != "INCOME" for item in top.items), "доходы в Top-N не входят"


def test_top_expenses_limit_and_shares(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"SALARY": 600, "CATERING": 300, "FUEL": 100}})

    top = calculate_top_expenses(conn, year=YEAR, month=1, limit=2)

    assert len(top.items) == 2
    assert top.total_expenses == Decimal("1000.00")
    assert top.items[0].share_pct == Decimal("60.00")


def test_ties_are_ordered_stably(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"CATERING": 100, "MEDICINE": 100, "FUEL": 100}})

    first = calculate_top_expenses(conn, year=YEAR, month=1)
    second = calculate_top_expenses(conn, year=YEAR, month=1)

    assert [item.category_code for item in first.items] == [
        item.category_code for item in second.items
    ]
    # Порядок при равенстве задан справочником: группа, затем sort_order.
    assert [item.category_code for item in first.items] == ["CATERING", "MEDICINE", "FUEL"]


def test_zero_categories_are_excluded_by_default(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"SALARY": 100, "CATERING": 0}})

    default = calculate_top_expenses(conn, year=YEAR, month=1)
    with_zero = calculate_top_expenses(conn, year=YEAR, month=1, include_zero=True)

    assert [item.category_code for item in default.items] == ["SALARY"]
    assert default.excluded_zero > 0
    assert any(item.category_code == "CATERING" for item in with_zero.items)


def test_negative_values_are_kept_and_counted(conn: Connection) -> None:
    """Отрицательные legacy-значения не отбрасываются молча (DQ-13)."""
    add_finance_fact(conn, {JANUARY: {"SALARY": 100, "OTHER_EXPENSES": -50}})

    top = calculate_top_expenses(conn, year=YEAR, month=1)

    assert top.negative_included == 1
    assert top.items[-1].category_code == "OTHER_EXPENSES"
    assert top.items[-1].amount == Decimal("-50.00")


# --- H. Динамика -----------------------------------------------------------------


def test_dynamics_covers_twelve_periods_with_statuses(conn: Connection) -> None:
    version = create_plan_version(conn, YEAR)
    add_plan(
        conn,
        version,
        {period_of(YEAR, month): [("INCOME", None, 100)] for month in range(1, 13)},
    )
    add_finance_fact(
        conn,
        {JANUARY: {"ADV_SMR": 50}, FEBRUARY: {"ADV_SMR": 70}},
        statuses={FEBRUARY: OPEN},
    )

    dynamics = calculate_dynamics(conn, year=YEAR)
    by_period = {item.period_id: item for item in dynamics.periods}

    assert len(dynamics.periods) == 12
    assert by_period[JANUARY].preliminary is False
    assert by_period[FEBRUARY].preliminary is True
    assert by_period[FEBRUARY].income_fact == Decimal("70.00")
    assert by_period[MARCH].status == NO_DATA
    assert by_period[MARCH].income_fact is None, "NO_DATA не превращается в ноль"
    assert by_period[MARCH].income_plan == Decimal("100.00"), "план будущего месяца остаётся"


# --- I. Численность --------------------------------------------------------------


def test_headcount_hierarchy_rolls_up_from_children(conn: Connection) -> None:
    add_headcount(
        conn,
        "PLAN",
        {JANUARY: {"WORKERS_BUILDERS": 1000, "WORKERS_DRIVERS": 100, "RSIS": 200}},
    )
    add_headcount(conn, "FACT", {JANUARY: {"WORKERS": 1150, "RSIS": 190}})

    result = calculate_headcount(conn, year=YEAR, month=1)
    groups = {item.code: item for item in result.periods[0].groups}

    # План родителя собирается из детей, факт загружен сразу по родителю.
    assert groups["WORKERS"].plan == Decimal("1100.00")
    assert groups["WORKERS"].fact == Decimal("1150.00")
    assert groups["WORKERS"].variance_count == Decimal("50.00")
    assert groups["RSIS"].variance_pct == Decimal("-5.00")


def test_headcount_missing_fact_is_null(conn: Connection) -> None:
    add_headcount(conn, "PLAN", {JANUARY: {"RSIS": 200}})

    groups = {
        item.code: item for item in calculate_headcount(conn, year=YEAR, month=1).periods[0].groups
    }

    assert groups["RSIS"].plan == Decimal("200.00")
    assert groups["RSIS"].fact is None
    assert groups["RSIS"].variance_count is None


def test_average_uses_only_closed_periods_with_fact(conn: Connection) -> None:
    add_headcount(
        conn,
        "FACT",
        {JANUARY: {"RSIS": 100}, FEBRUARY: {"RSIS": 200}, MARCH: {"RSIS": 900}},
        statuses={MARCH: OPEN},
    )

    result = calculate_headcount(conn, year=YEAR)

    # Март открыт и в среднее не попадает: (100 + 200) / 2.
    assert result.average_periods == (JANUARY, FEBRUARY)
    assert result.average_actual["RSIS"] == Decimal("150.00")


def test_average_ignores_null_values(conn: Connection) -> None:
    add_headcount(conn, "FACT", {JANUARY: {"RSIS": 100}, FEBRUARY: {"RSIS": None}})

    result = calculate_headcount(conn, year=YEAR)

    assert result.average_actual["RSIS"] == Decimal("100.00")


# --- J. Лимиты -------------------------------------------------------------------


def test_validated_limits_are_not_available(conn: Connection) -> None:
    """Проверенный, но не применённый набор источником дашборда не становится (D118)."""
    from tests.integration.calc_fixtures import create_batch

    create_batch(conn, dataset_type="LIMITS_INPUT", periods=[JANUARY], status="VALIDATED")

    availability = calculate_limits(conn, year=YEAR)

    assert availability.available is False
    assert availability.reason == "NO_LIMITS_INPUT"
    assert "LIMITS_INPUT" in (availability.details or "")


def test_limits_availability_is_in_metadata(conn: Connection) -> None:
    add_finance_fact(conn, {JANUARY: {"SALARY": 1}})

    summary = calculate_dynamics(conn, year=YEAR)

    assert summary.metadata.limits_available is False
    assert summary.metadata.limits_reason == "NO_LIMITS_INPUT"
