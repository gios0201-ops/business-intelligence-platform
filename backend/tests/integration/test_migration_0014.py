# Modified for the Nova BI demo edition. See NOTICE.
"""Миграция 0014: снимки автора и отметка удалённого файла (D148, D149).

Проверяется то, ради чего колонки добавлены: они необязательные, пустые у существующих
строк и переживают откат-накат без потери данных.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, text

from alembic import command
from tests.integration.conftest import run_alembic, truncate_business_tables
from tests.integration.helpers import execute, insert_batch

SNAPSHOTS = (
    ("import_batch", "uploaded_by_email"),
    ("import_batch", "applied_by_email"),
    ("period_data_status", "changed_by_email"),
    ("plan_version", "activated_by_email"),
    ("audit_log", "user_email"),
    ("import_batch", "file_deleted_at"),
)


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


def test_new_columns_are_optional_and_empty(db: Engine) -> None:
    with db.begin() as conn:
        for table, column in SNAPSHOTS:
            assert _columns(conn, table).get(column) == "YES", (table, column)
        batch_id = insert_batch(conn, dataset_type="FIN_FACT", period_from=202601, period_to=202601)

    with db.connect() as conn:
        row = conn.execute(
            text(
                "SELECT uploaded_by_email, applied_by_email, file_deleted_at "
                "FROM import_batch WHERE batch_id = :id"
            ),
            {"id": batch_id},
        ).one()
    assert (row.uploaded_by_email, row.applied_by_email, row.file_deleted_at) == (None, None, None)


def test_downgrade_and_upgrade_keep_rows(db: Engine) -> None:
    with db.begin() as conn:
        batch_id = insert_batch(conn, dataset_type="FIN_FACT", period_from=202601, period_to=202601)
        execute(
            conn,
            "UPDATE import_batch SET uploaded_by_email = :email, file_deleted_at = now() "
            "WHERE batch_id = :id",
            email="кто-то@nova.test",
            id=batch_id,
        )

    run_alembic(db, command.downgrade, "0013")

    with db.connect() as conn:
        assert "uploaded_by_email" not in _columns(conn, "import_batch")
        assert "file_deleted_at" not in _columns(conn, "import_batch")
        # Сама загрузка не пропала: откат убирает только колонки.
        assert (
            conn.execute(
                text("SELECT count(*) FROM import_batch WHERE batch_id = :id"), {"id": batch_id}
            ).scalar_one()
            == 1
        )

    run_alembic(db, command.upgrade, "0014")

    with db.connect() as conn:
        assert _columns(conn, "import_batch").get("uploaded_by_email") == "YES"
        assert (
            conn.execute(
                text("SELECT uploaded_by_email FROM import_batch WHERE batch_id = :id"),
                {"id": batch_id},
            ).scalar_one()
            is None
        )
