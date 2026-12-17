"""Контекст расчётов: однократное чтение и согласованный снимок (этап 5B, D47)."""

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, event, text

from app.services.calculations.context import build_calculation_context, snapshot_connection
from app.services.calculations.dashboard import calculate_dashboard, dashboard_from_context
from app.services.calculations.errors import DataStateInconsistentError, YearNotAvailableError
from app.services.calculations.finance import finance_summary_from_context
from app.services.calculations.headcount import headcount_from_context
from tests.integration import synthetic_year_oracle as oracle
from tests.integration.calc_fixtures import create_batch, period_of
from tests.integration.helpers import execute
from tests.integration.synthetic_year import SyntheticYear, switch_synthetic_year_versions

YEAR = oracle.YEAR
FEBRUARY = period_of(YEAR, 2)
APRIL = period_of(YEAR, 4)


@contextmanager
def recorded_queries(conn: Connection) -> Iterator[list[str]]:
    """SQL-запросы, отправленные через подключение внутри блока."""
    statements: list[str] = []

    def listener(*args: Any) -> None:
        statement = args[2]
        statements.append(" ".join(statement.split()))

    event.listen(conn, "before_cursor_execute", listener)
    try:
        yield statements
    finally:
        event.remove(conn, "before_cursor_execute", listener)


def reads_from(statements: list[str], table: str) -> int:
    return sum(1 for statement in statements if f"FROM {table} " in f"{statement} ")


# --- однократное чтение ------------------------------------------------------------------------


def test_context_reads_shared_state_once(conn: Connection, synthetic_year: SyntheticYear) -> None:
    with recorded_queries(conn) as statements:
        context = build_calculation_context(conn, year=YEAR)
        context.period_context()
        context.period_context(4)
        context.period_context(dataset_type="HEADCOUNT_FACT")

    assert len(statements) == 6
    for table in (
        # Статусы периодов читаются вместе с календарём года: dim_period LEFT JOIN статусы.
        "dim_period",
        "dataset_version_active",
        "plan_version",
        "dim_group",
        "dim_category",
        "fact_opening_balance",
    ):
        assert reads_from(statements, table) == 1, table


def test_dashboard_reads_each_source_once(conn: Connection, synthetic_year: SyntheticYear) -> None:
    with recorded_queries(conn) as statements:
        calculate_dashboard(conn, year=YEAR)

    assert len(statements) == 12
    expected_reads = {
        "dim_period": 1,
        "dataset_version_active": 1,
        "plan_version": 1,
        "dim_group": 1,
        "dim_category": 1,
        "dim_personnel_group": 1,
        "fact_opening_balance": 1,
        "fact_finance": 1,
        # План уровня группы и уровня категорий — разные строки, а не повторное чтение.
        "fact_plan_finance": 2,
        # План и факт численности — разные меры.
        "fact_headcount": 2,
    }
    assert {table: reads_from(statements, table) for table in expected_reads} == expected_reads


def test_lazy_data_is_loaded_once_per_context(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    context = build_calculation_context(conn, year=YEAR)

    with recorded_queries(conn) as first:
        finance_summary_from_context(context)
    with recorded_queries(conn) as second:
        finance_summary_from_context(context, month=2)
        finance_summary_from_context(context)
    with recorded_queries(conn) as rest:
        dashboard_from_context(context, month=4)

    assert len(first) == 3, "факт категорий, план группы и план категорий"
    assert second == []
    assert len(rest) == 3, "группы персонала, план и факт численности"


# --- согласованный снимок ------------------------------------------------------------------------


def test_snapshot_connection_is_short_read_only_repeatable_read(migrated: Engine) -> None:
    with snapshot_connection(migrated) as connection:
        isolation = connection.execute(text("SHOW transaction_isolation")).scalar_one()
        read_only = connection.execute(text("SHOW transaction_read_only")).scalar_one()

    assert isolation == "repeatable read"
    assert read_only == "on"
    assert connection.closed


def test_context_keeps_snapshot_when_versions_switch(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    # Контекст построен, но агрегаты ещё не загружены: они читаются уже после переключения.
    context = build_calculation_context(conn, year=YEAR)
    switch_synthetic_year_versions(conn, synthetic_year)

    result = dashboard_from_context(context)

    income = result.finance.group("INCOME").metrics
    assert (income.fact, income.plan) == (Decimal("2500.00"), Decimal("2700.00"))
    assert result.finance.total_expenses.fact == Decimal("1900.00")
    assert result.finance.metadata.plan_version_code == oracle.PLAN_VERSION_CODE
    assert result.finance.metadata.last_closed_period == period_of(YEAR, 3)
    assert result.cashflow.closing_balance == Decimal("1600.00")
    assert result.headcount.average_actual["WORKERS"] == Decimal("108.00")
    assert result.dynamics.periods[1].income_fact == Decimal("1000.00")


def test_new_context_sees_switched_versions(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    """Контекст не кешируется между запросами: новый запрос видит новое состояние."""
    before = build_calculation_context(conn, year=YEAR)
    switch_synthetic_year_versions(conn, synthetic_year)
    after = build_calculation_context(conn, year=YEAR)

    old = finance_summary_from_context(before)
    new = finance_summary_from_context(after)

    # Новый февраль — только ADV_SMR 5000; YTD продлён до апреля: 1000 + 5000 + 500 + 100.
    assert new.group("INCOME").metrics.fact == Decimal("6600.00")
    # Черновая версия стала активной: её план доходов — только январь 99999.
    assert new.group("INCOME").metrics.plan == Decimal("99999.00")
    assert new.metadata.plan_version_code == "SYNTH_2025_DRAFT"
    assert new.metadata.last_closed_period == APRIL
    assert old.group("INCOME").metrics.fact == Decimal("2500.00")
    assert headcount_from_context(after).average_actual["WORKERS"] == Decimal("131.00")


# --- год и несогласованные данные ----------------------------------------------------------------


def test_unknown_year_is_not_available(conn: Connection) -> None:
    with pytest.raises(YearNotAvailableError):
        build_calculation_context(conn, year=2099)


def test_partial_calendar_is_inconsistent(conn: Connection) -> None:
    execute(conn, "DELETE FROM dim_period WHERE period_id = :period", period=period_of(2027, 12))

    with pytest.raises(DataStateInconsistentError, match="календарь"):
        build_calculation_context(conn, year=2027)


def test_pointer_to_not_applied_batch_is_inconsistent(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    execute(
        conn,
        "UPDATE import_batch SET status = 'ROLLED_BACK' WHERE batch_id = :batch_id",
        batch_id=synthetic_year.fact_batch_april,
    )

    with pytest.raises(DataStateInconsistentError, match="ROLLED_BACK"):
        build_calculation_context(conn, year=YEAR)


def test_pointer_to_batch_of_other_plan_version_is_inconsistent(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    # Набор данных защищён составным FK, версия плана указателя и батча — нет.
    foreign = create_batch(
        conn,
        dataset_type="FIN_PLAN",
        periods=[period_of(YEAR, 1)],
        plan_version_id=synthetic_year.active_plan_version_id,
    )
    execute(
        conn,
        "UPDATE dataset_version_active SET batch_id = :batch_id "
        "WHERE dataset_type = 'FIN_PLAN' AND plan_version_id = :draft AND period_id = :period",
        batch_id=foreign,
        draft=synthetic_year.draft_plan_version_id,
        period=period_of(YEAR, 1),
    )

    with pytest.raises(DataStateInconsistentError, match="версия плана"):
        build_calculation_context(conn, year=YEAR)


def test_pointer_outside_batch_scope_is_inconsistent(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    execute(
        conn,
        "UPDATE dataset_version_active SET batch_id = :batch_id "
        "WHERE dataset_type = 'FIN_FACT' AND period_id = :period",
        batch_id=synthetic_year.fact_batch_february,
        period=APRIL,
    )

    with pytest.raises(DataStateInconsistentError, match="scope"):
        build_calculation_context(conn, year=YEAR)
