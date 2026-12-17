"""Атомарность применения при сбоях и поведение при одновременных загрузках."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.services.imports import errors
from app.services.imports.application import lifecycle, periods, versioning
from app.services.imports.application.import_service import APPLY_FAILED_MESSAGE, ImportService
from tests.integration.imports_helpers import (
    CATEGORY_FUEL,
    batch_status,
    count_rows,
    fact_row,
    references_of,
    write_workbook,
)


class InjectedFailure(RuntimeError):
    """Искусственный сбой для проверки атомарности."""


def _workbook(engine: Engine, tmp_path: Path, *, name: str = "fact.xlsx", month: int = 2) -> Path:
    references = references_of(engine)
    rows = [
        fact_row(date(2026, month, 10), CATEGORY_FUEL, 1.0),
        fact_row(date(2026, month, 11), CATEGORY_FUEL, 2.0),
    ]
    return write_workbook(tmp_path, "FIN_FACT", references, rows, name=name)


def assert_nothing_applied(engine: Engine) -> None:
    assert count_rows(engine, "fact_finance") == 0
    assert count_rows(engine, "dataset_version_active") == 0
    assert count_rows(engine, "dataset_version_log") == 0
    assert count_rows(engine, "period_data_status") == 0


def test_failure_after_insert_before_version_switch(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise InjectedFailure("сбой перед переключением версии")

    monkeypatch.setattr(versioning, "activate", boom)
    path = _workbook(clean_db, tmp_path)

    with pytest.raises(InjectedFailure):
        import_service.import_file(path)

    assert_nothing_applied(clean_db)


def test_failure_during_version_switch(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = versioning.activate

    def half_way(connection, **kwargs):  # type: ignore[no-untyped-def]
        original(connection, **kwargs)
        raise InjectedFailure("сбой во время переключения версии")

    monkeypatch.setattr(versioning, "activate", half_way)
    path = _workbook(clean_db, tmp_path)

    with pytest.raises(InjectedFailure):
        import_service.import_file(path)

    assert_nothing_applied(clean_db)


def test_failure_before_commit(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise InjectedFailure("сбой перед фиксацией транзакции")

    monkeypatch.setattr(periods, "open_after_apply", boom)
    path = _workbook(clean_db, tmp_path)

    with pytest.raises(InjectedFailure):
        import_service.import_file(path)

    assert_nothing_applied(clean_db)


def test_cancelled_batch_keeps_audit_trail(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Сбой применения оставляет батч в CANCELLED с понятной причиной, а не «висящим»."""

    def boom(*args: object, **kwargs: object) -> None:
        raise InjectedFailure("сбой применения")

    monkeypatch.setattr(versioning, "activate", boom)
    path = _workbook(clean_db, tmp_path)

    with pytest.raises(InjectedFailure):
        import_service.import_file(path)

    with clean_db.connect() as connection:
        batch_id = connection.execute(text("SELECT batch_id FROM import_batch")).scalar_one()
        codes = (
            connection.execute(
                text("SELECT error_code FROM import_error WHERE batch_id = :id"),
                {"id": batch_id},
            )
            .scalars()
            .all()
        )
    assert batch_status(clean_db, batch_id) == lifecycle.CANCELLED
    assert errors.APPLY_FAILED in codes


def test_concurrent_imports_leave_exactly_one_active_version(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Две одновременные загрузки одного периода не могут обе стать активными."""
    first = _workbook(clean_db, tmp_path, name="first.xlsx")
    second_dir = tmp_path / "second"
    second_dir.mkdir()
    second = _workbook(clean_db, second_dir, name="second.xlsx")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(import_service.import_file, path, expected_dataset_type="FIN_FACT")
            for path in (first, second)
        ]
        outcomes = [future.result() for future in futures]

    assert all(outcome.applied for outcome in outcomes)
    with clean_db.connect() as connection:
        active = (
            connection.execute(
                text(
                    "SELECT batch_id FROM dataset_version_active "
                    "WHERE dataset_type = 'FIN_FACT' AND period_id = 202602"
                )
            )
            .scalars()
            .all()
        )
        versions = (
            connection.execute(text("SELECT version_no FROM import_batch ORDER BY version_no"))
            .scalars()
            .all()
        )

    assert len(active) == 1
    assert active[0] in {outcome.batch_id for outcome in outcomes}
    # Номера версий присваиваются под блокировкой и не повторяются.
    assert versions == [1, 2]
    statuses = {batch_status(clean_db, outcome.batch_id) for outcome in outcomes}
    assert statuses == {"APPLIED", "SUPERSEDED"}


# --- техническая причина не утекает пользователю ------------------------------

# Синтетические фрагменты «внутренностей», которые не должны попасть ни в БД, ни в ответ.
LEAK_SQL = "INSERT INTO fact_finance (amount_rub) VALUES (%(amount_param)s)"
LEAK_CONSTRAINT = "uq_synthetic_constraint_for_test"
LEAK_PARAMETER = "synthetic-parameter-7734"
LEAK_FRAGMENTS = (LEAK_SQL, LEAK_CONSTRAINT, LEAK_PARAMETER)


def _leaky_failure(*args: object, **kwargs: object) -> None:
    raise InjectedFailure(
        f'ошибка БД: {LEAK_SQL}; нарушено ограничение "{LEAK_CONSTRAINT}"; '
        f"значение {LEAK_PARAMETER}"
    )


def test_technical_failure_is_not_persisted_in_the_issue_message(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Замечание об отмене хранит устойчивый текст, а подробности — только журнал."""
    monkeypatch.setattr(versioning, "activate", _leaky_failure)
    path = _workbook(clean_db, tmp_path)

    with caplog.at_level(logging.ERROR), pytest.raises(InjectedFailure):
        import_service.import_file(path)

    with clean_db.connect() as connection:
        batch_id = connection.execute(text("SELECT batch_id FROM import_batch")).scalar_one()
        rows = connection.execute(
            text("SELECT error_code, message FROM import_error WHERE batch_id = :id"),
            {"id": batch_id},
        ).all()

    stored = {code: message for code, message in rows}
    assert stored[errors.APPLY_FAILED] == APPLY_FAILED_MESSAGE
    for fragment in LEAK_FRAGMENTS:
        assert all(fragment not in message for _, message in rows), fragment
    # Оператору причина доступна целиком, вместе с трассировкой.
    assert LEAK_CONSTRAINT in caplog.text
    assert "InjectedFailure" in caplog.text
