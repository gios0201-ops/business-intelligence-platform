# Modified for the Nova BI demo edition. See NOTICE.
"""Актуализация данных за выбранные месяцы и удаление оригинала файла (D149, D150).

Главное обещание актуализации: выбранные месяцы получают новую версию, остальные остаются
на своих. Главное обещание удаления файла: исчезает только файл — данные, указатели версий
и история живут дальше.
"""

from datetime import date
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.services.imports.admin.errors import ImportFileUnavailableError
from app.services.imports.application.import_service import ActualizationPeriodsError
from app.services.imports.application.periods import ClosedPeriodError
from tests.integration.imports_admin_helpers import YEAR, Workflow
from tests.integration.imports_helpers import active_batch, count_rows, fact_row

MONTHS = (1, 2, 3, 4)


def rows(months: tuple[int, ...] = MONTHS, amount: float = 1.5) -> list[dict[str, Any]]:
    return [fact_row(date(YEAR, month, 10), amount=amount) for month in months]


def period(month: int) -> int:
    return YEAR * 100 + month


def active_map(workflow: Workflow) -> dict[int, int]:
    with workflow.engine.connect() as connection:
        return {
            row.period_id: row.batch_id
            for row in connection.execute(
                text(
                    "SELECT period_id, batch_id FROM dataset_version_active "
                    "WHERE dataset_type = 'FIN_FACT'"
                )
            )
        }


def stored_file(engine: Engine, batch_id: int) -> tuple[Any, Any]:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT stored_path, file_deleted_at FROM import_batch WHERE batch_id = :id"),
            {"id": batch_id},
        ).one()
    return row.stored_path, row.file_deleted_at


# --- актуализация за выбранные месяцы --------------------------------------------------------


def test_selected_months_get_the_new_version_and_others_keep_theirs(workflow: Workflow) -> None:
    first = workflow.applied("FIN_FACT", rows(amount=1))
    before = active_map(workflow)

    second = workflow.upload("FIN_FACT", rows(amount=2)).item.batch_id
    details = workflow.apply(second, selected_periods=[period(1), period(2)])

    after = active_map(workflow)
    assert details.item.status == "APPLIED"
    assert [after[period(month)] for month in (1, 2)] == [second, second]
    # Март и апрель не трогали: там осталась прежняя версия.
    assert [after[period(month)] for month in (3, 4)] == [first, first]
    assert before[period(3)] == first
    assert tuple(details.active_periods) == (period(1), period(2))
    # Строки файла записаны целиком: активна версия только в выбранных месяцах.
    with workflow.engine.connect() as connection:
        stored_periods = sorted(
            connection.execute(
                text("SELECT DISTINCT period_id FROM fact_finance WHERE import_batch_id = :id"),
                {"id": second},
            ).scalars()
        )
    assert stored_periods == [period(month) for month in MONTHS]


def test_scope_of_the_new_version_is_what_was_actualized(workflow: Workflow) -> None:
    workflow.applied("FIN_FACT", rows(amount=1))
    second = workflow.upload("FIN_FACT", rows(amount=2)).item.batch_id

    details = workflow.apply(second, selected_periods=[period(2)])

    assert tuple(details.scope_periods) == (period(2),)
    assert tuple(details.active_periods) == (period(2),)


def test_closed_month_blocks_the_whole_operation(workflow: Workflow) -> None:
    workflow.applied("FIN_FACT", rows(amount=1))
    workflow.imports.change_period_status(
        "FIN_FACT", period(2), to_status="CLOSED", reason="закрыт для проверки"
    )
    second = workflow.upload("FIN_FACT", rows(amount=2)).item.batch_id
    before = active_map(workflow)

    with pytest.raises(ClosedPeriodError):
        workflow.apply(second, selected_periods=[period(1), period(2)])

    # Январь тоже не переключился: частичного успеха нет.
    assert active_map(workflow) == before


def test_months_outside_the_file_are_rejected(workflow: Workflow) -> None:
    batch_id = workflow.upload("FIN_FACT", rows(months=(1, 2))).item.batch_id

    with pytest.raises(ActualizationPeriodsError):
        workflow.apply(batch_id, selected_periods=[period(9)])


def test_annual_dataset_is_actualized_as_a_whole(workflow: Workflow) -> None:
    """У годового набора выбирать нечего: часть области отклоняется, вся — обычное применение."""
    batch_id = workflow.upload("OPENING_BALANCE", [{"year": YEAR, "amount": "100"}]).item.batch_id

    with pytest.raises(ActualizationPeriodsError):
        workflow.apply(batch_id, selected_periods=[period(2)])

    details = workflow.apply(batch_id, selected_periods=[period(1)])
    assert details.item.status == "APPLIED"
    assert tuple(details.active_periods) == (period(1),)


def test_apply_without_selection_keeps_previous_behaviour(workflow: Workflow) -> None:
    workflow.applied("FIN_FACT", rows(amount=1))
    second = workflow.upload("FIN_FACT", rows(amount=2)).item.batch_id

    details = workflow.apply(second)

    assert tuple(details.active_periods) == tuple(period(month) for month in MONTHS)


# --- удаление оригинала файла ------------------------------------------------------------------


def test_deleting_the_file_keeps_data_versions_and_history(workflow: Workflow) -> None:
    batch_id = workflow.applied("FIN_FACT", rows())
    facts_before = count_rows(workflow.engine, "fact_finance")
    stored_path, deleted_at = stored_file(workflow.engine, batch_id)
    assert stored_path is not None and deleted_at is None
    assert (workflow.storage_dir / stored_path).is_file()

    changed, details = workflow.service.delete_file(workflow.actor, batch_id)

    assert changed is True
    assert not (workflow.storage_dir / stored_path).exists()
    assert details.item.file_deleted is True
    assert details.can_delete_file is False
    # Данные, указатель активной версии и история на месте.
    assert count_rows(workflow.engine, "fact_finance") == facts_before
    assert active_batch(workflow.engine, "FIN_FACT", period(1)) == batch_id
    assert details.item.status == "APPLIED"
    assert tuple(details.active_periods) == tuple(period(month) for month in MONTHS)
    # Сводка рядом с файлом осталась: карточка загрузки читается.
    assert details.summary is not None
    with workflow.engine.connect() as connection:
        payload = connection.execute(
            text(
                "SELECT payload FROM audit_log WHERE action = 'IMPORT_FILE_DELETED' "
                "AND entity_id = :id ORDER BY id DESC LIMIT 1"
            ),
            {"id": str(batch_id)},
        ).scalar_one()
    assert payload["dataset_type"] == "FIN_FACT" and payload["file_name"]


def test_second_file_deletion_changes_nothing(workflow: Workflow) -> None:
    batch_id = workflow.applied("FIN_FACT", rows())
    workflow.service.delete_file(workflow.actor, batch_id)

    changed, details = workflow.service.delete_file(workflow.actor, batch_id)

    assert changed is False and details.item.file_deleted is True
    with workflow.engine.connect() as connection:
        events = connection.execute(
            text(
                "SELECT count(*) FROM audit_log WHERE action = 'IMPORT_FILE_DELETED' "
                "AND entity_id = :id"
            ),
            {"id": str(batch_id)},
        ).scalar_one()
    assert events == 1


def test_validated_batch_cannot_be_applied_after_its_file_is_deleted(workflow: Workflow) -> None:
    batch_id = workflow.upload("FIN_FACT", rows()).item.batch_id

    _, details = workflow.service.delete_file(workflow.actor, batch_id)

    assert details.can_apply is False
    assert details.apply_block_reason == "FILE_DELETED"


def test_file_deletion_is_only_for_template_uploads(workflow: Workflow) -> None:
    batch_id = workflow.applied("FIN_FACT", rows())
    with workflow.engine.begin() as connection:
        connection.execute(
            text("UPDATE import_batch SET source_system = 'LEGACY_NOVA' WHERE batch_id = :id"),
            {"id": batch_id},
        )

    with pytest.raises(ImportFileUnavailableError):
        workflow.service.delete_file(workflow.actor, batch_id)
