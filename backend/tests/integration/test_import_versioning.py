"""Версии по периодам, откат и административные операции со статусами периодов."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.services.imports.application.import_service import ImportService
from app.services.imports.application.periods import PeriodStatusError
from app.services.imports.application.rollback import NotLatestVersionError, RollbackError
from tests.integration.imports_helpers import (
    CATEGORY_FUEL,
    PERSONNEL_WORKERS,
    active_batch,
    batch_status,
    count_rows,
    fact_row,
    headcount_row,
    period_status,
    references_of,
    set_period_status,
    write_workbook,
)


def _import_months(
    service: ImportService,
    engine: Engine,
    tmp_path: Path,
    months: tuple[int, ...],
    *,
    name: str,
    amount: float = 1.0,
) -> int:
    references = references_of(engine)
    rows = [fact_row(date(2026, month, 10), CATEGORY_FUEL, amount) for month in months]
    path = write_workbook(tmp_path, "FIN_FACT", references, rows, name=name)
    outcome = service.import_file(path, expected_dataset_type="FIN_FACT")
    assert outcome.applied, outcome.validation.errors
    return outcome.batch_id


def test_new_batch_becomes_active_version(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    first = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")
    assert active_batch(clean_db, "FIN_FACT", 202602) == first

    second = _import_months(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=2.0)

    assert active_batch(clean_db, "FIN_FACT", 202602) == second
    assert batch_status(clean_db, first) == "SUPERSEDED"
    assert batch_status(clean_db, second) == "APPLIED"
    # История сохраняется: строки первой загрузки не удаляются.
    assert count_rows(clean_db, "fact_finance") == 2


def test_scoped_replacement_touches_only_covered_periods(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch_a = _import_months(import_service, clean_db, tmp_path, (1, 2, 3), name="a.xlsx")
    batch_b = _import_months(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=9.0)

    assert active_batch(clean_db, "FIN_FACT", 202601) == batch_a
    assert active_batch(clean_db, "FIN_FACT", 202602) == batch_b
    assert active_batch(clean_db, "FIN_FACT", 202603) == batch_a
    # Батч A остаётся применённым: он всё ещё активен в январе и марте.
    assert batch_status(clean_db, batch_a) == "APPLIED"


def test_rollback_restores_previous_pointers(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch_a = _import_months(import_service, clean_db, tmp_path, (1, 2, 3), name="a.xlsx")
    batch_b = _import_months(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=9.0)

    result = import_service.rollback_import(batch_b, reason="ошибочная загрузка")

    assert result.restored == {202602: batch_a}
    assert active_batch(clean_db, "FIN_FACT", 202602) == batch_a
    assert batch_status(clean_db, batch_b) == "ROLLED_BACK"
    assert batch_status(clean_db, batch_a) == "APPLIED"
    # Откат не удаляет исторические строки.
    assert count_rows(clean_db, "fact_finance") == 4
    with clean_db.connect() as connection:
        actions = connection.execute(
            text(
                "SELECT action, reason FROM dataset_version_log "
                "WHERE period_id = 202602 ORDER BY id"
            )
        ).all()
    assert ("DEACTIVATE", "ROLLBACK") in [(row.action, row.reason) for row in actions]
    assert ("ACTIVATE", "RESTORE") in [(row.action, row.reason) for row in actions]


def test_consecutive_rollbacks_walk_back_through_applied_versions(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """A → B → C: откат C возвращает B, затем откат B возвращает A, а не откаченный C."""
    batch_a = _import_months(import_service, clean_db, tmp_path, (1, 2), name="a.xlsx")
    batch_b = _import_months(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=2.0)
    batch_c = _import_months(import_service, clean_db, tmp_path, (2,), name="c.xlsx", amount=3.0)

    assert import_service.rollback_import(batch_c, reason="ошибка C").restored == {202602: batch_b}
    assert import_service.rollback_import(batch_b, reason="ошибка B").restored == {202602: batch_a}

    assert active_batch(clean_db, "FIN_FACT", 202602) == batch_a
    assert batch_status(clean_db, batch_a) == "APPLIED"
    assert import_service.rollback_import(batch_a, reason="ошибка A").restored == {
        202601: None,
        202602: None,
    }
    assert active_batch(clean_db, "FIN_FACT", 202602) is None


def test_rollback_after_earlier_rollback_to_empty_period_clears_pointer(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Откат, оставивший период пустым, не делает откаченную версию «предыдущей»."""
    batch_a = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")
    import_service.rollback_import(batch_a, reason="ошибка A")
    batch_b = _import_months(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=2.0)

    result = import_service.rollback_import(batch_b, reason="ошибка B")

    assert result.restored == {202602: None}
    assert active_batch(clean_db, "FIN_FACT", 202602) is None
    assert batch_status(clean_db, batch_a) == "ROLLED_BACK"


def test_rollback_of_first_version_removes_active_pointer(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")
    assert period_status(clean_db, "FIN_FACT", 202602) == "OPEN"

    result = import_service.rollback_import(batch, reason="первая загрузка отменена")

    assert result.restored == {202602: None}
    assert active_batch(clean_db, "FIN_FACT", 202602) is None
    assert result.cleared_periods == (202602,)
    assert period_status(clean_db, "FIN_FACT", 202602) == "NO_DATA"
    assert batch_status(clean_db, batch) == "ROLLED_BACK"


def test_rollback_of_non_latest_version_is_forbidden(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch_a = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")
    _import_months(import_service, clean_db, tmp_path, (2,), name="b.xlsx", amount=3.0)

    with pytest.raises(NotLatestVersionError):
        import_service.rollback_import(batch_a, reason="попытка отката старой версии")

    assert batch_status(clean_db, batch_a) == "SUPERSEDED"


def test_rollback_requires_reason(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")

    with pytest.raises(RollbackError):
        import_service.rollback_import(batch, reason="   ")

    assert batch_status(clean_db, batch) == "APPLIED"


def test_rollback_of_already_rolled_back_batch_is_refused(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")
    import_service.rollback_import(batch, reason="первый откат")

    with pytest.raises(RollbackError):
        import_service.rollback_import(batch, reason="повторный откат")


def test_rollback_is_refused_for_closed_period(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    batch = _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")
    import_service.close_period("FIN_FACT", 202602, reason="месяц закрыт")

    with pytest.raises(PeriodStatusError):
        import_service.rollback_import(batch, reason="откат закрытого периода")

    assert active_batch(clean_db, "FIN_FACT", 202602) == batch


def test_headcount_versions_are_independent_of_finance(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    references = references_of(clean_db)
    finance = _import_months(import_service, clean_db, tmp_path, (2,), name="fact.xlsx")
    headcount_path = write_workbook(
        tmp_path,
        "HEADCOUNT_FACT",
        references,
        [headcount_row(date(2026, 2, 1), PERSONNEL_WORKERS, value=5)],
        name="hc.xlsx",
    )
    headcount = import_service.import_file(headcount_path).batch_id

    assert active_batch(clean_db, "FIN_FACT", 202602) == finance
    assert active_batch(clean_db, "HEADCOUNT_FACT", 202602) == headcount


# --- статусы периодов: закрытие и переоткрытие ---------------------------------


def test_close_then_reopen_period_writes_log(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    _import_months(import_service, clean_db, tmp_path, (2,), name="a.xlsx")

    assert import_service.close_period("FIN_FACT", 202602, reason="месяц закрыт") == "CLOSED"
    assert import_service.reopen_period("FIN_FACT", 202602, reason="нашли ошибку") == "OPEN"

    assert period_status(clean_db, "FIN_FACT", 202602) == "OPEN"
    with clean_db.connect() as connection:
        transitions = connection.execute(
            text(
                "SELECT from_status, to_status, reason FROM period_status_log "
                "WHERE dataset_type = 'FIN_FACT' AND period_id = 202602 ORDER BY id"
            )
        ).all()
    assert [(row.from_status, row.to_status) for row in transitions] == [
        ("NO_DATA", "OPEN"),
        ("OPEN", "CLOSED"),
        ("CLOSED", "OPEN"),
    ]
    assert transitions[-1].reason == "нашли ошибку"


@pytest.mark.parametrize("reason", ["", "   "])
def test_reopen_without_reason_is_forbidden(
    import_service: ImportService, clean_db: Engine, reason: str
) -> None:
    with clean_db.begin() as connection:
        set_period_status(connection, "FIN_FACT", 202603, "CLOSED")

    with pytest.raises(PeriodStatusError):
        import_service.reopen_period("FIN_FACT", 202603, reason=reason)

    assert period_status(clean_db, "FIN_FACT", 202603) == "CLOSED"


def test_closed_period_cannot_jump_to_no_data(
    import_service: ImportService, clean_db: Engine
) -> None:
    with clean_db.begin() as connection:
        set_period_status(connection, "FIN_FACT", 202604, "CLOSED")

    from app.services.imports.application import periods

    with clean_db.begin() as connection, pytest.raises(PeriodStatusError):
        periods.transition(
            connection, dataset_type="FIN_FACT", period_id=202604, to_status="NO_DATA"
        )


def test_period_status_is_not_tracked_for_plan_datasets(
    import_service: ImportService, clean_db: Engine
) -> None:
    with pytest.raises(PeriodStatusError):
        import_service.close_period("FIN_PLAN", 202602, reason="нельзя")
