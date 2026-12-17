# Modified for the Nova BI demo edition. See NOTICE.
"""Admin workflow загрузок поверх сервиса импорта (этап 11, D78–D83).

Загрузка без применения, дубликаты, применение проверенной загрузки с повторной проверкой,
запрет применения лимитов, закрытые периоды, цепочка отката, история и сводка.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import event, text

from app.services.imports import errors
from app.services.imports.admin.errors import (
    ImportFileRejectedError,
    ImportFileTooLargeError,
    ImportFileTypeUnsupportedError,
    ImportRollbackNotAllowedError,
)
from app.services.imports.admin.service import AdminImportService
from app.services.imports.application import import_service as import_service_module
from app.services.imports.application.import_service import (
    ApplyNotAllowedError,
    BatchHasErrorsError,
    BatchNotApplicableError,
    BatchNotFoundError,
    DuplicateImportError,
    PlanVersionRequest,
    StoredFileMismatchError,
)
from app.services.imports.application.periods import ClosedPeriodError
from app.services.imports.application.rollback import NotLatestVersionError
from app.services.imports.application.storage import LocalFileStorage
from app.services.imports.templates.parser import ParseResult
from tests.integration.imports_admin_helpers import (
    YEAR,
    Workflow,
    audit_actions,
    fact_rows,
    stored_files,
)
from tests.integration.imports_helpers import (
    ARTICLE_MATERIALS,
    CATEGORY_FUEL,
    CATEGORY_SALARY,
    GROUP_INCOME,
    GROUP_PAYROLL,
    PERSONNEL_RSIS,
    PERSONNEL_WORKERS,
    SITE_CENTER,
    active_batch,
    batch_status,
    count_rows,
    fact_row,
    headcount_row,
    period_status,
    plan_row,
    set_period_status,
)

JAN, FEB, MAR = YEAR * 100 + 1, YEAR * 100 + 2, YEAR * 100 + 3


def group_line(details: Any, label: str) -> tuple[Decimal | None, int]:
    line = next(line for line in details.summary.lines if line.label == label)
    return line.amount_rub, line.values


# --- загрузка без применения ------------------------------------------------------------


def test_upload_validates_and_stores_but_never_applies(workflow: Workflow) -> None:
    rows = [
        fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 1.5),
        fact_row(date(YEAR, 2, 11), CATEGORY_SALARY, "0,25"),
        fact_row(date(YEAR, 2, 12), CATEGORY_FUEL, 2),
    ]

    details = workflow.upload("FIN_FACT", rows, file_name="Факт февраль.xlsx")

    item = details.item
    assert item.status == "VALIDATED"
    assert (item.source_system, item.original_filename) == ("EXCEL", "Факт февраль.xlsx")
    assert (item.period_from, item.period_to, item.year) == (JAN, FEB, YEAR)
    assert (item.rows_total, item.rows_valid, item.rows_rejected) == (3, 3, 0)
    assert (item.errors, item.warnings) == (0, 0)
    assert item.created_by == workflow.actor.email
    assert details.can_apply and details.apply_block_reason is None
    assert not details.can_rollback and details.rollback_block_reason == "STATUS"
    assert details.summary is not None
    assert details.summary.periods == (JAN, FEB)
    assert details.summary.total_amount_rub == Decimal("3750000.00")
    assert details.replaced_versions == ()
    assert details.active_periods == ()
    # Ничего не применено: строк, активных версий и статусов периодов нет.
    assert count_rows(workflow.engine, "fact_finance") == 0
    assert count_rows(workflow.engine, "dataset_version_active") == 0
    assert count_rows(workflow.engine, "period_data_status") == 0
    assert audit_actions(workflow.engine) == [
        ("IMPORT_VALIDATED", str(item.batch_id), workflow.admin_id)
    ]
    names = sorted(path.name for path in stored_files(workflow.storage_dir))
    assert names == ["original.xlsx", "preview-summary.json"]


def test_upload_with_errors_is_failed_without_summary(workflow: Workflow) -> None:
    rows = [fact_row(date(YEAR, 2, 10)), fact_row(date(YEAR, 2, 11), "Нет такой категории")]

    details = workflow.upload("FIN_FACT", rows)

    assert details.item.status == "VALIDATION_FAILED"
    assert (details.item.rows_valid, details.item.rows_rejected) == (1, 1)
    assert details.item.errors == 1
    assert (details.can_apply, details.apply_block_reason) == (False, "HAS_ERRORS")
    assert details.summary is None
    [issue] = [issue for issue in details.issues if issue.severity == "ERROR"]
    assert issue.code == errors.UNKNOWN_CATEGORY
    assert (issue.row, issue.column, issue.value) == (3, "Категория", "Нет такой категории")
    assert [path.name for path in stored_files(workflow.storage_dir)] == ["original.xlsx"]
    with pytest.raises(BatchHasErrorsError):
        workflow.apply(details.item.batch_id)
    assert batch_status(workflow.engine, details.item.batch_id) == "VALIDATION_FAILED"


def test_files_rejected_before_batch_leave_nothing(workflow: Workflow) -> None:
    fact = workflow.workbook("FIN_FACT", fact_rows(2))

    with pytest.raises(ImportFileTypeUnsupportedError) as not_xlsx:
        workflow.upload("FIN_FACT", payload=b"date;amount\n2027-02-01;1\n")
    with pytest.raises(ImportFileRejectedError) as mismatch:
        workflow.upload("HEADCOUNT_FACT", payload=fact)
    with pytest.raises(ImportFileRejectedError) as empty:
        workflow.upload("FIN_FACT", [])
    small = AdminImportService(
        workflow.engine,
        workflow.imports,
        LocalFileStorage(workflow.storage_dir),
        max_file_size_bytes=1024,
    )
    with pytest.raises(ImportFileTooLargeError):
        small.upload(workflow.actor, payload=fact, file_name="big.xlsx", dataset_type="FIN_FACT")

    assert [issue.code for issue in not_xlsx.value.issues] == [errors.FILE_NOT_XLSX]
    assert errors.DATASET_TYPE_MISMATCH in {issue.code for issue in mismatch.value.issues}
    assert errors.EMPTY_DATA in {issue.code for issue in empty.value.issues}
    assert count_rows(workflow.engine, "import_batch") == 0
    assert stored_files(workflow.storage_dir) == []


# --- дубликаты ------------------------------------------------------------------------------


def test_duplicate_upload_returns_existing_batch_without_new_files(workflow: Workflow) -> None:
    payload = workflow.workbook("FIN_FACT", fact_rows(2))
    first = workflow.upload("FIN_FACT", payload=payload)
    files = stored_files(workflow.storage_dir)

    with pytest.raises(DuplicateImportError) as validated:
        workflow.upload("FIN_FACT", payload=payload, file_name="copy.xlsx")
    workflow.apply(first.item.batch_id)
    with pytest.raises(DuplicateImportError) as applied:
        workflow.upload("FIN_FACT", payload=payload)

    assert validated.value.batch_id == applied.value.batch_id == first.item.batch_id
    assert count_rows(workflow.engine, "import_batch") == 1
    assert stored_files(workflow.storage_dir) == files


def test_same_file_can_be_uploaded_again_after_rollback_or_failure(workflow: Workflow) -> None:
    payload = workflow.workbook("FIN_FACT", fact_rows(2))
    first = workflow.upload("FIN_FACT", payload=payload)
    workflow.apply(first.item.batch_id)
    workflow.service.rollback(workflow.actor, first.item.batch_id, reason="ошибочная загрузка")
    failed = workflow.workbook("FIN_FACT", [*fact_rows(3), fact_row(date(YEAR, 3, 2), "Нет такой")])
    workflow.upload("FIN_FACT", payload=failed)

    again = workflow.upload("FIN_FACT", payload=payload)
    failed_again = workflow.upload("FIN_FACT", payload=failed)

    assert again.item.status == "VALIDATED"
    assert again.item.warnings == 1
    assert [issue.code for issue in again.issues] == [errors.DUPLICATE_FILE]
    assert failed_again.item.status == "VALIDATION_FAILED"


def test_concurrent_uploads_of_one_file_create_one_batch(workflow: Workflow) -> None:
    payload = workflow.workbook("FIN_FACT", fact_rows(1, 2, 3))

    def upload() -> Any:
        try:
            return workflow.upload("FIN_FACT", payload=payload)
        except DuplicateImportError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in [pool.submit(upload) for _ in range(2)]]

    created = [result for result in results if not isinstance(result, DuplicateImportError)]
    duplicates = [result for result in results if isinstance(result, DuplicateImportError)]
    assert len(created) == 1 and len(duplicates) == 1
    assert duplicates[0].batch_id == created[0].item.batch_id
    assert count_rows(workflow.engine, "import_batch") == 1
    assert len(stored_files(workflow.storage_dir)) == 2


# --- применение ----------------------------------------------------------------------------------


def test_apply_replaces_only_covered_periods_and_records_actor(workflow: Workflow) -> None:
    batch_a = workflow.applied("FIN_FACT", fact_rows(1, 2, 3))
    upload_b = workflow.upload("FIN_FACT", fact_rows(2, amount=9))

    assert [(item.period_id, item.batch_id) for item in upload_b.replaced_versions] == [
        (FEB, batch_a)
    ]

    applied = workflow.apply(upload_b.item.batch_id)

    batch_b = applied.item.batch_id
    assert applied.item.status == "APPLIED"
    assert applied.applied_by == workflow.actor.email
    assert applied.active_periods == (FEB,)
    assert applied.can_rollback
    assert applied.replaced_versions == ()
    assert active_batch(workflow.engine, "FIN_FACT", JAN) == batch_a
    assert active_batch(workflow.engine, "FIN_FACT", FEB) == batch_b
    assert active_batch(workflow.engine, "FIN_FACT", MAR) == batch_a
    assert batch_status(workflow.engine, batch_a) == "APPLIED"
    assert period_status(workflow.engine, "FIN_FACT", FEB) == "OPEN"
    assert ("IMPORT_APPLIED", str(batch_b), workflow.admin_id) in audit_actions(workflow.engine)
    with workflow.engine.connect() as connection:
        changed_by = (
            connection.execute(
                text("SELECT DISTINCT changed_by FROM dataset_version_log WHERE batch_id = :id"),
                {"id": batch_b},
            )
            .scalars()
            .all()
        )
    assert changed_by == [workflow.admin_id]


def test_apply_twice_is_refused_without_new_rows(workflow: Workflow) -> None:
    batch = workflow.applied("FIN_FACT", fact_rows(2, 3))

    with pytest.raises(BatchNotApplicableError) as refused:
        workflow.apply(batch)

    assert refused.value.status == "APPLIED"
    assert count_rows(workflow.engine, "fact_finance") == 2
    with pytest.raises(BatchNotFoundError):
        workflow.apply(999_999)


def test_concurrent_apply_of_one_batch_applies_once(workflow: Workflow) -> None:
    batch = workflow.upload("FIN_FACT", fact_rows(1, 2, 3)).item.batch_id

    def apply() -> Any:
        try:
            return workflow.apply(batch)
        except BatchNotApplicableError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in [pool.submit(apply) for _ in range(2)]]

    assert sum(isinstance(result, BatchNotApplicableError) for result in results) == 1
    assert count_rows(workflow.engine, "fact_finance") == 3
    assert count_rows(workflow.engine, "dataset_version_log") == 3
    assert [action for action, *_ in audit_actions(workflow.engine)].count("IMPORT_APPLIED") == 1


def test_limits_snapshot_is_validated_but_cannot_be_applied(workflow: Workflow) -> None:
    """Снимок факта лимитов источником расчёта не становится (D114)."""
    rows = [
        {
            "year": YEAR,
            "as_of_date": date(YEAR, 3, 1),
            "article": ARTICLE_MATERIALS,
            "actual_year": 3,
        }
    ]
    details = workflow.upload("LIMITS_ACTUAL_SNAPSHOT", rows)

    assert details.item.status == "VALIDATED"
    assert (details.can_apply, details.apply_block_reason) == (
        False,
        "PENDING_BUSINESS_CONFIRMATION",
    )
    assert details.summary is not None and details.summary.as_of_dates == (date(YEAR, 3, 1),)
    with pytest.raises(ApplyNotAllowedError) as refused:
        workflow.apply(details.item.batch_id)

    assert refused.value.reason == ApplyNotAllowedError.PENDING_CONFIRMATION
    assert batch_status(workflow.engine, details.item.batch_id) == "VALIDATED"
    assert count_rows(workflow.engine, "fact_limit_input") == 0
    assert count_rows(workflow.engine, "fact_limit_actual_snapshot") == 0
    assert count_rows(workflow.engine, "dataset_version_active") == 0


def test_closed_period_blocks_apply_and_batch_stays_validated(workflow: Workflow) -> None:
    with workflow.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", FEB, "CLOSED")
    details = workflow.upload("FIN_FACT", fact_rows(1, 2))

    assert details.closed_periods == (FEB,)
    assert (details.can_apply, details.apply_block_reason) == (False, "PERIOD_CLOSED")
    with pytest.raises(ClosedPeriodError):
        workflow.apply(details.item.batch_id)
    assert batch_status(workflow.engine, details.item.batch_id) == "VALIDATED"
    assert count_rows(workflow.engine, "fact_finance") == 0

    # Существующая операция переоткрытия периода (CLI) снимает блокировку.
    workflow.imports.reopen_period("FIN_FACT", FEB, reason="исправление данных")
    applied = workflow.apply(details.item.batch_id)

    assert applied.item.status == "APPLIED"


def test_apply_refuses_changed_or_missing_stored_file(workflow: Workflow) -> None:
    details = workflow.upload("FIN_FACT", fact_rows(2))
    original = next(p for p in stored_files(workflow.storage_dir) if p.name == "original.xlsx")

    original.write_bytes(workflow.workbook("FIN_FACT", fact_rows(2, amount=100)))
    with pytest.raises(StoredFileMismatchError):
        workflow.apply(details.item.batch_id)
    original.unlink()
    with pytest.raises(StoredFileMismatchError):
        workflow.apply(details.item.batch_id)

    assert batch_status(workflow.engine, details.item.batch_id) == "VALIDATED"
    assert count_rows(workflow.engine, "fact_finance") == 0


def test_errors_found_on_revalidation_cancel_batch(
    workflow: Workflow, monkeypatch: pytest.MonkeyPatch
) -> None:
    details = workflow.upload("FIN_FACT", fact_rows(2))
    original_parse = import_service_module.parse_workbook

    def parse_with_new_error(*args: Any, **kwargs: Any) -> ParseResult:
        result = original_parse(*args, **kwargs)
        result.validation.add(errors.INACTIVE_CATEGORY, "категория больше не активна", row=2)
        return result

    monkeypatch.setattr(import_service_module, "parse_workbook", parse_with_new_error)
    with pytest.raises(BatchHasErrorsError) as refused:
        workflow.apply(details.item.batch_id)

    after = workflow.service.get_import(details.item.batch_id)
    assert refused.value.revalidation
    assert after.item.status == "CANCELLED"
    assert {issue.code for issue in after.issues} == {errors.APPLY_FAILED, errors.INACTIVE_CATEGORY}
    assert count_rows(workflow.engine, "fact_finance") == 0


# --- откат ----------------------------------------------------------------------------------------


def test_rollback_chain_follows_existing_version_semantics(workflow: Workflow) -> None:
    batch_a = workflow.applied("FIN_FACT", fact_rows(1, 2))
    batch_b = workflow.applied("FIN_FACT", fact_rows(2, amount=2))
    batch_c = workflow.applied("FIN_FACT", fact_rows(2, amount=3))

    reasons = {
        batch: (details.can_rollback, details.rollback_block_reason)
        for batch in (batch_a, batch_b, batch_c)
        for details in [workflow.service.get_import(batch)]
    }
    assert reasons == {
        batch_a: (False, "NOT_LATEST_VERSION"),
        batch_b: (False, "NOT_LATEST_VERSION"),
        batch_c: (True, None),
    }
    with pytest.raises(NotLatestVersionError):
        workflow.service.rollback(workflow.actor, batch_b, reason="не последняя")

    after_c = workflow.service.rollback(workflow.actor, batch_c, reason="ошибка в файле C")
    assert after_c.item.status == "ROLLED_BACK"
    assert active_batch(workflow.engine, "FIN_FACT", FEB) == batch_b
    assert workflow.service.get_import(batch_b).can_rollback

    workflow.service.rollback(workflow.actor, batch_b, reason="ошибка в файле B")
    assert active_batch(workflow.engine, "FIN_FACT", FEB) == batch_a
    assert batch_status(workflow.engine, batch_a) == "APPLIED"

    workflow.service.rollback(workflow.actor, batch_a, reason="ошибка в файле A")
    assert active_batch(workflow.engine, "FIN_FACT", JAN) is None
    assert period_status(workflow.engine, "FIN_FACT", FEB) == "NO_DATA"
    rolled_back = [
        (entity, user)
        for action, entity, user in audit_actions(workflow.engine)
        if action == "IMPORT_ROLLED_BACK"
    ]
    assert rolled_back == [
        (str(batch_c), workflow.admin_id),
        (str(batch_b), workflow.admin_id),
        (str(batch_a), workflow.admin_id),
    ]


def test_rollback_is_blocked_by_closed_period_status_and_source(workflow: Workflow) -> None:
    batch = workflow.applied("FIN_FACT", fact_rows(2))
    with workflow.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", FEB, "CLOSED")

    details = workflow.service.get_import(batch)
    assert (details.can_rollback, details.rollback_block_reason) == (False, "PERIOD_CLOSED")
    with pytest.raises(ClosedPeriodError):
        workflow.service.rollback(workflow.actor, batch, reason="закрытый период")
    assert batch_status(workflow.engine, batch) == "APPLIED"

    with workflow.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", FEB, "OPEN")
        # Подготовка: загрузка «исторического» источника, минуя правила.
        connection.execute(
            text("UPDATE import_batch SET source_system = 'LEGACY_NOVA' WHERE batch_id = :id"),
            {"id": batch},
        )
    assert workflow.service.get_import(batch).rollback_block_reason == "UNSUPPORTED_SOURCE"
    with pytest.raises(ImportRollbackNotAllowedError):
        workflow.service.rollback(workflow.actor, batch, reason="историческая загрузка")
    with pytest.raises(BatchNotFoundError):
        workflow.service.rollback(workflow.actor, 999_999, reason="нет такой")
    assert batch_status(workflow.engine, batch) == "APPLIED"


# --- наборы, сводка, история --------------------------------------------------------------


def test_plan_upload_uses_explicit_plan_version(workflow: Workflow) -> None:
    rows = [
        plan_row(date(YEAR, 1, 1), GROUP_INCOME, 5),
        plan_row(date(YEAR, 2, 1), GROUP_PAYROLL, 2),
    ]
    request = PlanVersionRequest(code="SYNTHETIC_2027_V1", name="Синтетический план 2027")

    details = workflow.upload("FIN_PLAN", rows, plan_version=request)

    assert details.plan_version is not None
    assert details.plan_version.code == "SYNTHETIC_2027_V1"
    assert details.plan_version.status == "DRAFT"
    assert group_line(details, GROUP_INCOME) == (Decimal("5000000.00"), 1)
    applied = workflow.apply(details.item.batch_id)
    assert applied.active_periods == (JAN, FEB)

    conflict = PlanVersionRequest(code="OTHER_2027", name="Синтетический план 2027")
    with pytest.raises(ImportFileRejectedError) as rejected:
        workflow.upload("FIN_PLAN", rows, plan_version=conflict)
    assert errors.PLAN_VERSION_CONFLICT in {issue.code for issue in rejected.value.issues}
    assert count_rows(workflow.engine, "import_batch") == 1


def test_headcount_and_opening_balance_summaries(workflow: Workflow) -> None:
    headcount = workflow.upload(
        "HEADCOUNT_FACT",
        [
            headcount_row(date(YEAR, 1, 1), PERSONNEL_WORKERS, value=12),
            headcount_row(date(YEAR, 1, 1), PERSONNEL_RSIS, value=0),
            headcount_row(date(YEAR, 2, 1), PERSONNEL_WORKERS),
        ],
    )
    balance = workflow.upload(
        "OPENING_BALANCE", [{"year": YEAR, "site": SITE_CENTER, "amount": "1,5"}]
    )

    assert headcount.summary is not None and balance.summary is not None
    assert headcount.summary.periods == (JAN, FEB)
    assert group_line(headcount, PERSONNEL_WORKERS) == (None, 1)
    assert headcount.summary.empty_values == 1
    assert balance.summary.periods == (JAN,)
    assert group_line(balance, SITE_CENTER) == (Decimal("1500000.00"), 1)


def test_history_filters_pagination_and_query_count(workflow: Workflow) -> None:
    applied = workflow.applied("FIN_FACT", fact_rows(1))
    workflow.upload("FIN_FACT", [*fact_rows(2), fact_row(date(YEAR, 2, 1), "Нет такой категории")])
    workflow.upload("HEADCOUNT_PLAN", [headcount_row(date(YEAR, 3, 1), PERSONNEL_WORKERS, value=1)])

    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(workflow.engine, "before_cursor_execute", listener)
    try:
        page = workflow.service.list_imports(limit=2, offset=0)
    finally:
        event.remove(workflow.engine, "before_cursor_execute", listener)

    assert page.total == 3
    assert [item.dataset_type for item in page.items] == ["HEADCOUNT_PLAN", "FIN_FACT"]
    assert page.items[1].errors == 1
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 2, statements
    assert workflow.service.list_imports(limit=10, offset=2).items[0].batch_id == applied
    assert [
        item.batch_id
        for item in workflow.service.list_imports(limit=10, offset=0, status="APPLIED").items
    ] == [applied]
    assert workflow.service.list_imports(limit=10, offset=0, dataset_type="FIN_FACT").total == 2
    assert workflow.service.list_imports(limit=10, offset=0, year=YEAR - 1).total == 0


def test_catalog_lists_canonical_datasets(workflow: Workflow) -> None:
    catalog = workflow.service.catalog()

    types = [dataset.dataset_type for dataset in catalog.datasets]
    assert types == [
        "FIN_FACT",
        "FIN_PLAN",
        "HEADCOUNT_PLAN",
        "HEADCOUNT_FACT",
        "OPENING_BALANCE",
        "LIMITS_INPUT",
        "LIMITS_ACTUAL_SNAPSHOT",
    ]
    by_type = {dataset.dataset_type: dataset for dataset in catalog.datasets}
    assert by_type["FIN_PLAN"].requires_plan_version
    assert not by_type["LIMITS_ACTUAL_SNAPSHOT"].can_apply
    assert by_type["LIMITS_INPUT"].can_apply and by_type["FIN_FACT"].can_apply
    assert catalog.max_file_size_bytes == 25 * 1024 * 1024
