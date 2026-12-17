"""Миграция 0013: «Дата актуальности» загрузки лимитов стала необязательной (D145).

Проверяется то, ради чего миграция и нужна: строки без даты сохраняются, строки прежних
загрузок не меняются, а откат восстанавливает NOT NULL, не теряя ни одной строки.
"""

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Connection, Engine, text

from alembic import command
from tests.integration.conftest import run_alembic, truncate_business_tables
from tests.integration.helpers import NOT_NULL_VIOLATION, assert_violation, execute, insert_batch

INSERT_ROW = (
    "INSERT INTO fact_limit_input (import_batch_id, limit_article_id, as_of_date, budget_rub) "
    "SELECT :batch_id, limit_article_id, :as_of_date, :budget FROM dim_limit_article "
    "WHERE code = :code"
)


@pytest.fixture
def limits_db(migrated: Engine) -> Iterator[Engine]:
    truncate_business_tables(migrated)
    yield migrated
    run_alembic(migrated, command.upgrade, "head")
    truncate_business_tables(migrated)


def _nullable(connection: Connection) -> bool:
    return (
        connection.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_name = 'fact_limit_input' AND column_name = 'as_of_date'"
            )
        ).scalar_one()
        == "YES"
    )


def _batch(connection: Connection) -> int:
    return insert_batch(
        connection, dataset_type="LIMITS_INPUT", period_from=202601, period_to=202601
    )


def test_column_is_nullable_after_upgrade(limits_db: Engine) -> None:
    with limits_db.begin() as conn:
        assert _nullable(conn)
        batch_id = _batch(conn)
        execute(conn, INSERT_ROW, batch_id=batch_id, as_of_date=None, budget=1, code="MATERIALS")

    with limits_db.connect() as conn:
        stored = conn.execute(text("SELECT as_of_date, budget_rub FROM fact_limit_input")).one()
    assert stored.as_of_date is None and stored.budget_rub is not None


def test_downgrade_keeps_rows_and_restores_not_null(limits_db: Engine) -> None:
    """Откат не теряет строки: дате без значения он даёт 1 января года загрузки."""
    with limits_db.begin() as conn:
        batch_id = _batch(conn)
        execute(conn, INSERT_ROW, batch_id=batch_id, as_of_date=None, budget=1, code="MATERIALS")
        execute(
            conn,
            INSERT_ROW,
            batch_id=batch_id,
            as_of_date=date(2026, 5, 20),
            budget=2,
            code="EQUIPMENT",
        )

    run_alembic(limits_db, command.downgrade, "0011")

    with limits_db.connect() as conn:
        assert not _nullable(conn)
        rows = {
            row.budget_rub: row.as_of_date
            for row in conn.execute(text("SELECT budget_rub, as_of_date FROM fact_limit_input"))
        }
    # Обе строки на месте; у прежней дата не изменилась, у новой выведена из года батча.
    assert len(rows) == 2
    assert set(rows.values()) == {date(2026, 1, 1), date(2026, 5, 20)}

    with limits_db.begin() as conn:
        assert_violation(
            conn,
            NOT_NULL_VIOLATION,
            "INSERT INTO fact_limit_input (import_batch_id, limit_article_id, as_of_date) "
            "SELECT batch_id, 1, NULL FROM import_batch LIMIT 1",
        )

    run_alembic(limits_db, command.upgrade, "0013")
    with limits_db.connect() as conn:
        assert _nullable(conn)
        assert conn.execute(text("SELECT count(*) FROM fact_limit_input")).scalar_one() == 2
