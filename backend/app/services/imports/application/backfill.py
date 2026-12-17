"""Восстановление дат актуализации по журналу версий (D161).

Даты актуализации появились в фазе 2.5K и ставятся успешным применением файла (D156).
Данные, применённые до этого, дат не получили: у месяца есть данные, а «на какую дату» BI
ответить не может.

Журнал версий (`dataset_version_log`) отвечает на этот вопрос точно. Строка
`action = 'ACTIVATE', reason = 'APPLY'` — это и есть «период, реально затронутый успешным
применением», с моментом применения. Ни имя файла, ни время файла на диске, ни `mtime` не
используются: их в расчёте нет.

Правило: дата месяца — дата ПОСЛЕДНЕГО успешного применения, затронувшего этот месяц.
Учитываются только наборы с месячной детализацией: годовые наборы месяц не датируют (D156).
Возврат прежней версии (`reason = 'RESTORE'`) датой не считается — он не новая актуализация,
а отмена (то же правило, что у живого кода).
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, text

from app.services.imports.application import scope
from app.services.imports.application.periods import ACTUALIZATION_AUDIT_ACTION

#: Источник даты в аудите: значение отличает восстановление от применения и ручной правки.
BACKFILL_SOURCE = "HISTORICAL_BACKFILL"

_APPLIES_SQL = text(
    "SELECT log.period_id, log.batch_id, log.dataset_type, log.changed_at "
    "FROM dataset_version_log AS log "
    "WHERE log.action = 'ACTIVATE' AND log.reason = 'APPLY' "
    "ORDER BY log.changed_at, log.id"
)

_EXISTING_SQL = text("SELECT period_id, actualization_date FROM period_actualization")


@dataclass(frozen=True, slots=True)
class BackfillRow:
    """Что и почему будет проставлено месяцу."""

    period_id: int
    derived_date: date
    current_date: date | None
    batch_id: int
    dataset_type: str

    @property
    def changes(self) -> bool:
        return self.current_date != self.derived_date


@dataclass(frozen=True, slots=True)
class BackfillPlan:
    """План восстановления: что меняется и что осталось неоднозначным."""

    rows: tuple[BackfillRow, ...]
    #: Месяцы с данными, для которых в журнале нет ни одного успешного применения.
    ambiguous: tuple[int, ...]

    @property
    def changing(self) -> tuple[BackfillRow, ...]:
        return tuple(row for row in self.rows if row.changes)

    @property
    def deterministic(self) -> bool:
        return not self.ambiguous


def plan_backfill(connection: Connection) -> BackfillPlan:
    """Считает план восстановления, ничего не меняя."""
    latest: dict[int, tuple[date, int, str]] = {}
    for row in connection.execute(_APPLIES_SQL):
        if row.dataset_type not in scope.MONTHLY_DATASETS:
            continue
        # Строки отсортированы по времени: последняя запись месяца и есть последнее применение.
        latest[row.period_id] = (row.changed_at.date(), row.batch_id, row.dataset_type)

    existing = {row.period_id: row.actualization_date for row in connection.execute(_EXISTING_SQL)}
    rows = tuple(
        BackfillRow(
            period_id=period_id,
            derived_date=derived,
            current_date=existing.get(period_id),
            batch_id=batch_id,
            dataset_type=dataset_type,
        )
        for period_id, (derived, batch_id, dataset_type) in sorted(latest.items())
    )
    # Месяц, у которого есть данные, но нет ни одного применения в журнале, угадывать нельзя.
    ambiguous = tuple(
        sorted(
            row.period_id
            for row in connection.execute(
                text("SELECT DISTINCT period_id FROM period_data_status WHERE status <> 'NO_DATA'")
            )
            if row.period_id not in latest
        )
    )
    return BackfillPlan(rows=rows, ambiguous=ambiguous)


def apply_backfill(
    connection: Connection, plan: BackfillPlan, *, changed_by: int | None = None
) -> tuple[int, ...]:
    """Проставляет посчитанные даты и пишет аудит. Возвращает изменённые месяцы.

    Меняются только `period_actualization` и `audit_log`: факты, планы, версии, указатели
    активности и статусы периодов не затрагиваются.
    """
    if not plan.deterministic:
        raise ValueError(
            "восстановление неоднозначно: нет применений для месяцев "
            + ", ".join(str(period) for period in plan.ambiguous)
        )
    changing = plan.changing
    if not changing:
        return ()
    for row in changing:
        connection.execute(
            text(
                "INSERT INTO period_actualization (period_id, actualization_date, updated_by) "
                "VALUES (:period_id, :value, :changed_by) "
                "ON CONFLICT (period_id) DO UPDATE SET "
                "actualization_date = EXCLUDED.actualization_date, "
                "updated_at = now(), updated_by = EXCLUDED.updated_by"
            ),
            {"period_id": row.period_id, "value": row.derived_date, "changed_by": changed_by},
        )
    _write_audit(connection, changing, changed_by=changed_by)
    return tuple(row.period_id for row in changing)


def _write_audit(
    connection: Connection, rows: Sequence[BackfillRow], *, changed_by: int | None
) -> None:
    connection.execute(
        text(
            "INSERT INTO audit_log (action, entity, entity_id, user_id, payload) "
            "VALUES (:action, :entity, :entity_id, :user_id, CAST(:payload AS jsonb))"
        ),
        {
            "action": ACTUALIZATION_AUDIT_ACTION,
            "entity": "period_actualization",
            "entity_id": BACKFILL_SOURCE,
            "user_id": changed_by,
            "payload": _payload(rows),
        },
    )


def _payload(rows: Sequence[BackfillRow]) -> str:
    return json.dumps(
        {
            "source": BACKFILL_SOURCE,
            "periods": [row.period_id for row in rows],
            "previous_dates": {
                str(row.period_id): row.current_date.isoformat() if row.current_date else None
                for row in rows
            },
            "new_dates": {str(row.period_id): row.derived_date.isoformat() for row in rows},
            "source_batches": {str(row.period_id): row.batch_id for row in rows},
        },
        ensure_ascii=False,
    )
