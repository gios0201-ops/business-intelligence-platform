"""Миграция 0016: дата актуализации переезжает с пары «набор — месяц» на сам месяц (D155).

Проверяется правило переноса: у месяца остаётся самая старая из известных дат его наборов —
та же осторожная семантика, по которой раньше считался агрегат.
"""

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Connection, Engine, text

from alembic import command
from tests.integration.conftest import run_alembic, truncate_business_tables
from tests.integration.helpers import execute

JANUARY, FEBRUARY, MARCH = 202601, 202602, 202603


@pytest.fixture
def db(migrated: Engine) -> Iterator[Engine]:
    truncate_business_tables(migrated)
    yield migrated
    run_alembic(migrated, command.upgrade, "head")
    truncate_business_tables(migrated)


def _status(connection: Connection, dataset: str, period: int, value: date | None) -> None:
    execute(
        connection,
        "INSERT INTO period_data_status (dataset_type, period_id, status, actualized_at) "
        "VALUES (:dataset, :period, 'OPEN', :value)",
        dataset=dataset,
        period=period,
        value=value,
    )


def _dates(connection: Connection) -> dict[int, date]:
    return {
        row.period_id: row.actualization_date
        for row in connection.execute(
            text("SELECT period_id, actualization_date FROM period_actualization")
        )
    }


def test_new_table_exists_and_is_empty_without_old_dates(db: Engine) -> None:
    with db.begin() as conn:
        _status(conn, "FIN_FACT", JANUARY, None)
        _status(conn, "HEADCOUNT_FACT", JANUARY, None)

    run_alembic(db, command.downgrade, "0015")
    run_alembic(db, command.upgrade, "0016")

    with db.connect() as conn:
        # Дат не было — переносить нечего, выдумывать тем более.
        assert _dates(conn) == {}


def test_oldest_dataset_date_becomes_the_period_date(db: Engine) -> None:
    with db.begin() as conn:
        _status(conn, "FIN_FACT", JANUARY, date(2026, 9, 29))
        _status(conn, "HEADCOUNT_FACT", JANUARY, date(2026, 9, 25))
        _status(conn, "FIN_FACT", FEBRUARY, date(2026, 9, 30))
        _status(conn, "HEADCOUNT_FACT", FEBRUARY, None)
        _status(conn, "FIN_FACT", MARCH, None)

    run_alembic(db, command.downgrade, "0015")
    run_alembic(db, command.upgrade, "0016")

    with db.connect() as conn:
        assert _dates(conn) == {
            # Январь: из двух дат остаётся самая старая.
            JANUARY: date(2026, 9, 25),
            # Февраль: известна одна дата — она и становится датой месяца.
            FEBRUARY: date(2026, 9, 30),
            # Март: дат не было — строки нет.
        }


def test_downgrade_keeps_the_old_column_and_statuses(db: Engine) -> None:
    with db.begin() as conn:
        _status(conn, "FIN_FACT", JANUARY, date(2026, 9, 29))

    run_alembic(db, command.downgrade, "0015")

    with db.connect() as conn:
        assert (
            conn.execute(text("SELECT to_regclass('public.period_actualization')")).scalar_one()
            is None
        )
        # Откат убирает только новую таблицу: прежняя колонка и статус на месте.
        row = conn.execute(
            text("SELECT status, actualized_at FROM period_data_status WHERE period_id = :period"),
            {"period": JANUARY},
        ).one()
    assert (row.status, row.actualized_at) == ("OPEN", date(2026, 9, 29))
