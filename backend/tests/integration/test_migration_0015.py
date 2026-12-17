"""Миграция 0015: дата актуализации периода (D153).

Проверяется то, ради чего колонка добавлена: она необязательная, пустая у существующих
строк — обратной засыпки нет — и переживает откат-накат без потери состояния периода.
"""

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Connection, Engine, text

from alembic import command
from tests.integration.conftest import run_alembic, truncate_business_tables
from tests.integration.helpers import execute

PERIOD = 202601


@pytest.fixture
def db(migrated: Engine) -> Iterator[Engine]:
    truncate_business_tables(migrated)
    yield migrated
    run_alembic(migrated, command.upgrade, "head")
    truncate_business_tables(migrated)


def _columns(connection: Connection, table: str) -> dict[str, str]:
    return {
        row.column_name: row.is_nullable
        for row in connection.execute(
            text(
                "SELECT column_name, is_nullable FROM information_schema.columns "
                "WHERE table_name = :table"
            ),
            {"table": table},
        )
    }


def _status_row(connection: Connection) -> None:
    execute(
        connection,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES ('FIN_FACT', :period, 'OPEN')",
        period=PERIOD,
    )


def test_column_is_optional_and_empty(db: Engine) -> None:
    with db.begin() as conn:
        assert _columns(conn, "period_data_status").get("actualized_at") == "YES"
        _status_row(conn)

    with db.connect() as conn:
        # Обратной засыпки нет: пока человек не актуализировал период, даты у него нет.
        assert (
            conn.execute(
                text("SELECT actualized_at FROM period_data_status WHERE period_id = :period"),
                {"period": PERIOD},
            ).scalar_one()
            is None
        )


def test_downgrade_and_upgrade_keep_the_period_state(db: Engine) -> None:
    with db.begin() as conn:
        _status_row(conn)
        execute(
            conn,
            "UPDATE period_data_status SET actualized_at = :value WHERE period_id = :period",
            value=date(2026, 9, 29),
            period=PERIOD,
        )

    run_alembic(db, command.downgrade, "0014")

    with db.connect() as conn:
        assert "actualized_at" not in _columns(conn, "period_data_status")
        # Откат убирает только колонку: статус периода остаётся на месте.
        assert (
            conn.execute(
                text("SELECT status FROM period_data_status WHERE period_id = :period"),
                {"period": PERIOD},
            ).scalar_one()
            == "OPEN"
        )

    run_alembic(db, command.upgrade, "0015")

    with db.connect() as conn:
        assert _columns(conn, "period_data_status").get("actualized_at") == "YES"
        assert (
            conn.execute(
                text("SELECT actualized_at FROM period_data_status WHERE period_id = :period"),
                {"period": PERIOD},
            ).scalar_one()
            is None
        )
