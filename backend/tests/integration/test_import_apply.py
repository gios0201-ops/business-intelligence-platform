# Modified for the Nova BI demo edition. See NOTICE.
"""Применение загрузок: бизнес-строки, счётчики, хранилище, статусы периодов."""

import hashlib
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.services.imports import errors
from app.services.imports.application.import_service import (
    ApplyNotAllowedError,
    ImportRejected,
    ImportService,
    PlanVersionRequest,
)
from app.services.imports.application.storage import LocalFileStorage
from app.services.imports.templates import spec
from tests.integration.conftest import TEST_LIMITS
from tests.integration.imports_helpers import (
    ARTICLE_EQUIPMENT,
    ARTICLE_MATERIALS,
    CATEGORY_FUEL,
    CATEGORY_MATERIALS,
    CATEGORY_SALARY,
    GROUP_INCOME,
    GROUP_PAYROLL,
    PERSONNEL_RSIS,
    PERSONNEL_WORKERS,
    SITE_CENTER,
    batch_status,
    count_rows,
    fact_row,
    headcount_row,
    period_status,
    plan_row,
    references_of,
    set_period_status,
    write_workbook,
)

FACT_TABLES = (
    "fact_finance",
    "fact_plan_finance",
    "fact_opening_balance",
    "fact_headcount",
    "fact_limit_input",
    "fact_limit_actual_snapshot",
)


def assert_no_business_rows(engine: Engine) -> None:
    for table in FACT_TABLES:
        assert count_rows(engine, table) == 0, table


# --- успешное применение -------------------------------------------------------


def test_valid_fin_fact_is_applied(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, storage_dir: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        fact_row(date(2026, 2, 10), CATEGORY_FUEL, 1.5),
        fact_row(date(2026, 2, 20), CATEGORY_MATERIALS, "0,25", site=SITE_CENTER),
    ]
    path = write_workbook(tmp_path, "FIN_FACT", references, rows)

    outcome = import_service.import_file(path, expected_dataset_type="FIN_FACT")

    assert outcome.applied
    assert outcome.status == "APPLIED"
    assert outcome.version_no == 1
    assert outcome.unit == spec.UNIT_MLN_RUB
    assert outcome.covered_periods == (202602,)
    assert outcome.rows == {"total": 2, "valid": 2, "rejected": 0, "ignored_empty": 0}
    assert count_rows(clean_db, "fact_finance") == 2

    with clean_db.connect() as connection:
        stored = connection.execute(
            text(
                "SELECT amount_rub, period_id, shift_rule, site_source, source_row, source_ref "
                "FROM fact_finance ORDER BY source_row"
            )
        ).all()
        unit = connection.execute(
            text("SELECT unit FROM import_batch WHERE batch_id = :id"),
            {"id": outcome.batch_id},
        ).scalar_one()

    assert unit == spec.UNIT_MLN_RUB
    assert stored[0].amount_rub == Decimal("1500000.00")
    assert stored[1].amount_rub == Decimal("250000.00")
    assert stored[0].period_id == 202602
    assert stored[0].shift_rule == 0
    assert stored[0].site_source == "CATEGORY_DEFAULT"
    assert stored[1].site_source == "EXPLICIT"
    assert stored[0].source_ref.startswith(spec.FIN_FACT.sheet_title)


def test_sha256_matches_original_bytes_and_file_is_stored(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, storage_dir: Path
) -> None:
    references = references_of(clean_db)
    path = write_workbook(tmp_path, "FIN_FACT", references, [fact_row(date(2026, 3, 5))])
    expected = hashlib.sha256(path.read_bytes()).hexdigest()

    outcome = import_service.import_file(path)

    assert outcome.file_sha256 == expected
    assert len(outcome.file_sha256) == 64 and outcome.file_sha256.islower()
    storage = LocalFileStorage(storage_dir)
    assert storage.exists(outcome.storage_key)
    assert storage.read(outcome.storage_key) == path.read_bytes()
    # В БД хранится относительный ключ, а не абсолютный путь.
    assert not outcome.storage_key.startswith("/")
    assert outcome.storage_key.startswith("2026/FIN_FACT/")


def test_amount_conversion_is_exact_to_kopecks(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        fact_row(date(2026, 4, 1), CATEGORY_FUEL, "0,000001"),
        fact_row(date(2026, 4, 2), CATEGORY_FUEL, "0,000000005"),
        fact_row(date(2026, 4, 3), CATEGORY_FUEL, "284,123789"),
    ]
    path = write_workbook(tmp_path, "FIN_FACT", references, rows)

    import_service.import_file(path)

    with clean_db.connect() as connection:
        amounts = (
            connection.execute(text("SELECT amount_rub FROM fact_finance ORDER BY source_row"))
            .scalars()
            .all()
        )
    assert amounts == [Decimal("1.00"), Decimal("0.01"), Decimal("284123789.00")]


def test_duplicate_file_is_warning_not_rejection(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    path = write_workbook(tmp_path, "FIN_FACT", references, [fact_row(date(2026, 5, 5))])

    first = import_service.import_file(path)
    second = import_service.import_file(path)

    assert first.applied and second.applied
    assert second.duplicate_of == (first.batch_id,)
    assert errors.DUPLICATE_FILE in second.validation.codes()


# --- отказы валидации ----------------------------------------------------------


def test_validation_failure_writes_no_business_rows(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, storage_dir: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        fact_row(date(2026, 2, 10), CATEGORY_FUEL, 1.0),
        fact_row(date(2026, 2, 11), "Нет такой категории", 2.0),
    ]
    path = write_workbook(tmp_path, "FIN_FACT", references, rows)

    outcome = import_service.import_file(path)

    assert not outcome.applied
    assert outcome.status == "VALIDATION_FAILED"
    assert_no_business_rows(clean_db)
    assert count_rows(clean_db, "dataset_version_active") == 0

    with clean_db.connect() as connection:
        codes = (
            connection.execute(
                text("SELECT error_code FROM import_error WHERE batch_id = :id"),
                {"id": outcome.batch_id},
            )
            .scalars()
            .all()
        )
    assert errors.UNKNOWN_CATEGORY in codes
    # Оригинал неудачной загрузки сохраняется для разбора и связан с батчем.
    assert LocalFileStorage(storage_dir).exists(outcome.storage_key)


def test_single_bad_row_rejects_whole_file(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    rows = [fact_row(date(2026, 2, day), CATEGORY_FUEL, 1.0) for day in range(1, 6)]
    rows[3] = fact_row(date(2026, 2, 4), CATEGORY_FUEL, "не число")
    path = write_workbook(tmp_path, "FIN_FACT", references, rows)

    outcome = import_service.import_file(path)

    assert outcome.status == "VALIDATION_FAILED"
    assert count_rows(clean_db, "fact_finance") == 0


def test_repeated_fact_rows_are_kept_with_warning(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    row = fact_row(date(2026, 6, 15), CATEGORY_FUEL, 2.0)
    path = write_workbook(tmp_path, "FIN_FACT", references, [row, dict(row)])

    outcome = import_service.import_file(path)

    assert outcome.applied
    assert errors.DUPLICATE_ROW in outcome.validation.codes()
    assert count_rows(clean_db, "fact_finance") == 2


def test_duplicate_key_in_headcount_fails(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        headcount_row(date(2026, 3, 1), PERSONNEL_WORKERS, value=10),
        headcount_row(date(2026, 3, 1), PERSONNEL_WORKERS, value=11),
    ]
    path = write_workbook(tmp_path, "HEADCOUNT_FACT", references, rows)

    outcome = import_service.import_file(path)

    assert outcome.status == "VALIDATION_FAILED"
    assert errors.DUPLICATE_ROW in outcome.validation.codes()
    assert count_rows(clean_db, "fact_headcount") == 0


def test_limits_with_two_as_of_dates_fail(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        {"as_of_date": date(2026, 9, 7), "article": ARTICLE_MATERIALS, "budget": 10},
        {"as_of_date": date(2026, 3, 1), "article": ARTICLE_EQUIPMENT, "budget": 20},
    ]
    path = write_workbook(tmp_path, "LIMITS_INPUT", references, rows, version=2)

    outcome = import_service.import_file(path)

    assert outcome.status == "VALIDATION_FAILED"
    assert errors.MIXED_AS_OF_DATE in outcome.validation.codes()
    assert count_rows(clean_db, "fact_limit_input") == 0


def test_empty_file_is_rejected_without_batch(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    path = write_workbook(tmp_path, "FIN_FACT", references, [])

    with pytest.raises(ImportRejected) as exc_info:
        import_service.import_file(path)

    codes = {issue.code for issue in exc_info.value.issues}
    assert errors.EMPTY_DATA in codes
    assert count_rows(clean_db, "import_batch") == 0
    assert_no_business_rows(clean_db)


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (b"not a workbook at all", errors.FILE_NOT_XLSX),
        (b"x" * (TEST_LIMITS.max_file_size_bytes + 1), errors.FILE_TOO_LARGE),
    ],
)
def test_unsafe_files_are_rejected_before_any_write(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    payload: bytes,
    expected_code: str,
) -> None:
    path = tmp_path / "broken.xlsx"
    path.write_bytes(payload)

    with pytest.raises(ImportRejected) as exc_info:
        import_service.import_file(path)

    assert expected_code in {issue.code for issue in exc_info.value.issues}
    assert count_rows(clean_db, "import_batch") == 0


def test_row_limit_rejects_large_file(clean_db: Engine, tmp_path: Path, storage_dir: Path) -> None:
    from app.services.imports.application.safety import SafetyLimits

    service = ImportService(
        engine=clean_db,
        file_storage=LocalFileStorage(storage_dir),
        limits=SafetyLimits(
            max_file_size_bytes=TEST_LIMITS.max_file_size_bytes,
            max_uncompressed_size_bytes=TEST_LIMITS.max_uncompressed_size_bytes,
            max_rows=3,
        ),
    )
    references = references_of(clean_db)
    rows = [fact_row(date(2026, 7, day), CATEGORY_FUEL, 1.0) for day in range(1, 6)]
    path = write_workbook(tmp_path, "FIN_FACT", references, rows)

    outcome = service.import_file(path)

    assert outcome.status == "VALIDATION_FAILED"
    assert errors.TOO_MANY_ROWS in outcome.validation.codes()
    assert count_rows(clean_db, "fact_finance") == 0


# --- прочие наборы данных ------------------------------------------------------


def test_headcount_keeps_null_and_zero_apart(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        headcount_row(date(2026, 3, 1), PERSONNEL_WORKERS, value=0),
        headcount_row(date(2026, 3, 1), PERSONNEL_RSIS),
    ]
    path = write_workbook(tmp_path, "HEADCOUNT_PLAN", references, rows)

    outcome = import_service.import_file(path, expected_dataset_type="HEADCOUNT_PLAN")

    assert outcome.applied
    assert outcome.unit == spec.UNIT_COUNT
    with clean_db.connect() as connection:
        values = connection.execute(
            text(
                "SELECT p.code, f.value, f.measure FROM fact_headcount f "
                "JOIN dim_personnel_group p ON p.personnel_group_id = f.personnel_group_id "
                "ORDER BY p.code"
            )
        ).all()
        unit = connection.execute(
            text("SELECT unit FROM import_batch WHERE batch_id = :id"),
            {"id": outcome.batch_id},
        ).scalar_one()

    by_code = {row.code: row for row in values}
    assert unit == spec.UNIT_COUNT
    assert by_code["RSIS"].value is None
    assert by_code["WORKERS"].value == Decimal("0.00")
    assert {row.measure for row in values} == {"PLAN"}


def test_plan_requires_version_and_creates_it(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    rows = [
        plan_row(date(2026, 1, 1), GROUP_INCOME, 10),
        plan_row(date(2026, 1, 1), GROUP_PAYROLL, 4, category=CATEGORY_SALARY),
    ]
    path = write_workbook(tmp_path, "FIN_PLAN", references, rows)

    with pytest.raises(ImportRejected):
        import_service.import_file(path)

    outcome = import_service.import_file(
        path,
        plan_version=PlanVersionRequest(code="BUDGET_2026_V1", name="Бюджет 2026", activate=True),
    )

    assert outcome.applied
    assert outcome.plan_version_id is not None
    with clean_db.connect() as connection:
        version = connection.execute(
            text("SELECT year, name, status FROM plan_version WHERE plan_version_id = :id"),
            {"id": outcome.plan_version_id},
        ).one()
        group_level = connection.execute(
            text("SELECT count(*) FROM fact_plan_finance WHERE category_id IS NULL")
        ).scalar_one()
    assert (version.year, version.name, version.status) == (2026, "Бюджет 2026", "ACTIVE")
    assert group_level == 1


def test_opening_balance_and_limits_input_apply_but_snapshot_stays_validated(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    balance = write_workbook(
        tmp_path,
        "OPENING_BALANCE",
        references,
        [{"year": 2026, "amount": "284,123789"}],
        name="balance.xlsx",
    )
    limits = write_workbook(
        tmp_path,
        "LIMITS_INPUT",
        references,
        # Текущая версия шаблона: год загрузки задаётся явно (D145).
        [{"article": ARTICLE_MATERIALS, "budget": 12}],
        name="limits.xlsx",
    )
    snapshot = write_workbook(
        tmp_path,
        "LIMITS_ACTUAL_SNAPSHOT",
        references,
        [
            {
                "year": 2026,
                "as_of_date": date(2026, 9, 7),
                "article": ARTICLE_MATERIALS,
                "actual_year": 3,
            }
        ],
        name="snapshot.xlsx",
    )

    balance_outcome = import_service.import_file(balance)
    limits_outcome = import_service.import_file(limits, limits_year=2026)
    # Снимок разбирается и проверяется, но применение запрещено инвариантом D81 (D114).
    with pytest.raises(ApplyNotAllowedError) as refused:
        import_service.import_file(snapshot)

    assert balance_outcome.applied
    assert balance_outcome.covered_periods == (202601,)
    assert limits_outcome.applied and limits_outcome.covered_periods == (202601,)
    assert batch_status(clean_db, refused.value.batch_id) == "VALIDATED"
    assert count_rows(clean_db, "fact_limit_input") == 1
    assert count_rows(clean_db, "fact_limit_actual_snapshot") == 0
    with clean_db.connect() as connection:
        stored = connection.execute(
            text("SELECT balance_date, amount_rub, is_confirmed FROM fact_opening_balance")
        ).one()
    assert stored.balance_date == date(2026, 1, 1)
    assert stored.amount_rub == Decimal("284123789.00")
    # Подтверждение остатка вручную не выставляется (D14.b).
    assert stored.is_confirmed is False


# --- статусы периодов ----------------------------------------------------------


def test_applied_fact_opens_period_but_never_closes_it(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    path = write_workbook(tmp_path, "FIN_FACT", references, [fact_row(date(2026, 2, 10))])

    outcome = import_service.import_file(path)

    assert outcome.opened_periods == (202602,)
    assert period_status(clean_db, "FIN_FACT", 202602) == "OPEN"


def test_plan_import_does_not_touch_fact_period_status(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    path = write_workbook(
        tmp_path, "FIN_PLAN", references, [plan_row(date(2026, 2, 1), GROUP_INCOME, 5)]
    )

    outcome = import_service.import_file(
        path, plan_version=PlanVersionRequest(code="PLAN_2026_V1", name="План 2026")
    )

    assert outcome.applied
    assert outcome.opened_periods == ()
    assert period_status(clean_db, "FIN_FACT", 202602) == "NO_DATA"
    assert count_rows(clean_db, "period_data_status") == 0


def test_headcount_fact_status_is_independent_from_fin_fact(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    path = write_workbook(
        tmp_path,
        "HEADCOUNT_FACT",
        references,
        [headcount_row(date(2026, 2, 1), PERSONNEL_WORKERS, value=12)],
    )

    import_service.import_file(path)

    assert period_status(clean_db, "HEADCOUNT_FACT", 202602) == "OPEN"
    assert period_status(clean_db, "FIN_FACT", 202602) == "NO_DATA"


def test_closed_period_rejects_import(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    with clean_db.begin() as connection:
        set_period_status(connection, "FIN_FACT", 202602, "CLOSED")
    references = references_of(clean_db)
    path = write_workbook(tmp_path, "FIN_FACT", references, [fact_row(date(2026, 2, 10))])

    outcome = import_service.import_file(path)

    assert not outcome.applied
    assert outcome.status == "CANCELLED"
    assert errors.PERIOD_CLOSED in outcome.validation.codes()
    assert count_rows(clean_db, "fact_finance") == 0
    assert count_rows(clean_db, "dataset_version_active") == 0
    assert period_status(clean_db, "FIN_FACT", 202602) == "CLOSED"
    assert batch_status(clean_db, outcome.batch_id) == "CANCELLED"
