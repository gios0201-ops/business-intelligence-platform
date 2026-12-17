"""Откат применённой загрузки.

Бизнес-строки не удаляются: архитектура версионирования хранит историю, а «активность»
определяется указателями `dataset_version_active`. Откат переключает указатели обратно,
пишет журнал версий и переводит батч в `ROLLED_BACK`.

Ограничение MVP: откатить можно только последнюю применённую версию набора — ту, которая
сейчас активна во всех периодах, где она когда-либо активировалась.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from app.services.imports.application import lifecycle, periods, versioning


class RollbackError(RuntimeError):
    """Откат невозможен."""


class NotLatestVersionError(RollbackError):
    """Батч не является последней версией: его периоды уже заняты более новой загрузкой."""


@dataclass(slots=True)
class RollbackResult:
    """Итог отката."""

    batch_id: int
    dataset_type: str
    plan_version_id: int | None
    restored: dict[int, int | None] = field(default_factory=dict)
    cleared_periods: tuple[int, ...] = ()

    @property
    def periods(self) -> tuple[int, ...]:
        return tuple(sorted(self.restored))


def _load_batch(connection: Connection, batch_id: int) -> tuple[str, int | None, str]:
    # Без блокировки: набор и версия плана батча неизменяемы, а статус перечитывается под
    # блокировкой после advisory-блокировки набора.
    row = connection.execute(
        text(
            "SELECT dataset_type, plan_version_id, status FROM import_batch "
            "WHERE batch_id = :batch_id"
        ),
        {"batch_id": batch_id},
    ).one_or_none()
    if row is None:
        raise RollbackError(f"загрузка {batch_id} не найдена")
    return row.dataset_type, row.plan_version_id, row.status


def _require_applied(batch_id: int, status: str) -> None:
    if status == lifecycle.SUPERSEDED:
        # Батч применялся, но все его периоды уже заняты более новой версией.
        raise NotLatestVersionError(
            f"загрузка {batch_id} больше не последняя: её заменила более новая версия"
        )
    if status != lifecycle.APPLIED:
        raise RollbackError(
            f"откат возможен только для применённой загрузки; текущий статус: {status}"
        )


def _audit(
    connection: Connection,
    *,
    batch_id: int,
    user_id: int | None,
    payload: dict[str, object],
) -> None:
    connection.execute(
        text(
            "INSERT INTO audit_log (user_id, action, entity, entity_id, payload) "
            "VALUES (:user_id, 'IMPORT_ROLLED_BACK', 'import_batch', :entity_id, "
            "CAST(:payload AS jsonb))"
        ),
        {
            "user_id": user_id,
            "entity_id": str(batch_id),
            "payload": json.dumps(payload, ensure_ascii=False),
        },
    )


def rollback_batch(
    connection: Connection,
    batch_id: int,
    *,
    reason: str,
    changed_by: int | None = None,
) -> RollbackResult:
    """Откатывает последнюю применённую загрузку. Выполняется в транзакции вызывающего."""
    if not reason or not reason.strip():
        raise RollbackError("причина отката обязательна")

    dataset_type, plan_version_id, status = _load_batch(connection, batch_id)
    _require_applied(batch_id, status)

    # Порядок блокировок как при применении: сначала набор данных, затем строка батча.
    # Обратный порядок взаимно блокировал бы откат и одновременное применение того же набора.
    versioning.lock_dataset(connection, dataset_type, plan_version_id)
    _require_applied(batch_id, lifecycle.current_status(connection, batch_id))

    activated = set(versioning.activated_periods(connection, batch_id))
    active_now = set(versioning.active_periods(connection, batch_id))
    if activated != active_now:
        taken = sorted(activated - active_now)
        raise NotLatestVersionError(
            f"загрузка {batch_id} больше не последняя: периоды "
            f"{', '.join(str(period) for period in taken)} заняты более новой версией"
        )

    ordered_periods: Sequence[int] = sorted(active_now)
    periods.assert_not_closed(connection, dataset_type, ordered_periods)

    result = RollbackResult(
        batch_id=batch_id, dataset_type=dataset_type, plan_version_id=plan_version_id
    )
    for period_id in ordered_periods:
        previous = versioning.previous_active_batch(
            connection,
            dataset_type=dataset_type,
            plan_version_id=plan_version_id,
            period_id=period_id,
            batch_id=batch_id,
        )
        versioning.restore(
            connection,
            dataset_type=dataset_type,
            plan_version_id=plan_version_id,
            period_id=period_id,
            batch_id=previous,
            replaced_batch_id=batch_id,
            changed_by=changed_by,
        )
        result.restored[period_id] = previous

    lifecycle.transition(connection, batch_id, lifecycle.ROLLED_BACK)
    for restored_batch in {value for value in result.restored.values() if value is not None}:
        lifecycle.refresh_activity(connection, restored_batch)

    result.cleared_periods = periods.no_data_after_rollback(
        connection,
        dataset_type=dataset_type,
        period_ids=ordered_periods,
        batch_id=batch_id,
        changed_by=changed_by,
    )

    _audit(
        connection,
        batch_id=batch_id,
        user_id=changed_by,
        payload={
            "dataset_type": dataset_type,
            "plan_version_id": plan_version_id,
            "periods": list(ordered_periods),
            "restored": {str(key): value for key, value in result.restored.items()},
            "cleared_periods": list(result.cleared_periods),
            "reason": reason.strip(),
        },
    )
    return result
