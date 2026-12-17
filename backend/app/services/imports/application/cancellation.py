"""Отмена непринятой загрузки (D139).

Отменить можно только то, что ещё не применялось: `UPLOADED`, `VALIDATED` и
`VALIDATION_FAILED`. Бизнес-строк у таких загрузок нет, поэтому отмена ничего не удаляет из
данных — она лишь закрывает загрузку и убирает её файл из хранилища.

Запись загрузки и её аудит остаются: история не переписывается, жёсткого удаления нет.
Повторная отмена безопасна и не создаёт новых записей.
"""

import json
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Connection, text

from app.services.imports.application import lifecycle, storage, summary

# Статусы, из которых отмена допустима: ни один из них не порождает бизнес-строк.
CANCELLABLE_STATUSES: tuple[str, ...] = (
    lifecycle.UPLOADED,
    lifecycle.VALIDATED,
    lifecycle.VALIDATION_FAILED,
)


# Почему отмена невозможна; те же значения отдаёт Admin API.
CancelBlockReason = Literal["ALREADY_CANCELLED", "IN_PROGRESS", "APPLIED"]


class CancellationError(RuntimeError):
    """Отмена невозможна."""


@dataclass(slots=True)
class CancellationResult:
    """Итог отмены: было ли изменение и убран ли файл."""

    batch_id: int
    dataset_type: str
    changed: bool
    file_removed: bool = False


def block_reason(status: str) -> CancelBlockReason | None:
    """Почему загрузку нельзя отменить; `None` — можно."""
    if status in CANCELLABLE_STATUSES:
        return None
    if status == lifecycle.CANCELLED:
        return "ALREADY_CANCELLED"
    if status == lifecycle.VALIDATING:
        return "IN_PROGRESS"
    return "APPLIED"


def _load(connection: Connection, batch_id: int) -> tuple[str, str, str | None]:
    row = connection.execute(
        text(
            "SELECT dataset_type, status, stored_path FROM import_batch "
            "WHERE batch_id = :batch_id FOR UPDATE"
        ),
        {"batch_id": batch_id},
    ).one_or_none()
    if row is None:
        raise CancellationError(f"загрузка {batch_id} не найдена")
    return row.dataset_type, row.status, row.stored_path


def _audit(connection: Connection, *, user_id: int | None, batch_id: int, payload: str) -> None:
    connection.execute(
        text(
            "INSERT INTO audit_log (user_id, action, entity, entity_id, payload) "
            "VALUES (:user_id, 'IMPORT_CANCELLED', 'import_batch', :entity_id, "
            "        CAST(:payload AS jsonb))"
        ),
        {"user_id": user_id, "entity_id": str(batch_id), "payload": payload},
    )


def cancel_batch(
    connection: Connection,
    batch_id: int,
    *,
    files: storage.FileStorage,
    changed_by: int | None = None,
) -> CancellationResult:
    """Отменяет непринятую загрузку и убирает её файл. В транзакции вызывающего."""
    dataset_type, status, stored_path = _load(connection, batch_id)

    if status == lifecycle.CANCELLED:
        # Идемпотентность: повторная отмена ничего не меняет и не пишет аудит.
        return CancellationResult(batch_id=batch_id, dataset_type=dataset_type, changed=False)

    reason = block_reason(status)
    if reason is not None:
        raise CancellationError(f"загрузку {batch_id} нельзя отменить в статусе {status}")

    lifecycle.transition(connection, batch_id, lifecycle.CANCELLED)

    file_removed = False
    if stored_path:
        # Путь проверяет само хранилище: ключ обязан быть относительным и не выводить за
        # каталог загрузок (в том числе через символическую ссылку).
        files.delete(stored_path)
        files.delete(storage.sibling_key(stored_path, summary.SUMMARY_FILE_NAME))
        file_removed = True
        connection.execute(
            text("UPDATE import_batch SET stored_path = NULL WHERE batch_id = :batch_id"),
            {"batch_id": batch_id},
        )

    _audit(
        connection,
        user_id=changed_by,
        batch_id=batch_id,
        payload=json.dumps(
            {"dataset_type": dataset_type, "from_status": status, "file_removed": file_removed},
            ensure_ascii=False,
        ),
    )
    return CancellationResult(
        batch_id=batch_id,
        dataset_type=dataset_type,
        changed=True,
        file_removed=file_removed,
    )
