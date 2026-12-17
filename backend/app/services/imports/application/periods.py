"""Статусы периодов: переходы и журнал (AR-6).

Статус не выводится из наличия строк. Успешная загрузка факта переводит период
`NO_DATA → OPEN`, но никогда не закрывает его: закрытие и переоткрытие — отдельные
явные административные операции с обязательной причиной.

Закрытие и переоткрытие берут ту же блокировку набора, что применение и откат загрузки
(порядок блокировок — `versioning`): иначе закрытие, зафиксированное между проверкой
«период не закрыт» и записью данных, пропускало бы данные в закрытый период.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from sqlalchemy import Connection, text

from app.models.imports import PERIOD_STATUS_DATASETS
from app.services.imports.application import versioning

NO_DATA: Final = "NO_DATA"
OPEN: Final = "OPEN"
CLOSED: Final = "CLOSED"

#: Событие аудита для даты актуализации периода: общее у применения загрузки и у
#: отдельного административного действия (D153, D154).
ACTUALIZATION_AUDIT_ACTION: Final = "PERIOD_ACTUALIZATION_DATE_CHANGED"

# CLOSED → NO_DATA напрямую запрещён: сначала период переоткрывают.
ALLOWED_TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    NO_DATA: frozenset({OPEN}),
    OPEN: frozenset({CLOSED, NO_DATA}),
    CLOSED: frozenset({OPEN}),
}

CloseBlockReason = Literal["ALREADY_CLOSED", "NO_DATA"]
ReopenBlockReason = Literal["ALREADY_OPEN", "NO_DATA"]


class PeriodStatusError(RuntimeError):
    """Недопустимая операция со статусом периода."""


class PeriodTransitionError(PeriodStatusError):
    """Переход из текущего статуса периода недопустим."""

    def __init__(self, dataset_type: str, period_id: int, from_status: str, to_status: str) -> None:
        super().__init__(
            f"{dataset_type} {period_id}: переход {from_status} → {to_status} недопустим"
        )
        self.dataset_type = dataset_type
        self.period_id = period_id
        self.from_status = from_status
        self.to_status = to_status


def close_block_reason(status: str) -> CloseBlockReason | None:
    """Почему период нельзя закрыть явным действием; `None` — можно (только `OPEN`)."""
    if status == CLOSED:
        return "ALREADY_CLOSED"
    if status == NO_DATA:
        return "NO_DATA"
    return None


def reopen_block_reason(status: str) -> ReopenBlockReason | None:
    """Почему период нельзя переоткрыть; `None` — можно (только `CLOSED`).

    `NO_DATA → OPEN` — следствие применения загрузки, а не переоткрытие (ADR-002,
    import-workflow §9): иначе месяц без данных стал бы открытым с нулевым фактом (D45).
    """
    if status == OPEN:
        return "ALREADY_OPEN"
    if status == NO_DATA:
        return "NO_DATA"
    return None


@dataclass(frozen=True, slots=True)
class PeriodChange:
    """Итог смены статуса: `changed` ложно, если период уже был в нужном статусе."""

    from_status: str
    to_status: str

    @property
    def changed(self) -> bool:
        return self.from_status != self.to_status


class ClosedPeriodError(PeriodStatusError):
    """Операция затрагивает закрытые периоды."""

    def __init__(self, dataset_type: str, period_ids: Sequence[int]) -> None:
        periods = ", ".join(f"{p // 100}-{p % 100:02d}" for p in period_ids)
        super().__init__(
            f"периоды набора {dataset_type} закрыты: {periods}. "
            "Сначала переоткройте период с указанием причины."
        )
        self.dataset_type = dataset_type
        self.period_ids = tuple(period_ids)


def tracks_status(dataset_type: str) -> bool:
    """Статусы ведутся только для наборов факта."""
    return dataset_type in PERIOD_STATUS_DATASETS


def status_of(connection: Connection, dataset_type: str, period_id: int) -> str:
    """Текущий статус периода; отсутствие записи означает NO_DATA."""
    status = connection.execute(
        text(
            "SELECT status FROM period_data_status "
            "WHERE dataset_type = :dataset_type AND period_id = :period_id"
        ),
        {"dataset_type": dataset_type, "period_id": period_id},
    ).scalar_one_or_none()
    return status or NO_DATA


def closed_among(
    connection: Connection, dataset_type: str, period_ids: Sequence[int]
) -> tuple[int, ...]:
    """Закрытые периоды среди перечисленных — одним запросом, без запроса на месяц."""
    if not tracks_status(dataset_type) or not period_ids:
        return ()
    closed = connection.execute(
        text(
            "SELECT period_id FROM period_data_status "
            "WHERE dataset_type = :dataset_type AND status = :closed "
            "  AND period_id = ANY(:period_ids) ORDER BY period_id"
        ),
        {"dataset_type": dataset_type, "closed": CLOSED, "period_ids": list(period_ids)},
    ).scalars()
    return tuple(closed)


def assert_not_closed(connection: Connection, dataset_type: str, period_ids: Sequence[int]) -> None:
    """Запрещает операцию, если хотя бы один затронутый период закрыт."""
    closed_periods = closed_among(connection, dataset_type, period_ids)
    if closed_periods:
        raise ClosedPeriodError(dataset_type, closed_periods)


def _write_status(
    connection: Connection,
    *,
    dataset_type: str,
    period_id: int,
    from_status: str,
    to_status: str,
    reason: str | None,
    batch_id: int | None,
    changed_by: int | None,
) -> None:
    connection.execute(
        text(
            "INSERT INTO period_data_status "
            "(dataset_type, period_id, status, reason, changed_by) "
            "VALUES (:dataset_type, :period_id, :status, :reason, :changed_by) "
            "ON CONFLICT (dataset_type, period_id) DO UPDATE "
            "SET status = EXCLUDED.status, reason = EXCLUDED.reason, "
            "    changed_at = now(), changed_by = EXCLUDED.changed_by"
        ),
        {
            "dataset_type": dataset_type,
            "period_id": period_id,
            "status": to_status,
            "reason": reason,
            "changed_by": changed_by,
        },
    )
    connection.execute(
        text(
            "INSERT INTO period_status_log "
            "(dataset_type, period_id, from_status, to_status, reason, batch_id, changed_by) "
            "VALUES (:dataset_type, :period_id, :from_status, :to_status, "
            ":reason, :batch_id, :changed_by)"
        ),
        {
            "dataset_type": dataset_type,
            "period_id": period_id,
            "from_status": from_status,
            "to_status": to_status,
            "reason": reason,
            "batch_id": batch_id,
            "changed_by": changed_by,
        },
    )


def transition(
    connection: Connection,
    *,
    dataset_type: str,
    period_id: int,
    to_status: str,
    reason: str | None = None,
    batch_id: int | None = None,
    changed_by: int | None = None,
) -> str:
    """Единственная точка смены статуса периода."""
    if not tracks_status(dataset_type):
        raise PeriodStatusError(f"для набора {dataset_type} статусы периодов не ведутся")
    from_status = status_of(connection, dataset_type, period_id)
    if from_status == to_status:
        return from_status
    if to_status not in ALLOWED_TRANSITIONS[from_status]:
        raise PeriodTransitionError(dataset_type, period_id, from_status, to_status)
    _write_status(
        connection,
        dataset_type=dataset_type,
        period_id=period_id,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
        batch_id=batch_id,
        changed_by=changed_by,
    )
    return to_status


def open_after_apply(
    connection: Connection,
    *,
    dataset_type: str,
    period_ids: Sequence[int],
    batch_id: int,
    changed_by: int | None,
) -> tuple[int, ...]:
    """Переводит NO_DATA → OPEN после применения факта. CLOSED не трогается."""
    if not tracks_status(dataset_type):
        return ()
    opened = []
    for period_id in period_ids:
        if status_of(connection, dataset_type, period_id) != NO_DATA:
            continue
        transition(
            connection,
            dataset_type=dataset_type,
            period_id=period_id,
            to_status=OPEN,
            reason="Применена загрузка данных",
            batch_id=batch_id,
            changed_by=changed_by,
        )
        opened.append(period_id)
    return tuple(opened)


@dataclass(frozen=True, slots=True)
class ActualizationChange:
    """Что изменила простановка даты актуализации: прежние даты по месяцам и новая."""

    new_value: date
    previous: tuple[tuple[int, date | None], ...]

    @property
    def changed_periods(self) -> tuple[int, ...]:
        """Месяцы, у которых дата действительно изменилась."""
        return tuple(period for period, before in self.previous if before != self.new_value)


def actualization_dates(
    connection: Connection, period_ids: Sequence[int]
) -> dict[int, date | None]:
    """Даты актуализации месяцев; нет строки — месяц не актуализировали (D155).

    Дата принадлежит месяцу, а не набору данных: пользователь спрашивает, на какую дату
    актуален февраль, а не февраль по деньгам и февраль по численности по отдельности.
    """
    if not period_ids:
        return {}
    rows = connection.execute(
        text(
            "SELECT period_id, actualization_date FROM period_actualization "
            "WHERE period_id = ANY(:periods)"
        ),
        {"periods": list(period_ids)},
    ).all()
    known = {row.period_id: row.actualization_date for row in rows}
    return {period_id: known.get(period_id) for period_id in period_ids}


def set_actualization_date(
    connection: Connection,
    *,
    period_ids: Sequence[int],
    value: date,
    changed_by: int | None,
) -> ActualizationChange:
    """Ставит дату актуализации выбранным месяцам (D155).

    Дата относится к состоянию месяца, а не к загрузке: её задаёт человек, и никакая другая
    операция — ни активация прежней версии, ни откат, ни выкат — её не двигает. Месяцы, не
    попавшие в `period_ids`, не затрагиваются.

    Вызывается внутри транзакции вызывающего: если применение не удалось, дата не меняется.
    """
    previous = actualization_dates(connection, period_ids)
    connection.execute(
        text(
            "INSERT INTO period_actualization (period_id, actualization_date, updated_by) "
            "SELECT period_id, :value, :changed_by FROM unnest(CAST(:periods AS int[])) "
            "     AS p(period_id) "
            "ON CONFLICT (period_id) DO UPDATE "
            "SET actualization_date = EXCLUDED.actualization_date, "
            "    updated_at = now(), updated_by = EXCLUDED.updated_by"
        ),
        {"periods": list(period_ids), "value": value, "changed_by": changed_by},
    )
    return ActualizationChange(
        new_value=value,
        previous=tuple((period_id, previous[period_id]) for period_id in period_ids),
    )


def no_data_after_rollback(
    connection: Connection,
    *,
    dataset_type: str,
    period_ids: Sequence[int],
    batch_id: int,
    changed_by: int | None,
) -> tuple[int, ...]:
    """Возвращает период в NO_DATA, если откат убрал последнюю активную версию."""
    if not tracks_status(dataset_type):
        return ()
    cleared = []
    for period_id in period_ids:
        still_active = connection.execute(
            text(
                "SELECT 1 FROM dataset_version_active "
                "WHERE dataset_type = :dataset_type AND period_id = :period_id"
            ),
            {"dataset_type": dataset_type, "period_id": period_id},
        ).scalar_one_or_none()
        if still_active is not None:
            continue
        if status_of(connection, dataset_type, period_id) != OPEN:
            continue
        transition(
            connection,
            dataset_type=dataset_type,
            period_id=period_id,
            to_status=NO_DATA,
            reason="Откат удалил последнюю активную версию",
            batch_id=batch_id,
            changed_by=changed_by,
        )
        cleared.append(period_id)
    return tuple(cleared)


def _change_status(
    connection: Connection,
    *,
    dataset_type: str,
    period_id: int,
    to_status: str,
    reason: str,
    changed_by: int | None,
    block_reason: Callable[[str], str | None],
) -> PeriodChange:
    """Явная смена статуса под блокировкой набора; исходный статус читается уже под ней.

    Операция, дождавшаяся блокировки, видит результат той, что её держала: повторное
    закрытие закрытого периода ничего не пишет, а недопустимый переход отклоняется
    `PeriodTransitionError` — по фактическому, а не устаревшему статусу. `block_reason`
    задаёт, из каких статусов явное действие допустимо (`close_block_reason`,
    `reopen_block_reason`).
    """
    if not tracks_status(dataset_type):
        raise PeriodStatusError(f"для набора {dataset_type} статусы периодов не ведутся")
    versioning.lock_period_statuses(connection, dataset_type)
    from_status = status_of(connection, dataset_type, period_id)
    if from_status != to_status and block_reason(from_status) is not None:
        raise PeriodTransitionError(dataset_type, period_id, from_status, to_status)
    to_status = transition(
        connection,
        dataset_type=dataset_type,
        period_id=period_id,
        to_status=to_status,
        reason=reason,
        changed_by=changed_by,
    )
    return PeriodChange(from_status=from_status, to_status=to_status)


def close_period(
    connection: Connection,
    *,
    dataset_type: str,
    period_id: int,
    reason: str,
    changed_by: int | None = None,
) -> PeriodChange:
    """Закрывает период: OPEN → CLOSED. Причина обязательна."""
    if not reason or not reason.strip():
        raise PeriodStatusError("причина закрытия периода обязательна")
    return _change_status(
        connection,
        dataset_type=dataset_type,
        period_id=period_id,
        to_status=CLOSED,
        reason=reason.strip(),
        changed_by=changed_by,
        block_reason=close_block_reason,
    )


def reopen_period(
    connection: Connection,
    *,
    dataset_type: str,
    period_id: int,
    reason: str,
    changed_by: int | None = None,
) -> PeriodChange:
    """Переоткрывает период: CLOSED → OPEN. Причина обязательна.

    Период без данных (`NO_DATA`) не переоткрывается: он откроется применением загрузки.
    """
    if not reason or not reason.strip():
        raise PeriodStatusError("причина переоткрытия периода обязательна")
    return _change_status(
        connection,
        dataset_type=dataset_type,
        period_id=period_id,
        to_status=OPEN,
        reason=reason.strip(),
        changed_by=changed_by,
        block_reason=reopen_block_reason,
    )
