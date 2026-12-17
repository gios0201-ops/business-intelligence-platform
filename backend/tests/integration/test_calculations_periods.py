"""Семантика периодов и учёт только активных версий данных."""

from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.calculations.finance import calculate_finance_summary
from app.services.calculations.period_context import build_period_context
from tests.integration.calc_fixtures import (
    CLOSED,
    NO_DATA,
    OPEN,
    activate,
    add_finance_fact,
    period_of,
    set_status,
)

YEAR = 2026


def periods(*months: int) -> list[int]:
    return [period_of(YEAR, month) for month in months]


# --- A. Семантика периодов -------------------------------------------------------


def test_closed_month_is_final(conn: Connection) -> None:
    add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 10}})
    context = build_period_context(conn, year=YEAR, month=1)

    assert context.requested_period_status == CLOSED
    assert context.is_preliminary is False
    assert context.has_fact is True


def test_open_month_is_preliminary(conn: Connection) -> None:
    add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 10}}, statuses={period_of(YEAR, 1): OPEN})
    context = build_period_context(conn, year=YEAR, month=1)

    assert context.requested_period_status == OPEN
    assert context.is_preliminary is True
    assert context.has_fact is True


def test_no_data_month_has_no_fact(conn: Connection) -> None:
    context = build_period_context(conn, year=YEAR, month=11)

    assert context.requested_period_status == NO_DATA
    assert context.has_fact is False
    assert context.fact_periods == ()


def test_contiguous_closed_chain_defines_ytd(conn: Connection) -> None:
    add_finance_fact(conn, {period: {"FUEL": 1} for period in periods(1, 2, 3)})
    context = build_period_context(conn, year=YEAR)

    assert context.closed_periods_ytd == tuple(periods(1, 2, 3))
    assert context.last_closed_period == period_of(YEAR, 3)
    assert context.ytd_period_from == period_of(YEAR, 1)


def test_gap_in_closed_chain_stops_ytd(conn: Connection) -> None:
    """Январь и февраль закрыты, март открыт, апрель закрыт — YTD кончается февралём."""
    add_finance_fact(
        conn,
        {period: {"FUEL": 1} for period in periods(1, 2, 3, 4)},
        statuses={period_of(YEAR, 3): OPEN},
    )
    context = build_period_context(conn, year=YEAR)

    assert context.closed_periods_ytd == tuple(periods(1, 2))
    assert context.last_closed_period == period_of(YEAR, 2)
    assert period_of(YEAR, 4) not in context.fact_periods


def test_ytd_excludes_open_month(conn: Connection) -> None:
    add_finance_fact(
        conn,
        {period_of(YEAR, 1): {"FUEL": 10}, period_of(YEAR, 2): {"FUEL": 5}},
        statuses={period_of(YEAR, 2): OPEN},
    )
    summary = calculate_finance_summary(conn, year=YEAR)

    project = summary.group("PROJECT")
    assert project is not None
    assert project.metrics.fact == Decimal("10.00")
    assert summary.metadata.last_closed_period == period_of(YEAR, 1)


def test_full_year_plan_covers_all_twelve_months(conn: Connection) -> None:
    from tests.integration.calc_fixtures import add_plan, create_plan_version

    version = create_plan_version(conn, YEAR)
    add_plan(
        conn,
        version,
        {period_of(YEAR, month): [("INCOME", None, 100)] for month in range(1, 13)},
    )
    add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 1}})

    summary = calculate_finance_summary(conn, year=YEAR)
    income_ytd = summary.group("INCOME")
    income_year = next(item for item in summary.full_year_plan if item.code == "INCOME")

    assert income_ytd is not None
    assert income_ytd.metrics.plan == Decimal("100.00")
    assert income_year.metrics.plan == Decimal("1200.00")
    assert income_year.metrics.fact is None


def test_no_data_status_is_not_derived_from_rows(conn: Connection) -> None:
    """Строки есть, статуса нет — период всё равно считается NO_DATA (AR-6)."""
    add_finance_fact(
        conn, {period_of(YEAR, 5): {"FUEL": 99}}, statuses={period_of(YEAR, 5): NO_DATA}
    )
    summary = calculate_finance_summary(conn, year=YEAR, month=5)

    assert summary.metadata.period_status == NO_DATA
    assert all(group.metrics.fact is None for group in summary.groups)


# --- B. Активные версии ----------------------------------------------------------


def test_superseded_batch_is_not_counted(conn: Connection) -> None:
    first = add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 10}})
    second = add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 25}})

    assert first != second
    summary = calculate_finance_summary(conn, year=YEAR, month=1)
    project = summary.group("PROJECT")

    assert project is not None
    assert project.metrics.fact == Decimal("25.00"), "должна учитываться только активная версия"


def test_batch_without_active_pointer_is_invisible(conn: Connection) -> None:
    add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 7}}, activate_periods=[])
    set_status(conn, "FIN_FACT", period_of(YEAR, 1), CLOSED)

    summary = calculate_finance_summary(conn, year=YEAR, month=1)
    project = summary.group("PROJECT")

    assert project is not None
    assert project.metrics.fact == Decimal("0.00")


def test_replacing_one_month_keeps_others(conn: Connection) -> None:
    add_finance_fact(conn, {period: {"FUEL": 10} for period in periods(1, 2, 3)})
    february = add_finance_fact(conn, {period_of(YEAR, 2): {"FUEL": 99}})
    activate(
        conn,
        dataset_type="FIN_FACT",
        batch_id=february,
        periods=[period_of(YEAR, 2)],
    )

    summary = calculate_finance_summary(conn, year=YEAR)
    project = summary.group("PROJECT")

    assert project is not None
    # 10 + 99 + 10: заменён только февраль.
    assert project.metrics.fact == Decimal("119.00")


def test_active_plan_version_is_the_only_source(conn: Connection) -> None:
    from tests.integration.calc_fixtures import add_plan, create_plan_version

    active_version = create_plan_version(conn, YEAR, code="ACTIVE_V1", active=True)
    draft_version = create_plan_version(conn, YEAR, code="DRAFT_V1", active=False)
    add_plan(conn, active_version, {period_of(YEAR, 1): [("INCOME", None, 100)]})
    add_plan(conn, draft_version, {period_of(YEAR, 1): [("INCOME", None, 555)]})
    add_finance_fact(conn, {period_of(YEAR, 1): {"FUEL": 1}})

    assert queries.active_plan_version(conn, YEAR).code == "ACTIVE_V1"
    summary = calculate_finance_summary(conn, year=YEAR, month=1)
    income = summary.group("INCOME")

    assert income is not None
    assert income.metrics.plan == Decimal("100.00")
