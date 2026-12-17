"""Обратимая активация сохранённых версий (D138) и отмена непринятых загрузок (D139)."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.services.imports.application import activation, cancellation, lifecycle, versioning
from app.services.imports.application.import_service import ImportService
from app.services.imports.application.storage import LocalFileStorage
from tests.integration.imports_helpers import (
    CATEGORY_FUEL,
    active_batch,
    batch_status,
    count_rows,
    fact_row,
    period_status,
    references_of,
    set_period_status,
    write_workbook,
)


def _import(
    service: ImportService,
    engine: Engine,
    tmp_path: Path,
    months: tuple[int, ...],
    *,
    name: str,
    amount: float = 1.0,
    apply: bool = True,
) -> int:
    references = references_of(engine)
    rows = [fact_row(date(2026, month, 10), CATEGORY_FUEL, amount) for month in months]
    path = write_workbook(tmp_path, "FIN_FACT", references, rows, name=name)
    outcome = service.import_file(path, expected_dataset_type="FIN_FACT", apply=apply)
    return outcome.batch_id


def _log(engine: Engine, batch_id: int) -> list[tuple[str, str, int]]:
    with engine.connect() as connection:
        return [
            (row.action, row.reason, row.period_id)
            for row in connection.execute(
                text(
                    "SELECT action, reason, period_id FROM dataset_version_log "
                    "WHERE batch_id = :batch_id ORDER BY id"
                ),
                {"batch_id": batch_id},
            )
        ]


def _audit(engine: Engine, action: str) -> list[dict[str, object]]:
    with engine.connect() as connection:
        return [
            dict(row._mapping)
            for row in connection.execute(
                text("SELECT entity_id, payload FROM audit_log WHERE action = :action ORDER BY id"),
                {"action": action},
            )
        ]


def test_rolled_back_version_returns_without_new_upload(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Ключевой сценарий: A → B → откат к A → снова B, файл не загружается повторно."""
    first = _import(import_service, clean_db, tmp_path, (2,), name="a.xlsx", amount=1.0)
    second = _import(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=2.0)
    assert active_batch(clean_db, "FIN_FACT", 202602) == second

    import_service.rollback_import(second, reason="ошибка в файле")
    assert active_batch(clean_db, "FIN_FACT", 202602) == first
    assert batch_status(clean_db, second) == lifecycle.ROLLED_BACK

    rows_before = count_rows(clean_db, "fact_finance")
    result = import_service.activate_version(second)

    assert result.changed is True
    assert result.periods == (202602,)
    assert active_batch(clean_db, "FIN_FACT", 202602) == second
    assert batch_status(clean_db, second) == lifecycle.APPLIED
    assert batch_status(clean_db, first) == lifecycle.SUPERSEDED
    # Бизнес-строки не удалялись и не копировались заново.
    assert count_rows(clean_db, "fact_finance") == rows_before


def test_activation_writes_restore_reason_and_audit(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (3,), name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, (3,), name="b.xlsx", amount=2.0)
    import_service.rollback_import(second, reason="назад")

    import_service.activate_version(second)

    assert ("ACTIVATE", "RESTORE", 202603) in _log(clean_db, second)
    assert ("DEACTIVATE", "RESTORE", 202603) in _log(clean_db, first)
    events = _audit(clean_db, "IMPORT_VERSION_ACTIVATED")
    assert len(events) == 1
    assert events[0]["entity_id"] == str(second)
    assert events[0]["payload"]["reason"] == "RESTORE"
    # Состав полей аудита расширен выбором периодов (2.5C, D140).
    assert events[0]["payload"]["selected_periods"] == [202603]
    assert events[0]["payload"]["affected_periods"] == [202603]
    assert events[0]["payload"]["no_op_periods"] == []


def test_activation_of_already_active_version_is_noop(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import(import_service, clean_db, tmp_path, (4,), name="a.xlsx")
    log_before = _log(clean_db, batch)

    result = import_service.activate_version(batch)

    assert result.changed is False
    assert result.periods == ()
    assert _log(clean_db, batch) == log_before
    assert _audit(clean_db, "IMPORT_VERSION_ACTIVATED") == []


def test_superseded_version_can_be_activated_skipping_newer(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (5,), name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, (5,), name="b.xlsx", amount=2.0)
    third = _import(import_service, clean_db, tmp_path, (5,), name="c.xlsx", amount=3.0)
    assert batch_status(clean_db, first) == lifecycle.SUPERSEDED

    result = import_service.activate_version(first)

    assert result.changed is True
    assert active_batch(clean_db, "FIN_FACT", 202605) == first
    assert batch_status(clean_db, first) == lifecycle.APPLIED
    assert batch_status(clean_db, second) == lifecycle.SUPERSEDED
    assert batch_status(clean_db, third) == lifecycle.SUPERSEDED


def test_closed_period_blocks_activation_entirely(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (6, 7), name="a.xlsx")
    _import(import_service, clean_db, tmp_path, (6, 7), name="b.xlsx", amount=2.0)
    with clean_db.begin() as connection:
        set_period_status(connection, "FIN_FACT", 202607, "CLOSED")

    with pytest.raises(activation.ClosedPeriodsError) as error:
        import_service.activate_version(first)

    assert error.value.closed == (202607,)
    # Июнь тоже не переключился: частичной активации нет.
    assert active_batch(clean_db, "FIN_FACT", 202606) != first
    assert batch_status(clean_db, first) == lifecycle.SUPERSEDED


def test_activation_returns_period_to_open(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import(import_service, clean_db, tmp_path, (8,), name="a.xlsx")
    import_service.rollback_import(batch, reason="назад")
    assert period_status(clean_db, "FIN_FACT", 202608) == "NO_DATA"

    import_service.activate_version(batch)

    assert period_status(clean_db, "FIN_FACT", 202608) == "OPEN"


def test_unapplied_version_cannot_be_activated(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import(import_service, clean_db, tmp_path, (9,), name="a.xlsx", apply=False)
    assert batch_status(clean_db, batch) == lifecycle.VALIDATED

    with pytest.raises(activation.BatchNotActivatableError):
        import_service.activate_version(batch)


def test_headcount_and_opening_balance_versions_activate(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Активация работает для любого набора: scope берётся из журнала версий, а не из кода."""
    from tests.integration.imports_helpers import headcount_row

    references = references_of(clean_db)
    first_rows = [headcount_row(date(2026, 2, 1), plan_count=10, fact_count=9)]
    second_rows = [headcount_row(date(2026, 2, 1), plan_count=12, fact_count=11)]
    first_path = write_workbook(tmp_path, "HEADCOUNT_FACT", references, first_rows, name="h1.xlsx")
    second_path = write_workbook(
        tmp_path, "HEADCOUNT_FACT", references, second_rows, name="h2.xlsx"
    )
    first = import_service.import_file(first_path, expected_dataset_type="HEADCOUNT_FACT").batch_id
    second = import_service.import_file(
        second_path, expected_dataset_type="HEADCOUNT_FACT"
    ).batch_id
    assert active_batch(clean_db, "HEADCOUNT_FACT", 202602) == second

    result = import_service.activate_version(first)

    assert result.changed is True
    assert active_batch(clean_db, "HEADCOUNT_FACT", 202602) == first


def test_cancel_removes_file_but_keeps_history(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, storage_dir: Path
) -> None:
    batch = _import(import_service, clean_db, tmp_path, (10,), name="a.xlsx", apply=False)
    with clean_db.connect() as connection:
        stored = connection.execute(
            text("SELECT stored_path FROM import_batch WHERE batch_id = :id"), {"id": batch}
        ).scalar_one()
    assert LocalFileStorage(storage_dir).exists(stored)

    result = import_service.cancel_import(batch)

    assert result.changed is True
    assert result.file_removed is True
    assert batch_status(clean_db, batch) == lifecycle.CANCELLED
    assert not LocalFileStorage(storage_dir).exists(stored)
    # Запись загрузки и аудит остаются: жёсткого удаления нет.
    with clean_db.connect() as connection:
        assert (
            connection.execute(
                text("SELECT count(*) FROM import_batch WHERE batch_id = :id"), {"id": batch}
            ).scalar_one()
            == 1
        )
    assert len(_audit(clean_db, "IMPORT_CANCELLED")) == 1


def test_cancel_is_idempotent(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import(import_service, clean_db, tmp_path, (11,), name="a.xlsx", apply=False)
    import_service.cancel_import(batch)

    again = import_service.cancel_import(batch)

    assert again.changed is False
    assert batch_status(clean_db, batch) == lifecycle.CANCELLED
    assert len(_audit(clean_db, "IMPORT_CANCELLED")) == 1


def test_applied_batch_cannot_be_cancelled(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import(import_service, clean_db, tmp_path, (12,), name="a.xlsx")

    with pytest.raises(cancellation.CancellationError):
        import_service.cancel_import(batch)

    assert batch_status(clean_db, batch) == lifecycle.APPLIED
    assert count_rows(clean_db, "fact_finance") == 1


def test_concurrent_activations_leave_consistent_state(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Две одновременные активации разных версий не дают смешанных указателей."""
    from concurrent.futures import ThreadPoolExecutor

    first = _import(import_service, clean_db, tmp_path, (1, 2), name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, (1, 2), name="b.xlsx", amount=2.0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [
            pool.submit(import_service.activate_version, first),
            pool.submit(import_service.activate_version, second),
        ]
        results = [task.result() for task in tasks]

    assert all(result is not None for result in results)
    january = active_batch(clean_db, "FIN_FACT", 202601)
    february = active_batch(clean_db, "FIN_FACT", 202602)
    # Победила одна из версий — и она активна в обоих периодах сразу.
    assert january == february
    assert january in {first, second}
    winner, loser = (first, second) if january == first else (second, first)
    assert batch_status(clean_db, winner) == lifecycle.APPLIED
    assert batch_status(clean_db, loser) == lifecycle.SUPERSEDED


# --- частичная активация по выбранным периодам (D140) -------------------------------------------


def _pointers(engine: Engine, months: tuple[int, ...]) -> dict[int, int | None]:
    return {month: active_batch(engine, "FIN_FACT", 202600 + month) for month in months}


def test_single_month_activation_leaves_other_periods_untouched(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Главное отличие 2.5C: выбранный месяц переключается, остальные остаются на своей версии."""
    first = _import(import_service, clean_db, tmp_path, (1, 2, 3), name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, (1, 2, 3), name="b.xlsx", amount=2.0)
    assert _pointers(clean_db, (1, 2, 3)) == {1: second, 2: second, 3: second}

    result = import_service.activate_version(first, periods=[202602])

    assert result.changed is True
    assert result.selected == (202602,)
    assert result.periods == (202602,)
    assert _pointers(clean_db, (1, 2, 3)) == {1: second, 2: first, 3: second}
    # Обе версии остались применёнными: каждая активна в своей части года.
    assert batch_status(clean_db, first) == lifecycle.APPLIED
    assert batch_status(clean_db, second) == lifecycle.APPLIED
    # Журнал версий написан только по переключённому периоду.
    restored = [entry for entry in _log(clean_db, first) if entry[1] == versioning.REASON_RESTORE]
    assert restored == [("ACTIVATE", versioning.REASON_RESTORE, 202602)]


def test_multi_month_and_quarter_selection(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    months = tuple(range(1, 13))
    first = _import(import_service, clean_db, tmp_path, months, name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, months, name="b.xlsx", amount=2.0)

    # Несколько месяцев подряд — квартал; выбор приходит уже развёрнутым списком.
    quarter = [202604, 202605, 202606]
    result = import_service.activate_version(first, periods=quarter)
    assert result.periods == (202604, 202605, 202606)
    assert _pointers(clean_db, (3, 4, 5, 6, 7)) == {
        3: second,
        4: first,
        5: first,
        6: first,
        7: second,
    }

    # Несколько кварталов сразу.
    result = import_service.activate_version(first, periods=[202607, 202608, 202609, 202610])
    assert result.changed is True
    assert _pointers(clean_db, (6, 7, 8, 9, 10, 11)) == {
        6: first,
        7: first,
        8: first,
        9: first,
        10: first,
        11: second,
    }


def test_whole_year_selection_matches_full_scope(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    months = (1, 2, 3)
    first = _import(import_service, clean_db, tmp_path, months, name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, months, name="b.xlsx", amount=2.0)

    result = import_service.activate_version(first, periods=[202601, 202602, 202603])

    assert result.periods == (202601, 202602, 202603)
    assert _pointers(clean_db, months) == {1: first, 2: first, 3: first}
    assert batch_status(clean_db, second) == lifecycle.SUPERSEDED


def test_arbitrary_range_and_mixed_active_versions(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    months = tuple(range(1, 13))
    first = _import(import_service, clean_db, tmp_path, months, name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, months, name="b.xlsx", amount=2.0)
    third = _import(import_service, clean_db, tmp_path, months, name="c.xlsx", amount=3.0)

    import_service.activate_version(first, periods=[202601, 202602, 202603])
    import_service.activate_version(second, periods=[202607, 202608])

    pointers = _pointers(clean_db, months)
    assert pointers[1] == pointers[2] == pointers[3] == first
    assert pointers[7] == pointers[8] == second
    assert pointers[4] == pointers[12] == third
    statuses = {batch_status(clean_db, batch) for batch in (first, second, third)}
    assert statuses == {lifecycle.APPLIED}


def test_periods_outside_scope_are_rejected(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (1, 2), name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, (1, 2), name="b.xlsx", amount=2.0)
    before = _pointers(clean_db, (1, 2))

    with pytest.raises(activation.PeriodsOutOfScopeError) as failure:
        import_service.activate_version(first, periods=[202601, 202605])

    assert failure.value.out_of_scope == (202605,)
    assert _pointers(clean_db, (1, 2)) == before
    assert batch_status(clean_db, second) == lifecycle.APPLIED


def test_cross_year_selection_is_out_of_scope(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (1, 2), name="a.xlsx")
    _import(import_service, clean_db, tmp_path, (1, 2), name="b.xlsx", amount=2.0)

    with pytest.raises(activation.PeriodsOutOfScopeError) as failure:
        import_service.activate_version(first, periods=[202512])

    assert failure.value.out_of_scope == (202512,)


def test_closed_period_inside_selection_blocks_everything(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    months = (4, 5, 6)
    first = _import(import_service, clean_db, tmp_path, months, name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, months, name="b.xlsx", amount=2.0)
    with clean_db.begin() as connection:
        set_period_status(connection, "FIN_FACT", 202605, "CLOSED")
    before = _pointers(clean_db, months)

    with pytest.raises(activation.ClosedPeriodsError) as failure:
        import_service.activate_version(first, periods=[202604, 202605, 202606])

    assert failure.value.closed == (202605,)
    assert _pointers(clean_db, months) == before
    assert batch_status(clean_db, second) == lifecycle.APPLIED

    # Выбор без закрытого месяца проходит и его не задевает.
    result = import_service.activate_version(first, periods=[202604, 202606])
    assert result.periods == (202604, 202606)
    assert period_status(clean_db, "FIN_FACT", 202605) == "CLOSED"
    assert active_batch(clean_db, "FIN_FACT", 202605) == second


def test_already_active_selection_is_a_no_op(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (1, 2, 3), name="a.xlsx")
    _import(import_service, clean_db, tmp_path, (1, 2, 3), name="b.xlsx", amount=2.0)
    import_service.activate_version(first, periods=[202602])
    before_log = len(_log(clean_db, first))
    before_audit = len(_audit(clean_db, "IMPORT_VERSION_ACTIVATED"))

    result = import_service.activate_version(first, periods=[202602])

    assert result.changed is False
    assert result.no_op == (202602,)
    assert result.periods == ()
    assert len(_log(clean_db, first)) == before_log
    assert len(_audit(clean_db, "IMPORT_VERSION_ACTIVATED")) == before_audit


def test_audit_records_selected_affected_and_no_op_periods(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import(import_service, clean_db, tmp_path, (1, 2, 3), name="a.xlsx")
    second = _import(import_service, clean_db, tmp_path, (1, 2, 3), name="b.xlsx", amount=2.0)
    import_service.activate_version(first, periods=[202601])

    import_service.activate_version(first, periods=[202601, 202602])

    payload = _audit(clean_db, "IMPORT_VERSION_ACTIVATED")[-1]["payload"]
    assert payload["selected_periods"] == [202601, 202602]
    assert payload["affected_periods"] == [202602]
    assert payload["no_op_periods"] == [202601]
    assert payload["previous_versions"] == {"202602": second}
    assert payload["reason"] == "RESTORE"
    assert payload["version_no"] == 1


def test_yearly_dataset_keeps_full_scope_activation(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Годовые наборы активируются целиком: выбор части периодов для них не поддерживается."""
    assert activation.supports_partial("FIN_FACT") is True
    assert activation.supports_partial("OPENING_BALANCE") is False
    assert activation.supports_partial("LIMITS_INPUT") is False
