"""Жизненный цикл `import_batch` и единственная точка смены статуса.

Схема (миграция 0002) допускает восемь статусов; собственных названий этап 4B.1 не
вводит. Соответствие обобщённой схеме жизненного цикла:

| Обобщённый этап | Статус в схеме      | Примечание                                        |
|-----------------|---------------------|---------------------------------------------------|
| RECEIVED        | `UPLOADED`          | батч создан, файл принят                          |
| VALIDATING      | `VALIDATING`        | идёт разбор и проверка                            |
| VALIDATED       | `VALIDATED`         | ошибок нет, данные не применены                   |
| APPLYING        | —                   | применение идёт одной транзакцией и ненаблюдаемо  |
| APPLIED         | `APPLIED`           | данные применены и активны хотя бы в одном периоде|
| FAILED          | `VALIDATION_FAILED` | ошибки валидации, бизнес-строк нет                |
| FAILED (apply)  | `CANCELLED`         | применение прервано, бизнес-строк нет             |
| —               | `SUPERSEDED`        | батч больше не активен ни в одном периоде         |
| —               | `ROLLED_BACK`       | применение откачено                               |

Отдельный статус `APPLYING` не заводится: применение выполняется в одной транзакции,
поэтому промежуточное состояние снаружи не видно, а после сбоя транзакция откатывается.
"""

from typing import Final

from sqlalchemy import Connection, text

from app.models.imports import BATCH_STATUSES

UPLOADED: Final = "UPLOADED"
VALIDATING: Final = "VALIDATING"
VALIDATION_FAILED: Final = "VALIDATION_FAILED"
VALIDATED: Final = "VALIDATED"
APPLIED: Final = "APPLIED"
SUPERSEDED: Final = "SUPERSEDED"
ROLLED_BACK: Final = "ROLLED_BACK"
CANCELLED: Final = "CANCELLED"

# Допустимые переходы. SUPERSEDED → APPLIED нужен для отката: когда более новый батч
# откатывают, предыдущий снова становится активным.
ALLOWED_TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    UPLOADED: frozenset({VALIDATING, CANCELLED}),
    VALIDATING: frozenset({VALIDATED, VALIDATION_FAILED, CANCELLED}),
    VALIDATED: frozenset({APPLIED, CANCELLED}),
    APPLIED: frozenset({SUPERSEDED, ROLLED_BACK}),
    SUPERSEDED: frozenset({APPLIED, ROLLED_BACK}),
    # Загрузку с ошибками валидации можно убрать из рабочего списка: бизнес-строк у неё нет.
    VALIDATION_FAILED: frozenset({CANCELLED}),
    # Откаченную версию возвращает только явная активация (D138): её строки лежат в базе.
    ROLLED_BACK: frozenset({APPLIED}),
    CANCELLED: frozenset(),
}

# Статусы, при которых данные батча считаются применёнными (существуют бизнес-строки).
DATA_BEARING_STATUSES: Final = frozenset({APPLIED, SUPERSEDED, ROLLED_BACK})


class InvalidStatusTransition(RuntimeError):
    """Переход статуса батча не разрешён."""

    def __init__(self, batch_id: int, current: str, target: str) -> None:
        super().__init__(f"батч {batch_id}: переход {current} → {target} недопустим")
        self.batch_id = batch_id
        self.current = current
        self.target = target


def current_status(connection: Connection, batch_id: int) -> str:
    """Читает статус батча, блокируя строку до конца транзакции."""
    status = connection.execute(
        text("SELECT status FROM import_batch WHERE batch_id = :batch_id FOR UPDATE"),
        {"batch_id": batch_id},
    ).scalar_one_or_none()
    if status is None:
        raise LookupError(f"батч {batch_id} не найден")
    return status


def has_active_periods(connection: Connection, batch_id: int) -> bool:
    return (
        connection.execute(
            text("SELECT 1 FROM dataset_version_active WHERE batch_id = :batch_id LIMIT 1"),
            {"batch_id": batch_id},
        ).scalar_one_or_none()
        is not None
    )


def refresh_activity(connection: Connection, batch_id: int) -> str:
    """Согласует статус батча с наличием активных периодов.

    `APPLIED` — батч активен хотя бы в одном периоде; `SUPERSEDED` — больше нигде не
    активен. Откаченные и неприменённые батчи не трогаются.
    """
    current = current_status(connection, batch_id)
    if current not in (APPLIED, SUPERSEDED):
        return current
    target = APPLIED if has_active_periods(connection, batch_id) else SUPERSEDED
    if target == current:
        return current
    return transition(connection, batch_id, target)


def transition(
    connection: Connection,
    batch_id: int,
    target: str,
    *,
    validated_at: bool = False,
    applied_at: bool = False,
    applied_by: int | None = None,
) -> str:
    """Переводит батч в новый статус, проверяя допустимость перехода.

    Единственное место, где меняется `import_batch.status`.
    """
    if target not in BATCH_STATUSES:
        raise ValueError(f"неизвестный статус батча: {target}")
    current = current_status(connection, batch_id)
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidStatusTransition(batch_id, current, target)

    assignments = ["status = :status"]
    params: dict[str, object] = {"status": target, "batch_id": batch_id}
    if validated_at:
        assignments.append("validated_at = now()")
    if applied_at:
        assignments.append("applied_at = now()")
    if applied_by is not None:
        assignments.append("applied_by = :applied_by")
        params["applied_by"] = applied_by

    connection.execute(
        text(f"UPDATE import_batch SET {', '.join(assignments)} WHERE batch_id = :batch_id"),
        params,
    )
    return target
