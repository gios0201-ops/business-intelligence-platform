"""Вспомогательные функции интеграционных тестов схемы."""

from itertools import count
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

UNIQUE_VIOLATION = "23505"
CHECK_VIOLATION = "23514"
NOT_NULL_VIOLATION = "23502"
FOREIGN_KEY_VIOLATION = "23503"
EXCLUSION_VIOLATION = "23P01"

TEST_SHA256 = "0" * 64

# Счётчик кодов версий плана: коды тестовых версий не должны совпадать внутри года.
_TEST_PLAN_VERSION_CODES = count(1)


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar_one()


def execute(conn: Connection, sql: str, **params: Any) -> None:
    conn.execute(text(sql), params)


def assert_violation(conn: Connection, sqlstate: str, sql: str, **params: Any) -> None:
    """Проверяет, что оператор отклонён ограничением с указанным SQLSTATE."""
    with pytest.raises(DBAPIError) as exc_info, conn.begin_nested():
        conn.execute(text(sql), params)
    actual = getattr(exc_info.value.orig, "sqlstate", None)
    assert actual == sqlstate, f"expected SQLSTATE {sqlstate}, got {actual}: {exc_info.value}"


def id_by_code(conn: Connection, table: str, id_column: str, code: str) -> int:
    return scalar(conn, f"SELECT {id_column} FROM {table} WHERE code = :code", code=code)


def category_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_category", "category_id", code)


def group_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_group", "group_id", code)


def site_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_site", "site_id", code)


def personnel_group_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_personnel_group", "personnel_group_id", code)


def limit_article_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_limit_article", "limit_article_id", code)


def insert_plan_version(
    conn: Connection,
    *,
    year: int = 2026,
    code: str | None = None,
    name: str = "Test plan",
    status: str = "DRAFT",
) -> int:
    """Версия плана для теста.

    Код по умолчанию уникален в пределах прогона: `uq_plan_version_year_code` не даёт
    создать две версии с одним кодом в одном году.
    """
    return scalar(
        conn,
        "INSERT INTO plan_version (year, code, name, status) "
        "VALUES (:year, :code, :name, :status) RETURNING plan_version_id",
        year=year,
        code=code or f"TEST_V{next(_TEST_PLAN_VERSION_CODES)}",
        name=name,
        status=status,
    )


def insert_batch(
    conn: Connection,
    *,
    dataset_type: str = "FIN_FACT",
    version_no: int = 1,
    period_from: int = 202601,
    period_to: int = 202612,
    plan_version_id: int | None = None,
) -> int:
    return scalar(
        conn,
        "INSERT INTO import_batch "
        "(dataset_type, year, version_no, period_from, period_to, plan_version_id, "
        " file_name, file_sha256) "
        "VALUES (:dataset_type, :year, :version_no, :period_from, :period_to, "
        " :plan_version_id, 'test.xlsx', :sha256) "
        "RETURNING batch_id",
        dataset_type=dataset_type,
        year=period_from // 100,
        version_no=version_no,
        period_from=period_from,
        period_to=period_to,
        plan_version_id=plan_version_id,
        sha256=TEST_SHA256,
    )
