# Modified for the Nova BI demo edition. See NOTICE.
"""Миграция 0011: группы ГГЭ, новые статьи лимитов, подтверждённый маппинг (D114, D115, D117)."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, inspect, text

from alembic import command
from tests.integration.conftest import run_alembic, truncate_business_tables
from tests.integration.helpers import (
    CHECK_VIOLATION,
    EXCLUSION_VIOLATION,
    UNIQUE_VIOLATION,
    assert_violation,
    execute,
    insert_batch,
    scalar,
)

MEMBERSHIP = {
    "DIRECT_LABOR_NTH": ["SALARY_NTH", "SOCIAL_INS_NTH"],
    "OVERHEAD": [
        "SALARY_CTR",
        "SOCIAL_INS_CTR",
        "CATERING",
        "ACCOMMODATION",
        "APARTMENT_RENT",
        "PATENTS",
        "MEDICINE",
        "PPE",
        "AIR_TICKETS",
        "WORKER_TRANSPORT",
        "OFFICE_RENT",
    ],
    "MATERIALS": ["MATERIALS"],
    "EQUIPMENT": ["EQUIPMENT"],
    "PIR": ["SUBCONTRACT_PIR"],
    "MACHINE_OPERATION": ["TRANSPORT_SERVICES"],
}
NEW_MAPPINGS = {
    "OFFICE_RENT": ["OFFICE_RENT"],
    "TRANSPORT_SERVICES": ["SPECIAL_MACHINERY", "SPARE_PARTS", "FUEL"],
    "SCAFFOLD_RENT": ["SCAFFOLD_RENT"],
}
INSERT_GGE_LIMIT = (
    "INSERT INTO fact_gge_limit_input (import_batch_id, gge_group_id, gge_current_limit_rub) "
    "SELECT :batch_id, gge_group_id, :limit FROM dim_gge_group WHERE code = :code"
)


def _codes(conn: Connection, sql: str) -> list[str]:
    return list(conn.execute(text(sql)).scalars())


def _table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _article_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("dim_limit_article")}


@pytest.fixture
def empty_limits(migrated: Engine) -> Iterator[Engine]:
    truncate_business_tables(migrated)
    yield migrated
    run_alembic(migrated, command.upgrade, "head")
    truncate_business_tables(migrated)


# --- справочники ---------------------------------------------------------------------------------


def test_gge_groups_are_seeded_in_order(conn: Connection) -> None:
    rows = conn.execute(
        text("SELECT code, name FROM dim_gge_group ORDER BY sort_order, gge_group_id")
    ).all()
    assert [tuple(row) for row in rows] == [
        ("DIRECT_LABOR_NTH", "ФОТ прямого персонала Север"),
        ("OVERHEAD", "Накладные расходы"),
        ("MATERIALS", "Материалы"),
        ("EQUIPMENT", "Оборудование"),
        ("PIR", "ПИР"),
        ("MACHINE_OPERATION", "Эксплуатация машин"),
    ]


def test_new_articles_have_sections_and_sheet_order(conn: Connection) -> None:
    rows = conn.execute(
        text("SELECT code, section FROM dim_limit_article ORDER BY sort_order, limit_article_id")
    ).all()
    assert [tuple(row) for row in rows] == [
        ("SALARY_NTH", "PERSONNEL"),
        ("SOCIAL_INS_NTH", "PERSONNEL"),
        ("SALARY_CTR", "PERSONNEL"),
        ("SOCIAL_INS_CTR", "PERSONNEL"),
        ("CATERING", "PERSONNEL"),
        ("ACCOMMODATION", "PERSONNEL"),
        ("APARTMENT_RENT", "PERSONNEL"),
        ("PATENTS", "PERSONNEL"),
        ("MEDICINE", "PERSONNEL"),
        ("PPE", "PERSONNEL"),
        ("AIR_TICKETS", "PERSONNEL"),
        ("WORKER_TRANSPORT", "PERSONNEL"),
        ("OFFICE_RENT", "PERSONNEL"),
        ("MATERIALS", "TMC"),
        ("EQUIPMENT", "TMC"),
        ("SUBCONTRACT_SMR", "SUBCONTRACT"),
        ("SUBCONTRACT_PIR", "SUBCONTRACT"),
        ("TRANSPORT_SERVICES", "OTHER"),
        ("SCAFFOLD_RENT", "OTHER"),
    ]


def test_gge_membership(conn: Connection) -> None:
    rows = conn.execute(
        text(
            "SELECT g.code AS group_code, a.code AS article_code FROM dim_limit_article a "
            "JOIN dim_gge_group g USING (gge_group_id) ORDER BY g.sort_order, a.sort_order"
        )
    ).all()
    membership: dict[str, list[str]] = {}
    for row in rows:
        membership.setdefault(row.group_code, []).append(row.article_code)
    assert membership == MEMBERSHIP
    # СМР и аренда лесов лимита ГГЭ не имеют.
    assert _codes(
        conn, "SELECT code FROM dim_limit_article WHERE gge_group_id IS NULL ORDER BY sort_order"
    ) == ["SUBCONTRACT_SMR", "SCAFFOLD_RENT"]


def test_all_articles_have_confirmed_mapping(conn: Connection) -> None:
    rows = conn.execute(
        text(
            "SELECT a.code, count(m.id) AS total, "
            "       count(m.id) FILTER (WHERE m.is_confirmed AND m.confirmed_at IS NOT NULL) "
            "         AS confirmed "
            "FROM dim_limit_article a "
            "LEFT JOIN map_limit_article_category m USING (limit_article_id) GROUP BY a.code"
        )
    ).all()
    assert len(rows) == 19
    assert all(row.total >= 1 and row.confirmed == row.total for row in rows), rows
    for article, categories in NEW_MAPPINGS.items():
        mapped = _codes(
            conn,
            "SELECT c.code FROM map_limit_article_category m "
            "JOIN dim_limit_article a USING (limit_article_id) "
            "JOIN dim_category c USING (category_id) "
            f"WHERE a.code = '{article}' ORDER BY c.sort_order",
        )
        assert mapped == categories


def test_no_category_is_mapped_to_two_articles(conn: Connection) -> None:
    assert (
        scalar(
            conn,
            "SELECT count(*) FROM (SELECT category_id FROM map_limit_article_category "
            "GROUP BY category_id HAVING count(DISTINCT limit_article_id) > 1) doubled",
        )
        == 0
    )
    # Ограничение исключения не даёт замапить уже занятую категорию на другую статью.
    assert_violation(
        conn,
        EXCLUSION_VIOLATION,
        "INSERT INTO map_limit_article_category (limit_article_id, category_id, valid_from) "
        "SELECT a.limit_article_id, c.category_id, DATE '2026-06-01' "
        "FROM dim_limit_article a, dim_category c "
        "WHERE a.code = 'SCAFFOLD_RENT' AND c.code = 'FUEL'",
    )


# --- ограничения ---------------------------------------------------------------------------------


def test_other_section_is_allowed_but_list_stays_closed(conn: Connection) -> None:
    execute(
        conn,
        "INSERT INTO dim_limit_article (section, code, name) VALUES ('OTHER', 'TEST_OTHER', 'x')",
    )
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO dim_limit_article (section, code, name) VALUES ('MISC', 'TEST_MISC', 'y')",
    )


def test_gge_group_code_and_name_are_unique(conn: Connection) -> None:
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO dim_gge_group (code, name) VALUES ('PIR', 'Другое название')",
    )
    assert_violation(
        conn, UNIQUE_VIOLATION, "INSERT INTO dim_gge_group (code, name) VALUES ('PIR_2', 'ПИР')"
    )
    assert_violation(
        conn, CHECK_VIOLATION, "INSERT INTO dim_gge_group (code, name) VALUES ('pir', 'пир')"
    )


def test_gge_limit_must_be_positive_and_unique_per_batch(conn: Connection) -> None:
    batch_id = insert_batch(conn, dataset_type="LIMITS_INPUT", period_from=202601, period_to=202601)
    execute(conn, INSERT_GGE_LIMIT, batch_id=batch_id, limit=1, code="PIR")
    for limit in (0, -1):
        assert_violation(
            conn,
            CHECK_VIOLATION,
            INSERT_GGE_LIMIT,
            batch_id=batch_id,
            limit=limit,
            code="MATERIALS",
        )
    assert_violation(
        conn, UNIQUE_VIOLATION, INSERT_GGE_LIMIT, batch_id=batch_id, limit=2, code="PIR"
    )
    # Корректировка необязательна: NULL допустим и не равен нулю.
    assert (
        scalar(
            conn,
            "SELECT adjustment_rub IS NULL AND adjustment_note IS NULL "
            "FROM fact_gge_limit_input WHERE import_batch_id = :batch_id",
            batch_id=batch_id,
        )
        is True
    )


# --- откат ---------------------------------------------------------------------------------------


def test_downgrade_to_0010_and_upgrade_back(empty_limits: Engine) -> None:
    run_alembic(empty_limits, command.downgrade, "0010")

    assert "dim_gge_group" not in _table_names(empty_limits)
    assert "fact_gge_limit_input" not in _table_names(empty_limits)
    assert "gge_group_id" not in _article_columns(empty_limits)
    with empty_limits.connect() as conn:
        assert scalar(conn, "SELECT count(*) FROM dim_limit_article") == 16
        assert scalar(conn, "SELECT count(*) FROM map_limit_article_category") == 16
        assert (
            scalar(conn, "SELECT count(*) FROM map_limit_article_category WHERE is_confirmed") == 0
        )
        assert (
            scalar(conn, "SELECT sort_order FROM dim_limit_article WHERE code = 'SUBCONTRACT_PIR'")
            == 16
        )
        assert_violation(
            conn,
            CHECK_VIOLATION,
            "INSERT INTO dim_limit_article (section, code, name) VALUES ('OTHER', 'X_OTHER', 'x')",
        )

    run_alembic(empty_limits, command.upgrade, "0011")

    assert {"dim_gge_group", "fact_gge_limit_input"} <= _table_names(empty_limits)
    with empty_limits.connect() as conn:
        assert scalar(conn, "SELECT count(*) FROM dim_limit_article") == 19
        assert (
            scalar(conn, "SELECT count(*) FROM map_limit_article_category WHERE is_confirmed") == 21
        )
        assert (
            scalar(conn, "SELECT count(*) FROM dim_limit_article WHERE gge_group_id IS NOT NULL")
            == 17
        )


def test_downgrade_refuses_to_drop_loaded_gge_limits(empty_limits: Engine) -> None:
    with empty_limits.begin() as conn:
        batch_id = insert_batch(
            conn, dataset_type="LIMITS_INPUT", period_from=202601, period_to=202601
        )
        execute(conn, INSERT_GGE_LIMIT, batch_id=batch_id, limit=5, code="OVERHEAD")

    with pytest.raises(RuntimeError, match="Откат 0011 невозможен без потери данных"):
        run_alembic(empty_limits, command.downgrade, "0010")

    with empty_limits.connect() as conn:
        assert scalar(conn, "SELECT count(*) FROM fact_gge_limit_input") == 1
        # Откат идёт одной транзакцией: отказ 0011 отменяет и уже выполненные шаги,
        # поэтому версия схемы остаётся прежней — головной.
        assert scalar(conn, "SELECT version_num FROM alembic_version") == "0017"
