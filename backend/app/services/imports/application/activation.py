"""Активация ранее применённой версии набора данных (D138) целиком или по периодам (D140).

Откат в этой архитектуре не разрушает данные: строки всех версий остаются в таблицах фактов,
а «активность» задают указатели `dataset_version_active`. Поэтому вернуть любую сохранённую
версию — это переключение тех же указателей, а не повторная загрузка файла.

Что делает активация:
  * проверяет, что версия когда-то применялась (`APPLIED`, `SUPERSEDED` или `ROLLED_BACK`);
  * берёт её scope — периоды, в которых она когда-либо была активной;
  * выбранные периоды (D140) обязаны входить в scope: вне scope у версии нет строк, и
    «активировать» там нечего. Без явного выбора переключается весь scope, как в 2.5B;
  * отказывает целиком, если хотя бы один выбранный период закрыт (частичная активация по
    открытым месяцам молча — это скрытая правка закрытого периода, её нет);
  * переключает указатели с причиной `RESTORE` и возвращает вытесненные версии в согласованный
    статус;
  * возвращает периоды в `OPEN`, если данных в них до этого не было.

Бизнес-строки не удаляются, не обновляются и не копируются. Статусы `OPEN` и `CLOSED` сами по
себе активацией не меняются: единственный переход — `NO_DATA → OPEN` там, где данные появились.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from sqlalchemy import Connection, text

from app.services.imports.application import lifecycle, periods, versioning

# Активировать можно только версию, чьи строки уже лежат в базе.
ACTIVATABLE_STATUSES: tuple[str, ...] = (
    lifecycle.APPLIED,
    lifecycle.SUPERSEDED,
    lifecycle.ROLLED_BACK,
)

# Наборы, у которых версия покрывает месяцы и выбор части месяцев осмыслен (D140). Годовые
# наборы (начальный остаток, лимиты) активируются целиком: их scope — один период года.
PARTIAL_PERIOD_DATASETS: frozenset[str] = frozenset(
    {"FIN_FACT", "FIN_PLAN", "HEADCOUNT_FACT", "HEADCOUNT_PLAN"}
)

# Почему активация невозможна; те же значения отдаёт Admin API.
ActivationBlockReason = Literal[
    "STATUS", "NEVER_APPLIED", "PERIOD_CLOSED", "OUT_OF_SCOPE", "PARTIAL_NOT_SUPPORTED"
]


class ActivationError(RuntimeError):
    """Активация невозможна."""


class BatchNotActivatableError(ActivationError):
    """Версия не применялась: активировать нечего."""


class PartialNotSupportedError(ActivationError):
    """У годового набора выбор отдельных периодов не поддерживается."""


class PeriodsOutOfScopeError(ActivationError):
    """Выбранные периоды не входят в scope версии."""

    def __init__(self, dataset_type: str, out_of_scope: Sequence[int]) -> None:
        self.dataset_type = dataset_type
        self.out_of_scope = tuple(out_of_scope)
        super().__init__(
            f"{dataset_type}: версия не была активна в периодах "
            f"{', '.join(str(period) for period in self.out_of_scope)}"
        )


class ClosedPeriodsError(ActivationError):
    """Выбор задевает закрытые периоды."""

    def __init__(self, dataset_type: str, closed: Sequence[int]) -> None:
        self.dataset_type = dataset_type
        self.closed = tuple(closed)
        super().__init__(
            f"{dataset_type}: периоды закрыты и не переключаются автоматически: "
            f"{', '.join(str(period) for period in self.closed)}"
        )


@dataclass(frozen=True, slots=True)
class ActivationPeriod:
    """Период scope версии и то, что в нём произойдёт."""

    period_id: int
    current_batch_id: int | None
    already_active: bool
    closed: bool
    selected: bool = True


@dataclass(frozen=True, slots=True)
class ActivationPlan:
    """Предпросмотр активации; ничего не меняет."""

    batch_id: int
    dataset_type: str
    plan_version_id: int | None
    version_no: int
    status: str
    periods: tuple[ActivationPeriod, ...] = ()
    out_of_scope: tuple[int, ...] = ()
    block_reason: ActivationBlockReason | None = None

    @property
    def can_activate(self) -> bool:
        return self.block_reason is None

    @property
    def scope_periods(self) -> tuple[int, ...]:
        return tuple(item.period_id for item in self.periods)

    @property
    def selected_periods(self) -> tuple[int, ...]:
        return tuple(item.period_id for item in self.periods if item.selected)

    @property
    def closed_periods(self) -> tuple[int, ...]:
        """Закрытые периоды среди выбранных: они и блокируют переключение."""
        return tuple(item.period_id for item in self.periods if item.selected and item.closed)

    @property
    def switching_periods(self) -> tuple[int, ...]:
        """Выбранные периоды, где версия ещё не активна, — их и переключает активация."""
        return tuple(
            item.period_id for item in self.periods if item.selected and not item.already_active
        )

    @property
    def no_op_periods(self) -> tuple[int, ...]:
        """Выбранные периоды, где версия уже активна: журнал и аудит они не порождают."""
        return tuple(
            item.period_id for item in self.periods if item.selected and item.already_active
        )

    @property
    def is_fully_active(self) -> bool:
        """Версия активна во всём своём scope (а не только в выбранных периодах)."""
        return bool(self.periods) and all(item.already_active for item in self.periods)

    @property
    def is_selection_active(self) -> bool:
        """Выбранное уже активно: активация будет успешной, но ничего не изменит."""
        return bool(self.selected_periods) and not self.switching_periods


@dataclass(slots=True)
class ActivationResult:
    """Итог активации: что переключилось и было ли изменение вообще."""

    batch_id: int
    dataset_type: str
    plan_version_id: int | None
    changed: bool
    selected: tuple[int, ...] = ()
    replaced: dict[int, int | None] = field(default_factory=dict)
    no_op: tuple[int, ...] = ()
    opened_periods: tuple[int, ...] = ()

    @property
    def periods(self) -> tuple[int, ...]:
        """Периоды, в которых версия стала активной в этот раз."""
        return tuple(sorted(self.replaced))


def _load_batch(connection: Connection, batch_id: int) -> tuple[str, int | None, str, int]:
    row = connection.execute(
        text(
            "SELECT dataset_type, plan_version_id, status, version_no FROM import_batch "
            "WHERE batch_id = :batch_id"
        ),
        {"batch_id": batch_id},
    ).one_or_none()
    if row is None:
        raise ActivationError(f"загрузка {batch_id} не найдена")
    return row.dataset_type, row.plan_version_id, row.status, row.version_no


def supports_partial(dataset_type: str) -> bool:
    """Осмыслен ли выбор отдельных периодов для набора (D140)."""
    return dataset_type in PARTIAL_PERIOD_DATASETS


def plan(
    connection: Connection, batch_id: int, *, selected: Sequence[int] | None = None
) -> ActivationPlan:
    """Что сделает активация версии. Только чтение: состояние не меняется.

    `selected` — выбранные периоды; `None` означает весь scope версии (поведение 2.5B).
    Запросов четыре независимо от числа периодов: загрузка, scope, указатели, статусы.
    """
    dataset_type, plan_version_id, status, version_no = _load_batch(connection, batch_id)
    empty = ActivationPlan(
        batch_id=batch_id,
        dataset_type=dataset_type,
        plan_version_id=plan_version_id,
        version_no=version_no,
        status=status,
    )
    if status not in ACTIVATABLE_STATUSES:
        return replace(empty, block_reason="STATUS")

    scope = versioning.activated_periods(connection, batch_id)
    if not scope:
        return replace(empty, block_reason="NEVER_APPLIED")

    chosen = tuple(sorted(set(scope if selected is None else selected)))
    out_of_scope = tuple(period for period in chosen if period not in set(scope))
    active = versioning.active_batches_of(
        connection,
        dataset_type=dataset_type,
        plan_version_id=plan_version_id,
        period_ids=scope,
    )
    closed = set(periods.closed_among(connection, dataset_type, scope))
    items = tuple(
        ActivationPeriod(
            period_id=period,
            current_batch_id=active.get(period),
            already_active=active.get(period) == batch_id,
            closed=period in closed,
            selected=period in set(chosen),
        )
        for period in scope
    )
    built = replace(empty, periods=items, out_of_scope=out_of_scope)

    if out_of_scope:
        return replace(built, block_reason="OUT_OF_SCOPE")
    if selected is not None and not supports_partial(dataset_type) and set(chosen) != set(scope):
        return replace(built, block_reason="PARTIAL_NOT_SUPPORTED")
    if built.closed_periods:
        return replace(built, block_reason="PERIOD_CLOSED")
    return built


def _audit(connection: Connection, *, user_id: int | None, batch_id: int, payload: str) -> None:
    connection.execute(
        text(
            "INSERT INTO audit_log (user_id, action, entity, entity_id, payload) "
            "VALUES (:user_id, 'IMPORT_VERSION_ACTIVATED', 'import_batch', :entity_id, "
            "        CAST(:payload AS jsonb))"
        ),
        {"user_id": user_id, "entity_id": str(batch_id), "payload": payload},
    )


def activate_batch(
    connection: Connection,
    batch_id: int,
    *,
    selected: Sequence[int] | None = None,
    changed_by: int | None = None,
) -> ActivationResult:
    """Делает сохранённую версию активной в выбранных периодах (по умолчанию — во всём scope).

    Выполняется в транзакции вызывающего. Периоды вне выбора не трогаются: их указатели,
    статусы и журнал остаются как были.
    """
    dataset_type, plan_version_id, _, _ = _load_batch(connection, batch_id)

    # Порядок блокировок тот же, что у применения и отката: сначала набор данных.
    versioning.lock_dataset(connection, dataset_type, plan_version_id)
    current = plan(connection, batch_id, selected=selected)

    if current.block_reason == "STATUS":
        raise BatchNotActivatableError(
            f"загрузку {batch_id} нельзя активировать в статусе {current.status}"
        )
    if current.block_reason == "NEVER_APPLIED":
        raise BatchNotActivatableError(f"загрузка {batch_id} ни разу не применялась")
    if current.block_reason == "OUT_OF_SCOPE":
        raise PeriodsOutOfScopeError(dataset_type, current.out_of_scope)
    if current.block_reason == "PARTIAL_NOT_SUPPORTED":
        raise PartialNotSupportedError(
            f"{dataset_type}: версия активируется целиком, выбор периодов не поддерживается"
        )
    if current.block_reason == "PERIOD_CLOSED":
        raise ClosedPeriodsError(dataset_type, current.closed_periods)

    result = ActivationResult(
        batch_id=batch_id,
        dataset_type=dataset_type,
        plan_version_id=plan_version_id,
        changed=False,
        selected=current.selected_periods,
        no_op=current.no_op_periods,
    )
    if current.is_selection_active:
        # Выбранное уже активно: ни журнала версий, ни аудита.
        return result

    switching = current.switching_periods
    versioning.lock_period_statuses(connection, dataset_type)
    replaced = versioning.activate(
        connection,
        dataset_type=dataset_type,
        plan_version_id=plan_version_id,
        period_ids=switching,
        batch_id=batch_id,
        changed_by=changed_by,
        reason=versioning.REASON_RESTORE,
    )
    result.replaced = replaced
    result.changed = True

    if current.status == lifecycle.ROLLED_BACK:
        lifecycle.transition(connection, batch_id, lifecycle.APPLIED)
    else:
        lifecycle.refresh_activity(connection, batch_id)
    for displaced in {value for value in replaced.values() if value is not None}:
        lifecycle.refresh_activity(connection, displaced)

    result.opened_periods = periods.open_after_apply(
        connection,
        dataset_type=dataset_type,
        period_ids=switching,
        batch_id=batch_id,
        changed_by=changed_by,
    )

    _audit(
        connection,
        user_id=changed_by,
        batch_id=batch_id,
        payload=_payload(result, version_no=current.version_no),
    )
    return result


def _payload(result: ActivationResult, *, version_no: int) -> str:
    return json.dumps(
        {
            "dataset_type": result.dataset_type,
            "plan_version_id": result.plan_version_id,
            "version_no": version_no,
            "reason": versioning.REASON_RESTORE,
            "selected_periods": list(result.selected),
            "affected_periods": list(result.periods),
            "no_op_periods": list(result.no_op),
            "opened_periods": list(result.opened_periods),
            "previous_versions": {
                str(period): batch for period, batch in sorted(result.replaced.items())
            },
        },
        ensure_ascii=False,
    )
