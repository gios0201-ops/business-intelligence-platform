# Modified for the Nova BI demo edition. See NOTICE.
"""Ограничения, добавленные миграцией 0009: legacy-источник, код версии плана, provenance."""

import pytest
from sqlalchemy import Connection, text

from app.models.dimensions import PLAN_VERSION_STATUSES
from app.models.imports import BATCH_SOURCE_SYSTEMS
from tests.integration.helpers import (
    CHECK_VIOLATION,
    NOT_NULL_VIOLATION,
    UNIQUE_VIOLATION,
    assert_violation,
    execute,
    scalar,
)

INSERT_VERSION = (
    "INSERT INTO plan_version (year, code, name, status) VALUES (:year, :code, :name, 'DRAFT')"
)


# --- источник происхождения загрузки (D32) --------------------------------------


def test_legacy_source_system_is_allowed() -> None:
    assert "LEGACY_NOVA" in BATCH_SOURCE_SYSTEMS


def test_batch_accepts_legacy_source_system(conn: Connection) -> None:
    batch_id = scalar(
        conn,
        "INSERT INTO import_batch "
        "(dataset_type, source_system, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('FIN_FACT', 'LEGACY_NOVA', 2026, 1, 202601, 202609, "
        " 'legacy.xlsx', :sha256) RETURNING batch_id",
        sha256="0" * 64,
    )
    assert (
        scalar(
            conn,
            "SELECT source_system FROM import_batch WHERE batch_id = :batch_id",
            batch_id=batch_id,
        )
        == "LEGACY_NOVA"
    )


def test_unknown_source_system_is_still_rejected(conn: Connection) -> None:
    """Список остаётся закрытым: ограничение не ослаблено до произвольного varchar."""
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO import_batch "
        "(dataset_type, source_system, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('FIN_FACT', 'SOMETHING_ELSE', 2026, 1, 202601, 202601, "
        " 'x.xlsx', :sha256)",
        sha256="0" * 64,
    )


# --- код версии плана (D33) ------------------------------------------------------


def test_plan_version_code_is_required(conn: Connection) -> None:
    assert_violation(
        conn,
        NOT_NULL_VIOLATION,
        "INSERT INTO plan_version (year, name, status) VALUES (2026, 'Без кода', 'DRAFT')",
    )


def test_plan_version_code_is_unique_within_year(conn: Connection) -> None:
    execute(conn, INSERT_VERSION, year=2026, code="LEGACY_2026_V1", name="Первая")
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        INSERT_VERSION,
        year=2026,
        code="LEGACY_2026_V1",
        name="Другое название",
    )


def test_same_code_is_allowed_in_another_year(conn: Connection) -> None:
    execute(conn, INSERT_VERSION, year=2026, code="BUDGET_V1", name="Бюджет 2026")
    execute(conn, INSERT_VERSION, year=2027, code="BUDGET_V1", name="Бюджет 2027")
    assert scalar(conn, "SELECT count(*) FROM plan_version WHERE code = 'BUDGET_V1'") == 2


def test_plan_version_name_uniqueness_is_kept(conn: Connection) -> None:
    execute(conn, INSERT_VERSION, year=2026, code="FIRST_V1", name="План 2026")
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        INSERT_VERSION,
        year=2026,
        code="SECOND_V1",
        name="План 2026",
    )


@pytest.mark.parametrize("code", ["legacy_2026", "2026_V1", "LEGACY 2026", "Легаси"])
def test_plan_version_code_format_is_enforced(conn: Connection, code: str) -> None:
    assert_violation(
        conn, CHECK_VIOLATION, INSERT_VERSION, year=2026, code=code, name=f"Версия {code}"
    )


def test_plan_version_keeps_code_name_and_source_note_separate(conn: Connection) -> None:
    execute(
        conn,
        "INSERT INTO plan_version (year, code, name, source_note, status) "
        "VALUES (2026, 'LEGACY_2026_V1', 'План 2026 — исходный Nova', "
        "'Эталонная книга Nova от 07.09.2026', 'DRAFT')",
    )
    row = conn.execute(
        text("SELECT code, name, source_note, status FROM plan_version WHERE year = 2026")
    ).one()
    assert row.code == "LEGACY_2026_V1"
    assert row.name == "План 2026 — исходный Nova"
    assert row.source_note.startswith("Эталонная книга")
    assert row.status in PLAN_VERSION_STATUSES


# --- происхождение начального остатка (D35) --------------------------------------


def test_opening_balance_stores_structured_provenance(conn: Connection) -> None:
    batch_id = scalar(
        conn,
        "INSERT INTO import_batch "
        "(dataset_type, source_system, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('OPENING_BALANCE', 'LEGACY_NOVA', 2026, 1, 202601, 202601, "
        " 'legacy.xlsx', :sha256) RETURNING batch_id",
        sha256="1" * 64,
    )
    execute(
        conn,
        "INSERT INTO fact_opening_balance "
        "(import_batch_id, year, balance_date, amount_rub, source_ref, comment) "
        "VALUES (:batch_id, 2026, '2026-01-01', 284123789.00, 'NOVA:DEMO-1', "
        "'Расхождение с CF_РФ — PENDING BUSINESS')",
        batch_id=batch_id,
    )
    assert (
        scalar(conn, "SELECT source_ref FROM fact_opening_balance WHERE year = 2026")
        == "NOVA:DEMO-1"
    )
    # Цепочка до файла и SHA256 идёт через батч, а не через свободный комментарий.
    assert (
        scalar(
            conn,
            "SELECT b.file_sha256 FROM fact_opening_balance o "
            "JOIN import_batch b ON b.batch_id = o.import_batch_id WHERE o.year = 2026",
        )
        == "1" * 64
    )
