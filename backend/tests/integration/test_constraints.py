# Modified for the Nova BI demo edition. See NOTICE.
"""Ключевые ограничения схемы: UNIQUE, CHECK, FK и EXCLUDE."""

from sqlalchemy import Connection

from tests.integration.helpers import (
    CHECK_VIOLATION,
    EXCLUSION_VIOLATION,
    FOREIGN_KEY_VIOLATION,
    TEST_SHA256,
    UNIQUE_VIOLATION,
    assert_violation,
    category_id,
    execute,
    group_id,
    insert_batch,
    insert_plan_version,
    limit_article_id,
    personnel_group_id,
    scalar,
    site_id,
)

INSERT_CATEGORY = "INSERT INTO dim_category (group_id, code, name) VALUES (:group_id, :code, :name)"
INSERT_PERIOD = (
    "INSERT INTO dim_period "
    "(period_id, year, quarter, month, month_name, month_short, start_date, end_date) "
    "VALUES (:period_id, :year, :quarter, :month, 'X', 'X', :start_date, :end_date)"
)
INSERT_MAPPING = (
    "INSERT INTO map_source_article "
    "(source_system, source_object, source_code, site_id, category_id, share, "
    " split_rule_code, split_rule_note, valid_from, valid_to) "
    "VALUES ('CF_RF', 'Север', :code, :site_id, :category_id, :share, "
    " :split_rule_code, :split_rule_note, :valid_from, :valid_to)"
)


# --- Справочники: коды и форматы ---


def test_category_code_is_unique(conn: Connection) -> None:
    group = group_id(conn, "PROJECT")
    execute(conn, INSERT_CATEGORY, group_id=group, code="TEST_CODE", name="Тест 1")
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        INSERT_CATEGORY,
        group_id=group,
        code="TEST_CODE",
        name="Тест 2",
    )


def test_role_code_is_unique(conn: Connection) -> None:
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO role (code, name) VALUES ('ADMIN', 'Дубль')",
    )


def test_code_format_is_enforced(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_CATEGORY,
        group_id=group_id(conn, "PROJECT"),
        code="lower_case",
        name="Тест",
    )


def test_group_kind_is_restricted(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO dim_group (code, name, kind) VALUES ('TEST_GROUP', 'Тест', 'mixed')",
    )


def test_category_requires_existing_group(conn: Connection) -> None:
    assert_violation(
        conn,
        FOREIGN_KEY_VIOLATION,
        INSERT_CATEGORY,
        group_id=10**9,
        code="TEST_FK",
        name="Тест",
    )


def test_personnel_group_cannot_be_its_own_parent(conn: Connection) -> None:
    workers = personnel_group_id(conn, "WORKERS")
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "UPDATE dim_personnel_group SET parent_id = :id WHERE personnel_group_id = :id",
        id=workers,
    )


# --- Периоды ---


def test_period_month_range(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_PERIOD,
        period_id=202613,
        year=2026,
        quarter=4,
        month=13,
        start_date="2026-12-01",
        end_date="2026-12-31",
    )


def test_period_quarter_must_match_month(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_PERIOD,
        period_id=202801,
        year=2028,
        quarter=4,
        month=1,
        start_date="2028-01-01",
        end_date="2028-01-31",
    )


def test_period_id_must_match_year_and_month(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_PERIOD,
        period_id=202899,
        year=2028,
        quarter=1,
        month=1,
        start_date="2028-01-01",
        end_date="2028-01-31",
    )


# --- Загрузки и версии ---


def test_batch_status_is_restricted(conn: Connection) -> None:
    batch = insert_batch(conn)
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "UPDATE import_batch SET status = 'DONE' WHERE batch_id = :batch",
        batch=batch,
    )


def test_batch_sha256_format(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO import_batch (dataset_type, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('FIN_FACT', 2026, 99, 202601, 202612, 'test.xlsx', 'not-a-sha')",
    )


def test_batch_period_scope_order(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO import_batch (dataset_type, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('FIN_FACT', 2026, 98, 202612, 202601, 'test.xlsx', :sha)",
        sha=TEST_SHA256,
    )


def test_excel_batch_requires_file(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO import_batch (dataset_type, year, version_no, period_from, period_to) "
        "VALUES ('FIN_FACT', 2026, 97, 202601, 202612)",
    )


def test_plan_batch_requires_plan_version(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO import_batch (dataset_type, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('FIN_PLAN', 2026, 96, 202601, 202612, 'plan.xlsx', :sha)",
        sha=TEST_SHA256,
    )


def test_batch_version_no_is_unique_per_dataset_and_year(conn: Connection) -> None:
    insert_batch(conn, version_no=11)
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO import_batch (dataset_type, year, version_no, period_from, period_to, "
        " file_name, file_sha256) "
        "VALUES ('FIN_FACT', 2026, 11, 202601, 202612, 'test.xlsx', :sha)",
        sha=TEST_SHA256,
    )


def test_active_version_is_unique_per_scope(conn: Connection) -> None:
    batch = insert_batch(conn, version_no=21)
    execute(
        conn,
        "INSERT INTO dataset_version_active (dataset_type, period_id, batch_id) "
        "VALUES ('FIN_FACT', 202601, :batch)",
        batch=batch,
    )
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO dataset_version_active (dataset_type, period_id, batch_id) "
        "VALUES ('FIN_FACT', 202601, :batch)",
        batch=batch,
    )


def test_active_version_requires_matching_batch_dataset(conn: Connection) -> None:
    batch = insert_batch(conn, dataset_type="HEADCOUNT_FACT", version_no=22)
    assert_violation(
        conn,
        FOREIGN_KEY_VIOLATION,
        "INSERT INTO dataset_version_active (dataset_type, period_id, batch_id) "
        "VALUES ('FIN_FACT', 202601, :batch)",
        batch=batch,
    )


def test_active_plan_version_pairing(conn: Connection) -> None:
    plan_version = insert_plan_version(conn, name="Версия A")
    batch = insert_batch(conn, dataset_type="FIN_PLAN", version_no=23, plan_version_id=plan_version)
    # Для FIN_PLAN версия плана обязательна.
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO dataset_version_active (dataset_type, period_id, batch_id) "
        "VALUES ('FIN_PLAN', 202601, :batch)",
        batch=batch,
    )
    execute(
        conn,
        "INSERT INTO dataset_version_active (dataset_type, plan_version_id, period_id, batch_id) "
        "VALUES ('FIN_PLAN', :plan_version, 202601, :batch)",
        plan_version=plan_version,
        batch=batch,
    )
    # Другая версия плана в том же периоде — отдельная активная запись.
    other_version = insert_plan_version(conn, name="Версия B")
    other_batch = insert_batch(
        conn, dataset_type="FIN_PLAN", version_no=24, plan_version_id=other_version
    )
    execute(
        conn,
        "INSERT INTO dataset_version_active (dataset_type, plan_version_id, period_id, batch_id) "
        "VALUES ('FIN_PLAN', :plan_version, 202601, :batch)",
        plan_version=other_version,
        batch=other_batch,
    )


def test_only_one_active_plan_version_per_year(conn: Connection) -> None:
    insert_plan_version(conn, name="Активная", status="ACTIVE")
    insert_plan_version(conn, name="Черновик", status="DRAFT")
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO plan_version (year, code, name, status) "
        "VALUES (2026, 'SECOND_ACTIVE_V1', 'Вторая активная', 'ACTIVE')",
    )


# --- Статусы периодов ---


def test_period_status_values(conn: Connection) -> None:
    execute(
        conn,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES ('FIN_FACT', 202601, 'OPEN')",
    )
    execute(
        conn,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES ('HEADCOUNT_FACT', 202601, 'CLOSED')",
    )
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES ('FIN_FACT', 202602, 'FINAL')",
    )
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES ('FIN_PLAN', 202602, 'OPEN')",
    )
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES ('FIN_FACT', 202601, 'CLOSED')",
    )


def test_period_status_log_requires_change(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO period_status_log (dataset_type, period_id, from_status, to_status) "
        "VALUES ('FIN_FACT', 202601, 'OPEN', 'OPEN')",
    )


# --- Финансовый факт ---


def _insert_fact(conn: Connection, **overrides: object) -> None:
    params: dict[str, object] = {
        "batch": insert_batch(conn, version_no=31),
        "period_id": 202612,
        "operation_date": "2026-12-15",
        "shift_rule": 0,
        "site_id": site_id(conn, "NTH"),
        "site_source": "CATEGORY_DEFAULT",
        "category_id": category_id(conn, "MATERIALS"),
    }
    params.update(overrides)
    execute(
        conn,
        "INSERT INTO fact_finance (import_batch_id, period_id, operation_date, shift_rule, "
        " site_id, site_source, category_id, amount_rub) "
        "VALUES (:batch, :period_id, :operation_date, :shift_rule, :site_id, :site_source, "
        " :category_id, 100.00)",
        **params,
    )


def test_fact_period_matches_shift_across_year(conn: Connection) -> None:
    # Декабрь + «следующий месяц» = январь следующего года.
    _insert_fact(conn, period_id=202701, shift_rule=1)
    assert scalar(conn, "SELECT count(*) FROM fact_finance WHERE period_id = 202701") == 1


def test_fact_period_must_match_operation_date(conn: Connection) -> None:
    batch = insert_batch(conn, version_no=32)
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO fact_finance (import_batch_id, period_id, operation_date, shift_rule, "
        " site_id, site_source, category_id, amount_rub) "
        "VALUES (:batch, 202601, '2026-12-15', 0, :site_id, 'EXPLICIT', :category_id, 1.00)",
        batch=batch,
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
    )


def test_fact_shift_rule_is_restricted(conn: Connection) -> None:
    batch = insert_batch(conn, version_no=33)
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO fact_finance (import_batch_id, period_id, operation_date, shift_rule, "
        " site_id, site_source, category_id, amount_rub) "
        "VALUES (:batch, 202702, '2026-12-15', 2, :site_id, 'EXPLICIT', :category_id, 1.00)",
        batch=batch,
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
    )


def test_fact_site_source_is_restricted(conn: Connection) -> None:
    batch = insert_batch(conn, version_no=34)
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO fact_finance (import_batch_id, period_id, operation_date, shift_rule, "
        " site_id, site_source, category_id, amount_rub) "
        "VALUES (:batch, 202612, '2026-12-15', 0, :site_id, 'GUESSED', :category_id, 1.00)",
        batch=batch,
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
    )


def test_fact_requires_existing_category(conn: Connection) -> None:
    batch = insert_batch(conn, version_no=35)
    assert_violation(
        conn,
        FOREIGN_KEY_VIOLATION,
        "INSERT INTO fact_finance (import_batch_id, period_id, operation_date, shift_rule, "
        " site_id, site_source, category_id, amount_rub) "
        "VALUES (:batch, 202612, '2026-12-15', 0, :site_id, 'EXPLICIT', :category_id, 1.00)",
        batch=batch,
        site_id=site_id(conn, "NTH"),
        category_id=10**9,
    )


# --- Финансовый план ---


def _insert_plan_row(conn: Connection, batch: int, version: int, **overrides: object) -> None:
    params: dict[str, object] = {
        "batch": batch,
        "version": version,
        "period_id": 202601,
        "group_id": group_id(conn, "INCOME"),
        "category_id": None,
        "site_id": None,
    }
    params.update(overrides)
    execute(
        conn,
        "INSERT INTO fact_plan_finance (plan_version_id, import_batch_id, period_id, group_id, "
        " category_id, site_id, amount_rub) "
        "VALUES (:version, :batch, :period_id, :group_id, :category_id, :site_id, 1000.00)",
        **params,
    )


def test_plan_allows_group_level_row_without_category(conn: Connection) -> None:
    version = insert_plan_version(conn, name="План без категорий")
    batch = insert_batch(conn, dataset_type="FIN_PLAN", version_no=41, plan_version_id=version)
    _insert_plan_row(conn, batch, version)
    assert scalar(conn, "SELECT count(*) FROM fact_plan_finance WHERE category_id IS NULL") == 1


def test_plan_category_must_belong_to_group(conn: Connection) -> None:
    version = insert_plan_version(conn, name="План с категорией")
    batch = insert_batch(conn, dataset_type="FIN_PLAN", version_no=42, plan_version_id=version)
    # Категория группы PROJECT в строке группы INCOME — составной FK отклоняет.
    assert_violation(
        conn,
        FOREIGN_KEY_VIOLATION,
        "INSERT INTO fact_plan_finance (plan_version_id, import_batch_id, period_id, group_id, "
        " category_id, amount_rub) "
        "VALUES (:version, :batch, 202601, :group_id, :category_id, 1.00)",
        version=version,
        batch=batch,
        group_id=group_id(conn, "INCOME"),
        category_id=category_id(conn, "MATERIALS"),
    )


def test_plan_group_level_rows_are_unique_with_null_category(conn: Connection) -> None:
    version = insert_plan_version(conn, name="План дубль")
    batch = insert_batch(conn, dataset_type="FIN_PLAN", version_no=43, plan_version_id=version)
    _insert_plan_row(conn, batch, version)
    # NULLS NOT DISTINCT: вторая строка уровня группы за тот же период запрещена.
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO fact_plan_finance (plan_version_id, import_batch_id, period_id, group_id, "
        " category_id, site_id, amount_rub) "
        "VALUES (:version, :batch, 202601, :group_id, NULL, NULL, 2000.00)",
        version=version,
        batch=batch,
        group_id=group_id(conn, "INCOME"),
    )


# --- Численность ---


def _insert_headcount(conn: Connection, batch: int, **overrides: object) -> None:
    params: dict[str, object] = {
        "batch": batch,
        "period_id": 202601,
        "group_id": personnel_group_id(conn, "RSIS"),
        "measure": "FACT",
        "value": None,
    }
    params.update(overrides)
    execute(
        conn,
        "INSERT INTO fact_headcount (import_batch_id, period_id, personnel_group_id, measure, "
        " value) VALUES (:batch, :period_id, :group_id, :measure, :value)",
        **params,
    )


def test_headcount_null_and_zero_are_different(conn: Connection) -> None:
    batch = insert_batch(conn, dataset_type="HEADCOUNT_FACT", version_no=51)
    _insert_headcount(conn, batch, period_id=202601, value=None)
    _insert_headcount(conn, batch, period_id=202602, value=0)
    assert scalar(conn, "SELECT count(*) FROM fact_headcount WHERE value IS NULL") == 1
    assert scalar(conn, "SELECT count(*) FROM fact_headcount WHERE value = 0") == 1
    assert scalar(conn, "SELECT count(*) FROM fact_headcount") == 2


def test_headcount_measure_is_restricted(conn: Connection) -> None:
    batch = insert_batch(conn, dataset_type="HEADCOUNT_FACT", version_no=52)
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO fact_headcount (import_batch_id, period_id, personnel_group_id, measure) "
        "VALUES (:batch, 202601, :group_id, 'FORECAST')",
        batch=batch,
        group_id=personnel_group_id(conn, "RSIS"),
    )


def test_headcount_value_cannot_be_negative(conn: Connection) -> None:
    batch = insert_batch(conn, dataset_type="HEADCOUNT_FACT", version_no=53)
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO fact_headcount (import_batch_id, period_id, personnel_group_id, measure, "
        " value) VALUES (:batch, 202601, :group_id, 'FACT', -1)",
        batch=batch,
        group_id=personnel_group_id(conn, "RSIS"),
    )


def test_headcount_row_is_unique(conn: Connection) -> None:
    batch = insert_batch(conn, dataset_type="HEADCOUNT_FACT", version_no=54)
    _insert_headcount(conn, batch, value=10)
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO fact_headcount (import_batch_id, period_id, personnel_group_id, measure, "
        " value) VALUES (:batch, 202601, :group_id, 'FACT', 11)",
        batch=batch,
        group_id=personnel_group_id(conn, "RSIS"),
    )


# --- Остаток и лимиты ---


def test_opening_balance_row_is_unique(conn: Connection) -> None:
    batch = insert_batch(
        conn, dataset_type="OPENING_BALANCE", version_no=61, period_from=202601, period_to=202601
    )
    execute(
        conn,
        "INSERT INTO fact_opening_balance (import_batch_id, year, balance_date, amount_rub) "
        "VALUES (:batch, 2026, '2026-01-01', 1.00)",
        batch=batch,
    )
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO fact_opening_balance (import_batch_id, year, balance_date, amount_rub) "
        "VALUES (:batch, 2026, '2026-01-01', 2.00)",
        batch=batch,
    )


def test_opening_balance_date_matches_year(conn: Connection) -> None:
    batch = insert_batch(
        conn, dataset_type="OPENING_BALANCE", version_no=62, period_from=202601, period_to=202601
    )
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO fact_opening_balance (import_batch_id, year, balance_date, amount_rub) "
        "VALUES (:batch, 2026, '2025-01-01', 1.00)",
        batch=batch,
    )


def test_limit_input_row_is_unique(conn: Connection) -> None:
    batch = insert_batch(
        conn, dataset_type="LIMITS_INPUT", version_no=63, period_from=202609, period_to=202609
    )
    article = limit_article_id(conn, "MATERIALS")
    execute(
        conn,
        "INSERT INTO fact_limit_input (import_batch_id, limit_article_id, as_of_date, budget_rub) "
        "VALUES (:batch, :article, '2026-09-07', 1.00)",
        batch=batch,
        article=article,
    )
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO fact_limit_input (import_batch_id, limit_article_id, as_of_date, budget_rub) "
        "VALUES (:batch, :article, '2026-09-07', 2.00)",
        batch=batch,
        article=article,
    )


def test_limit_mapping_forbids_duplicate_category_in_article(conn: Connection) -> None:
    article = limit_article_id(conn, "MATERIALS")
    category = category_id(conn, "MATERIALS")
    assert_violation(
        conn,
        EXCLUSION_VIOLATION,
        "INSERT INTO map_limit_article_category (limit_article_id, category_id, valid_from) "
        "VALUES (:article, :category, '2026-06-01')",
        article=article,
        category=category,
    )


def test_limit_mapping_forbids_same_category_in_two_articles(conn: Connection) -> None:
    assert_violation(
        conn,
        EXCLUSION_VIOLATION,
        "INSERT INTO map_limit_article_category (limit_article_id, category_id, valid_from) "
        "VALUES (:article, :category, '2026-06-01')",
        article=limit_article_id(conn, "EQUIPMENT"),
        category=category_id(conn, "MATERIALS"),
    )


# --- Маппинг статей источника: интервалы действия ---


def _insert_mapping(conn: Connection, **overrides: object) -> None:
    params: dict[str, object] = {
        "code": "2.1.1",
        "site_id": site_id(conn, "NTH"),
        "category_id": category_id(conn, "MATERIALS"),
        "share": 1,
        "split_rule_code": None,
        "split_rule_note": None,
        "valid_from": "2026-01-01",
        "valid_to": None,
    }
    params.update(overrides)
    execute(conn, INSERT_MAPPING, **params)


def test_mapping_valid_range_order(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_MAPPING,
        code="2.1.1",
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
        share=1,
        split_rule_code=None,
        split_rule_note=None,
        valid_from="2026-12-01",
        valid_to="2026-01-01",
    )


def test_mapping_overlap_is_rejected_although_unique_key_would_allow_it(conn: Connection) -> None:
    """UNIQUE(system, object, code, valid_from) такой дубль не поймал бы: даты начала разные."""
    _insert_mapping(conn, valid_from="2026-01-01", valid_to=None)
    # Разные valid_from — уникальный ключ по дате начала не сработал бы.
    assert (
        scalar(
            conn,
            "SELECT count(*) FROM map_source_article "
            "WHERE source_code = '2.1.1' AND valid_from = '2026-06-01'",
        )
        == 0
    )
    assert_violation(
        conn,
        EXCLUSION_VIOLATION,
        INSERT_MAPPING,
        code="2.1.1",
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "EQUIPMENT"),
        share=1,
        split_rule_code=None,
        split_rule_note=None,
        valid_from="2026-06-01",
        valid_to=None,
    )


def test_mapping_adjacent_intervals_are_allowed(conn: Connection) -> None:
    _insert_mapping(conn, valid_from="2026-01-01", valid_to="2026-06-30")
    _insert_mapping(
        conn, category_id=category_id(conn, "EQUIPMENT"), valid_from="2026-07-01", valid_to=None
    )
    assert scalar(conn, "SELECT count(*) FROM map_source_article WHERE source_code = '2.1.1'") == 2


def test_mapping_explicit_split_is_allowed(conn: Connection) -> None:
    _insert_mapping(
        conn,
        share="0.5",
        split_rule_code="SPLIT_2026",
        split_rule_note="Распределение по решению бизнеса",
    )
    _insert_mapping(
        conn,
        category_id=category_id(conn, "EQUIPMENT"),
        share="0.5",
        split_rule_code="SPLIT_2026",
        split_rule_note="Распределение по решению бизнеса",
    )
    assert scalar(conn, "SELECT count(*) FROM map_source_article WHERE source_code = '2.1.1'") == 2


def test_mapping_split_and_single_rule_cannot_overlap(conn: Connection) -> None:
    _insert_mapping(
        conn,
        share="0.5",
        split_rule_code="SPLIT_2026",
        split_rule_note="Распределение",
    )
    assert_violation(
        conn,
        EXCLUSION_VIOLATION,
        INSERT_MAPPING,
        code="2.1.1",
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "EQUIPMENT"),
        share=1,
        split_rule_code=None,
        split_rule_note=None,
        valid_from="2026-01-01",
        valid_to=None,
    )


def test_mapping_split_cannot_repeat_category(conn: Connection) -> None:
    _insert_mapping(
        conn, share="0.5", split_rule_code="SPLIT_2026", split_rule_note="Распределение"
    )
    assert_violation(
        conn,
        EXCLUSION_VIOLATION,
        INSERT_MAPPING,
        code="2.1.1",
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
        share="0.5",
        split_rule_code="SPLIT_2026",
        split_rule_note="Распределение",
        valid_from="2026-01-01",
        valid_to=None,
    )


def test_mapping_partial_share_requires_split_rule(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_MAPPING,
        code="2.1.2",
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
        share="0.5",
        split_rule_code=None,
        split_rule_note=None,
        valid_from="2026-01-01",
        valid_to=None,
    )


def test_mapping_full_share_forbids_split_rule(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_MAPPING,
        code="2.1.3",
        site_id=site_id(conn, "NTH"),
        category_id=category_id(conn, "MATERIALS"),
        share=1,
        split_rule_code="SPLIT_2026",
        split_rule_note="Распределение",
        valid_from="2026-01-01",
        valid_to=None,
    )


# --- Пользователи и сессии ---


def _insert_user(conn: Connection, email: str) -> int:
    return scalar(
        conn, "INSERT INTO app_user (email) VALUES (:email) RETURNING user_id", email=email
    )


def test_user_email_must_be_lowercase(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO app_user (email) VALUES ('User@Example.Test')",
    )


def test_user_email_is_unique(conn: Connection) -> None:
    _insert_user(conn, "user@example.test")
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO app_user (email) VALUES ('user@example.test')",
    )


def test_user_role_membership_is_unique(conn: Connection) -> None:
    user = _insert_user(conn, "member@example.test")
    role = scalar(conn, "SELECT role_id FROM role WHERE code = 'ADMIN'")
    execute(
        conn,
        "INSERT INTO user_role (user_id, role_id) VALUES (:user, :role)",
        user=user,
        role=role,
    )
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO user_role (user_id, role_id) VALUES (:user, :role)",
        user=user,
        role=role,
    )


def test_session_auth_method_and_token_uniqueness(conn: Connection) -> None:
    user = _insert_user(conn, "session@example.test")
    execute(
        conn,
        "INSERT INTO user_session (user_id, token_hash, auth_method, expires_at) "
        "VALUES (:user, 'hash-1', 'OTP', now() + interval '3 days')",
        user=user,
    )
    assert_violation(
        conn,
        UNIQUE_VIOLATION,
        "INSERT INTO user_session (user_id, token_hash, auth_method, expires_at) "
        "VALUES (:user, 'hash-1', 'DEV_LOGIN', now() + interval '3 days')",
        user=user,
    )
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO user_session (user_id, token_hash, auth_method, expires_at) "
        "VALUES (:user, 'hash-2', 'PASSWORD', now() + interval '3 days')",
        user=user,
    )


def test_otp_expires_after_creation(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        "INSERT INTO auth_otp (email, code_hash, created_at, expires_at) "
        "VALUES ('otp@example.test', 'hash', now(), now() - interval '1 minute')",
    )
