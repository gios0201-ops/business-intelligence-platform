# Modified for the Nova BI demo edition. See NOTICE.
"""Инвариант D81 после фазы 2.3B (D114, D117).

* `LIMITS_ACTUAL_SNAPSHOT` по-прежнему не применяется ни одним штатным путём: факт лимитов
  считается из финансового факта, снимок источником расчёта не становится;
* `LIMITS_INPUT` применяется, но только из шаблона Excel v2: исторические батчи legacy-книги
  (`import_records`, источник не `EXCEL`) отклоняются тем же сервисным слоем.

Загрузка, разбор и проверка разрешены для обоих наборов.
"""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.cli import __main__ as cli
from app.services.imports.application.import_service import (
    APPLY_PENDING_CONFIRMATION,
    APPLY_TEMPLATE_ONLY,
    ApplyNotAllowedError,
    ImportService,
    PlanVersionRequest,
)
from tests.integration.imports_helpers import (
    ARTICLE_MATERIALS,
    GROUP_INCOME,
    PERSONNEL_WORKERS,
    active_batch,
    batch_status,
    count_rows,
    fact_row,
    headcount_row,
    plan_row,
    references_of,
    write_workbook,
)

# Год загрузки лимитов задаёт пользователь, а не файл (D145): в строках его нет.
LIMITS_YEAR = 2026
LIMIT_ROWS: dict[str, list[dict[str, Any]]] = {
    "LIMITS_INPUT": [{"article": ARTICLE_MATERIALS, "budget": 12}],
    "LIMITS_ACTUAL_SNAPSHOT": [
        {
            "year": 2026,
            "as_of_date": date(2026, 9, 7),
            "article": ARTICLE_MATERIALS,
            "actual_year": 3,
        }
    ],
}
LIMIT_TABLES = ("fact_limit_input", "fact_gge_limit_input", "fact_limit_actual_snapshot")
SNAPSHOT = "LIMITS_ACTUAL_SNAPSHOT"


def assert_limits_not_applied(engine: Engine, batch_id: int) -> None:
    assert batch_status(engine, batch_id) == "VALIDATED"
    for table in LIMIT_TABLES:
        assert count_rows(engine, table) == 0, table
    assert count_rows(engine, "dataset_version_active") == 0
    assert count_rows(engine, "dataset_version_log") == 0
    with engine.connect() as connection:
        actions = (
            connection.execute(
                text("SELECT action FROM audit_log WHERE entity_id = :id ORDER BY id"),
                {"id": str(batch_id)},
            )
            .scalars()
            .all()
        )
    assert actions == ["IMPORT_VALIDATED"]


def test_policy_covers_exactly_the_limit_datasets() -> None:
    assert APPLY_PENDING_CONFIRMATION == frozenset({SNAPSHOT})
    assert APPLY_TEMPLATE_ONLY == frozenset({"LIMITS_INPUT"})


# --- A / B: сервис -------------------------------------------------------------------------


def test_service_import_with_apply_rejects_snapshot(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    path = write_workbook(tmp_path, SNAPSHOT, references_of(clean_db), LIMIT_ROWS[SNAPSHOT])

    with pytest.raises(ApplyNotAllowedError) as refused:
        import_service.import_file(path)

    assert refused.value.reason == ApplyNotAllowedError.PENDING_CONFIRMATION
    assert refused.value.dataset_type == SNAPSHOT
    assert_limits_not_applied(clean_db, refused.value.batch_id)


def test_service_apply_of_validated_snapshot_is_rejected(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    path = write_workbook(tmp_path, SNAPSHOT, references_of(clean_db), LIMIT_ROWS[SNAPSHOT])
    outcome = import_service.import_file(path, apply=False)

    with pytest.raises(ApplyNotAllowedError):
        import_service.apply_validated_batch(outcome.batch_id, actor_email=None)

    assert_limits_not_applied(clean_db, outcome.batch_id)


def test_limits_input_template_is_applied_by_service(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    path = write_workbook(
        tmp_path, "LIMITS_INPUT", references_of(clean_db), LIMIT_ROWS["LIMITS_INPUT"]
    )

    outcome = import_service.import_file(path, limits_year=LIMITS_YEAR)

    assert (outcome.status, outcome.applied) == ("APPLIED", True)
    assert count_rows(clean_db, "fact_limit_input") == 1
    assert active_batch(clean_db, "LIMITS_INPUT", 202601) == outcome.batch_id


# --- E: загрузка и проверка разрешены ---------------------------------------------------------


@pytest.mark.parametrize("dataset_type", sorted(LIMIT_ROWS))
def test_limits_upload_and_validation_remain_allowed(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    storage_dir: Path,
    dataset_type: str,
) -> None:
    path = write_workbook(tmp_path, dataset_type, references_of(clean_db), LIMIT_ROWS[dataset_type])

    outcome = import_service.import_file(path, apply=False, limits_year=LIMITS_YEAR)

    assert (outcome.status, outcome.applied) == ("VALIDATED", False)
    assert not outcome.validation.has_errors
    assert (storage_dir / outcome.storage_key).is_file()
    assert_limits_not_applied(clean_db, outcome.batch_id)


# --- D: CLI --------------------------------------------------------------------------------------


def test_generic_cli_import_of_snapshot_fails_without_applying(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "build_service", lambda: import_service)
    path = write_workbook(tmp_path, SNAPSHOT, references_of(clean_db), LIMIT_ROWS[SNAPSHOT])

    code = cli.main(["import-file", "--file", str(path), "--dataset", SNAPSHOT])

    output = capsys.readouterr().out
    assert code == cli.EXIT_FAILED != cli.EXIT_OK
    assert "Применение запрещено" in output
    assert "факт лимитов считается из финансового факта" in output
    assert "Данные НЕ применены" in output
    with clean_db.connect() as connection:
        batch_id = connection.execute(text("SELECT batch_id FROM import_batch")).scalar_one()
    assert_limits_not_applied(clean_db, batch_id)


# --- G: остальные наборы применяются как раньше --------------------------------------------------


@pytest.mark.parametrize(
    ("dataset_type", "rows", "plan_version", "period"),
    [
        ("FIN_FACT", [fact_row(date(2026, 4, 10))], None, 202604),
        (
            "FIN_PLAN",
            [plan_row(date(2026, 4, 1), GROUP_INCOME, 5)],
            PlanVersionRequest(code="POLICY_PLAN_2026", name="План проверки политики"),
            202604,
        ),
        (
            "HEADCOUNT_PLAN",
            [headcount_row(date(2026, 4, 1), PERSONNEL_WORKERS, value=3)],
            None,
            202604,
        ),
        (
            "HEADCOUNT_FACT",
            [headcount_row(date(2026, 4, 1), PERSONNEL_WORKERS, value=2)],
            None,
            202604,
        ),
        ("OPENING_BALANCE", [{"year": 2026, "amount": "1,5"}], None, 202601),
    ],
)
def test_other_datasets_are_applied_without_regression(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    dataset_type: str,
    rows: list[dict[str, Any]],
    plan_version: PlanVersionRequest | None,
    period: int,
) -> None:
    path = write_workbook(tmp_path, dataset_type, references_of(clean_db), rows)

    outcome = import_service.import_file(path, plan_version=plan_version)

    assert (outcome.status, outcome.applied) == ("APPLIED", True)
    assert active_batch(clean_db, dataset_type, period, outcome.plan_version_id) == outcome.batch_id
