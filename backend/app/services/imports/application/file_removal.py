"""Удаление оригинала загруженного файла из хранилища (D149).

Это не отмена и не откат: удаляется только исходный Excel. Загрузка, её бизнес-строки,
указатели активной версии, журнал версий и аудит остаются на месте — удаление файла ничего
не говорит о данных, которые из него уже применены.

Ключ `import_batch.stored_path` не обнуляется: рядом с оригиналом лежит сводка загрузки, по
которой карточка читается и после удаления файла. Факт удаления отмечает `file_deleted_at` —
так «файл удалён» отличается от «файла не было» (например, у отменённой загрузки).

Повторное удаление безопасно: ничего не меняется и аудит не пишется.
"""

import json
from dataclasses import dataclass

from sqlalchemy import Connection, text

from app.services.imports.application import storage


class FileDeletionError(RuntimeError):
    """Файл загрузки удалить нельзя."""


@dataclass(frozen=True, slots=True)
class FileDeletionResult:
    """Итог удаления: изменилось ли что-то и какой файл убран."""

    batch_id: int
    dataset_type: str
    changed: bool
    file_name: str | None


def _load(
    connection: Connection, batch_id: int
) -> tuple[str, str, int, str | None, str | None, object]:
    row = connection.execute(
        text(
            "SELECT dataset_type, status, version_no, stored_path, file_name, file_deleted_at "
            "FROM import_batch WHERE batch_id = :batch_id FOR UPDATE"
        ),
        {"batch_id": batch_id},
    ).one_or_none()
    if row is None:
        raise FileDeletionError(f"загрузка {batch_id} не найдена")
    return (
        row.dataset_type,
        row.status,
        row.version_no,
        row.stored_path,
        row.file_name,
        row.file_deleted_at,
    )


def delete_stored_file(
    connection: Connection,
    batch_id: int,
    *,
    files: storage.FileStorage,
    changed_by: int | None = None,
) -> FileDeletionResult:
    """Удаляет оригинал файла загрузки. В транзакции вызывающего."""
    dataset_type, status, version_no, stored_path, file_name, deleted_at = _load(
        connection, batch_id
    )
    if deleted_at is not None or stored_path is None:
        # Удалять нечего: файл уже убран этой операцией или отменой загрузки.
        return FileDeletionResult(
            batch_id=batch_id, dataset_type=dataset_type, changed=False, file_name=file_name
        )

    # Путь проверяет само хранилище: ключ обязан быть относительным и не выводить за каталог
    # загрузок, в том числе через символическую ссылку. Сводка рядом с файлом остаётся.
    files.delete(stored_path)
    connection.execute(
        text("UPDATE import_batch SET file_deleted_at = now() WHERE batch_id = :batch_id"),
        {"batch_id": batch_id},
    )
    connection.execute(
        text(
            "INSERT INTO audit_log (user_id, action, entity, entity_id, payload) "
            "VALUES (:user_id, 'IMPORT_FILE_DELETED', 'import_batch', :entity_id, "
            "        CAST(:payload AS jsonb))"
        ),
        {
            "user_id": changed_by,
            "entity_id": str(batch_id),
            "payload": json.dumps(
                {
                    "dataset_type": dataset_type,
                    "file_name": file_name,
                    "version_no": version_no,
                    "status": status,
                },
                ensure_ascii=False,
            ),
        },
    )
    return FileDeletionResult(
        batch_id=batch_id, dataset_type=dataset_type, changed=True, file_name=file_name
    )
