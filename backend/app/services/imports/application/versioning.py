# Modified for the Nova BI demo edition. See NOTICE.
"""Активные версии данных по периодам (AR-1) и присвоение номера версии.

Переключение активной версии выполняется в той же транзакции, что и вставка бизнес-строк.
Гонку двух одновременных загрузок одного набора снимают два механизма:

1. транзакционная advisory-блокировка по (`dataset_type`, `plan_version_id`) —
   сериализует присвоение `version_no` и переключение указателей;
2. ограничение `uq_dataset_version_active_scope` (NULLS NOT DISTINCT) — даже без
   блокировки две активные версии одного периода физически невозможны.

Блокировка берётся в БД, а не в процессе Python: backend-воркеров будет несколько.

Порядок блокировок — один для всех операций, меняющих данные или статусы импорта
(применение, откат, закрытие и переоткрытие периода):

1. advisory-блокировка набора (`lock_dataset`) — до любых доменных проверок и записей, один
   ключ на транзакцию;
2. строки `import_batch` — `SELECT … FOR UPDATE` (`lifecycle.current_status`);
3. доменные проверки по состоянию, прочитанному ПОСЛЕ шага 1 (`assert_not_closed`,
   `status_of`): READ COMMITTED берёт свежий снимок на каждый запрос, поэтому проверка видит
   всё, что зафиксировала операция, которую ждали;
4. записи: факты, указатели версий, статусы периодов, журналы, аудит.

Блокировка транзакционная: снимается только при COMMIT или ROLLBACK, так что между
проверкой и записью её никто не перехватит. Новая операция над теми же данными обязана
начинать с шага 1 — иначе проверка снова разойдётся с записью, а обратный порядок блокировок
(строки раньше набора) приведёт к взаимоблокировке.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, text

LOCK_NAMESPACE = "nova_bi.import"

ACTION_ACTIVATE = "ACTIVATE"
ACTION_DEACTIVATE = "DEACTIVATE"
REASON_APPLY = "APPLY"
REASON_ROLLBACK = "ROLLBACK"
REASON_RESTORE = "RESTORE"


def lock_dataset(connection: Connection, dataset_type: str, plan_version_id: int | None) -> None:
    """Транзакционная блокировка набора данных; снимается вместе с транзакцией."""
    connection.execute(
        text(
            "SELECT pg_advisory_xact_lock("
            "hashtext(:namespace || ':' || :dataset_type), coalesce(:plan_version_id, 0))"
        ),
        {
            "namespace": LOCK_NAMESPACE,
            "dataset_type": dataset_type,
            "plan_version_id": plan_version_id,
        },
    )


def lock_period_statuses(connection: Connection, dataset_type: str) -> None:
    """Блокировка для смены статуса периода — тот же ключ, что у применения и отката набора.

    Статусы ведутся только для наборов факта, а они версионируются без версии плана: их
    применение и откат берут ключ `(набор, 0)`. Смена статуса берёт ровно его, поэтому
    закрытие периода и запись данных в этот период не могут пересечься. Блокируется весь
    набор, а не отдельный месяц: одна блокировка на транзакцию снимает вопрос порядка
    блокировок для загрузок сразу на несколько месяцев.
    """
    lock_dataset(connection, dataset_type, None)


def next_version_no(connection: Connection, dataset_type: str, year: int) -> int:
    """Следующий номер версии набора в году. Номера неприменённых батчей не переиспользуются."""
    current = connection.execute(
        text(
            "SELECT max(version_no) FROM import_batch "
            "WHERE dataset_type = :dataset_type AND year = :year"
        ),
        {"dataset_type": dataset_type, "year": year},
    ).scalar_one_or_none()
    return (current or 0) + 1


def _log(
    connection: Connection,
    *,
    dataset_type: str,
    plan_version_id: int | None,
    period_id: int,
    batch_id: int,
    action: str,
    reason: str,
    changed_by: int | None,
) -> None:
    connection.execute(
        text(
            "INSERT INTO dataset_version_log "
            "(dataset_type, plan_version_id, period_id, batch_id, action, reason, changed_by) "
            "VALUES (:dataset_type, :plan_version_id, :period_id, :batch_id, "
            ":action, :reason, :changed_by)"
        ),
        {
            "dataset_type": dataset_type,
            "plan_version_id": plan_version_id,
            "period_id": period_id,
            "batch_id": batch_id,
            "action": action,
            "reason": reason,
            "changed_by": changed_by,
        },
    )


def current_active_batch(
    connection: Connection, dataset_type: str, plan_version_id: int | None, period_id: int
) -> int | None:
    """Активный батч периода; строка блокируется до конца транзакции."""
    return connection.execute(
        text(
            "SELECT batch_id FROM dataset_version_active "
            "WHERE dataset_type = :dataset_type "
            "  AND plan_version_id IS NOT DISTINCT FROM :plan_version_id "
            "  AND period_id = :period_id "
            "FOR UPDATE"
        ),
        {
            "dataset_type": dataset_type,
            "plan_version_id": plan_version_id,
            "period_id": period_id,
        },
    ).scalar_one_or_none()


def active_batches_of(
    connection: Connection,
    *,
    dataset_type: str,
    plan_version_id: int | None,
    period_ids: Sequence[int],
) -> dict[int, int]:
    """Активные батчи набора по периодам — одним запросом, без блокировки строк.

    Используется чтением состояния (предпросмотр активации): сама активация по-прежнему
    берёт каждую строку `FOR UPDATE` в своей транзакции.
    """
    if not period_ids:
        return {}
    rows = connection.execute(
        text(
            "SELECT period_id, batch_id FROM dataset_version_active "
            "WHERE dataset_type = :dataset_type "
            "  AND plan_version_id IS NOT DISTINCT FROM :plan_version_id "
            "  AND period_id = ANY(:period_ids)"
        ),
        {
            "dataset_type": dataset_type,
            "plan_version_id": plan_version_id,
            "period_ids": list(period_ids),
        },
    ).all()
    return {row.period_id: row.batch_id for row in rows}


def activate(
    connection: Connection,
    *,
    dataset_type: str,
    plan_version_id: int | None,
    period_ids: Sequence[int],
    batch_id: int,
    changed_by: int | None,
    reason: str = REASON_APPLY,
) -> dict[int, int | None]:
    """Делает батч активным в указанных периодах.

    Возвращает отображение «период → предыдущий активный батч» (None — версии не было).
    `reason` попадает в журнал версий: `APPLY` — применение новой загрузки, `RESTORE` —
    возврат сохранённой версии (D138). Опорную точку `previous_active_batch` образует только
    пара `DEACTIVATE`/`APPLY` + `ACTIVATE`/`APPLY`, поэтому активация с `RESTORE` не меняет
    смысл отката.
    """
    replaced: dict[int, int | None] = {}
    for period_id in period_ids:
        previous = current_active_batch(connection, dataset_type, plan_version_id, period_id)
        replaced[period_id] = previous
        if previous == batch_id:
            continue
        if previous is not None:
            _log(
                connection,
                dataset_type=dataset_type,
                plan_version_id=plan_version_id,
                period_id=period_id,
                batch_id=previous,
                action=ACTION_DEACTIVATE,
                reason=reason,
                changed_by=changed_by,
            )
        connection.execute(
            text(
                "INSERT INTO dataset_version_active "
                "(dataset_type, plan_version_id, period_id, batch_id, activated_by) "
                "VALUES (:dataset_type, :plan_version_id, :period_id, :batch_id, :changed_by) "
                "ON CONFLICT ON CONSTRAINT uq_dataset_version_active_scope DO UPDATE "
                "SET batch_id = EXCLUDED.batch_id, activated_at = now(), "
                "    activated_by = EXCLUDED.activated_by"
            ),
            {
                "dataset_type": dataset_type,
                "plan_version_id": plan_version_id,
                "period_id": period_id,
                "batch_id": batch_id,
                "changed_by": changed_by,
            },
        )
        _log(
            connection,
            dataset_type=dataset_type,
            plan_version_id=plan_version_id,
            period_id=period_id,
            batch_id=batch_id,
            action=ACTION_ACTIVATE,
            reason=reason,
            changed_by=changed_by,
        )
    return replaced


def _periods_by_batch(rows: Any, batch_ids: Sequence[int]) -> dict[int, tuple[int, ...]]:
    grouped: dict[int, list[int]] = {batch_id: [] for batch_id in batch_ids}
    for row in rows:
        grouped[row.batch_id].append(row.period_id)
    return {batch_id: tuple(periods) for batch_id, periods in grouped.items()}


def activated_periods_by_batch(
    connection: Connection, batch_ids: Sequence[int]
) -> dict[int, tuple[int, ...]]:
    """Периоды, в которых каждый из батчей когда-либо становился активным (один запрос)."""
    if not batch_ids:
        return {}
    rows = connection.execute(
        text(
            "SELECT DISTINCT batch_id, period_id FROM dataset_version_log "
            "WHERE batch_id = ANY(:batch_ids) AND action = :action ORDER BY batch_id, period_id"
        ),
        {"batch_ids": list(batch_ids), "action": ACTION_ACTIVATE},
    ).all()
    return _periods_by_batch(rows, batch_ids)


def activated_periods(connection: Connection, batch_id: int) -> tuple[int, ...]:
    """Периоды, в которых батч когда-либо становился активным."""
    return activated_periods_by_batch(connection, [batch_id])[batch_id]


def active_periods_by_batch(
    connection: Connection, batch_ids: Sequence[int]
) -> dict[int, tuple[int, ...]]:
    """Периоды, в которых каждый из батчей активен сейчас (один запрос)."""
    if not batch_ids:
        return {}
    rows = connection.execute(
        text(
            "SELECT batch_id, period_id FROM dataset_version_active "
            "WHERE batch_id = ANY(:batch_ids) ORDER BY batch_id, period_id"
        ),
        {"batch_ids": list(batch_ids)},
    ).all()
    return _periods_by_batch(rows, batch_ids)


def active_periods(connection: Connection, batch_id: int) -> tuple[int, ...]:
    """Периоды, в которых батч активен сейчас."""
    return active_periods_by_batch(connection, [batch_id])[batch_id]


def previous_active_batch(
    connection: Connection,
    *,
    dataset_type: str,
    plan_version_id: int | None,
    period_id: int,
    batch_id: int,
) -> int | None:
    """Батч, который был активен в периоде непосредственно перед применением указанного.

    Опорная точка — последняя запись `ACTIVATE` с причиной `APPLY` этого батча. `activate`
    пишет перед ней `DEACTIVATE`/`APPLY` вытесненной версии, если она была; если записи
    нет (перед ней откат без восстановления или начало журнала), предыдущей версии нет.

    Запись `ACTIVATE`/`RESTORE` опорной точкой не считается: после отката более новой версии
    она лишь возвращает батч на место, и «предыдущая запись ACTIVATE» указывала бы на
    откаченную версию (цепочка A → B → C: откат C, затем откат B должен вернуть A, а не C).
    Корректно, потому что откатывать разрешено только последнюю версию: всё, что менялось
    в периоде после применения батча, уже откачено.
    """
    scope = (
        "dataset_type = :dataset_type "
        "AND plan_version_id IS NOT DISTINCT FROM :plan_version_id "
        "AND period_id = :period_id"
    )
    params = {
        "dataset_type": dataset_type,
        "plan_version_id": plan_version_id,
        "period_id": period_id,
    }
    applied_at = connection.execute(
        text(
            f"SELECT id FROM dataset_version_log WHERE {scope} "
            "AND batch_id = :batch_id AND action = :action AND reason = :reason "
            "ORDER BY id DESC LIMIT 1"
        ),
        {**params, "batch_id": batch_id, "action": ACTION_ACTIVATE, "reason": REASON_APPLY},
    ).scalar_one_or_none()
    if applied_at is None:
        return None
    preceding = connection.execute(
        text(
            f"SELECT batch_id, action, reason FROM dataset_version_log WHERE {scope} "
            "AND id < :log_id ORDER BY id DESC LIMIT 1"
        ),
        {**params, "log_id": applied_at},
    ).one_or_none()
    if preceding is None or (preceding.action, preceding.reason) != (
        ACTION_DEACTIVATE,
        REASON_APPLY,
    ):
        return None
    return preceding.batch_id


def restore(
    connection: Connection,
    *,
    dataset_type: str,
    plan_version_id: int | None,
    period_id: int,
    batch_id: int | None,
    replaced_batch_id: int,
    changed_by: int | None,
) -> None:
    """Возвращает период предыдущей версии или снимает активность, если её не было."""
    _log(
        connection,
        dataset_type=dataset_type,
        plan_version_id=plan_version_id,
        period_id=period_id,
        batch_id=replaced_batch_id,
        action=ACTION_DEACTIVATE,
        reason=REASON_ROLLBACK,
        changed_by=changed_by,
    )
    if batch_id is None:
        connection.execute(
            text(
                "DELETE FROM dataset_version_active "
                "WHERE dataset_type = :dataset_type "
                "  AND plan_version_id IS NOT DISTINCT FROM :plan_version_id "
                "  AND period_id = :period_id"
            ),
            {
                "dataset_type": dataset_type,
                "plan_version_id": plan_version_id,
                "period_id": period_id,
            },
        )
        return

    connection.execute(
        text(
            "UPDATE dataset_version_active "
            "SET batch_id = :batch_id, activated_at = now(), activated_by = :changed_by "
            "WHERE dataset_type = :dataset_type "
            "  AND plan_version_id IS NOT DISTINCT FROM :plan_version_id "
            "  AND period_id = :period_id"
        ),
        {
            "dataset_type": dataset_type,
            "plan_version_id": plan_version_id,
            "period_id": period_id,
            "batch_id": batch_id,
            "changed_by": changed_by,
        },
    )
    _log(
        connection,
        dataset_type=dataset_type,
        plan_version_id=plan_version_id,
        period_id=period_id,
        batch_id=batch_id,
        action=ACTION_ACTIVATE,
        reason=REASON_RESTORE,
        changed_by=changed_by,
    )
