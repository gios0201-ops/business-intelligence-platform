"""Активация версии плана — единственная точка смены `plan_version.status` (D86–D88).

Модель состояний существующая (миграция 0001): `DRAFT` — создана импортом, `ACTIVE` —
используется Dashboard, `ARCHIVED` — использовалась раньше и заменена другой версией года.
Терминальных состояний нет: архивную версию можно активировать снова (D87). Не больше одной
`ACTIVE` версии на год гарантирует частичный уникальный индекс `uq_plan_version_active_year`;
ноль активных допустим.

Транзакция вызывающего:

1. строки `plan_version` года блокируются `FOR NO KEY UPDATE` в порядке идентификаторов —
   общая точка сериализации активаций одного года. Режим `NO KEY UPDATE` не конфликтует с
   `KEY SHARE`, который берут внешние ключи строк плана и указателей при импорте;
2. advisory-блокировка набора `FIN_PLAN` этой версии (та же, что у применения и отката
   импорта): проверка данных не разойдётся с параллельным применением или откатом;
3. версия уже `ACTIVE` — ничего не меняется, аудит не пишется;
4. нет применённых данных плана за год версии — `PlanVersionNotReadyError`;
5. прежняя `ACTIVE` → `ARCHIVED`, выбранная → `ACTIVE`, аудит `PLAN_VERSION_ACTIVATED`.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Final

from sqlalchemy import Connection, text

from app.services.auth.audit import write_audit
from app.services.imports.application import versioning
from app.services.plans.errors import PlanVersionNotFoundError, PlanVersionNotReadyError

ACTIVE: Final = "ACTIVE"
ARCHIVED: Final = "ARCHIVED"
DRAFT: Final = "DRAFT"
DATASET_FIN_PLAN: Final = "FIN_PLAN"
AUDIT_ACTION: Final = "PLAN_VERSION_ACTIVATED"

# Применённые данные версии — активные указатели FIN_PLAN этой версии в периодах её года.
# Строки откаченных батчей остаются в таблице, но без указателя в расчёт не попадают.
APPLIED_PERIODS_CONDITION: Final = (
    "a.dataset_type = 'FIN_PLAN' AND a.plan_version_id = {version} "
    "AND a.period_id BETWEEN {year} * 100 + 1 AND {year} * 100 + 12"
)


@dataclass(frozen=True, slots=True)
class ActivationResult:
    plan_version_id: int
    year: int
    code: str
    previous_code: str | None
    changed: bool


def activate_plan_version(
    connection: Connection,
    plan_version_id: int,
    *,
    changed_by: int | None,
    occurred_at: datetime,
) -> ActivationResult:
    """Делает версию активной для её года. Выполняется в транзакции вызывающего."""
    year = connection.execute(
        text("SELECT year FROM plan_version WHERE plan_version_id = :id"),
        {"id": plan_version_id},
    ).scalar_one_or_none()
    if year is None:
        raise PlanVersionNotFoundError(plan_version_id)

    versions = connection.execute(
        text(
            "SELECT plan_version_id, code, status FROM plan_version WHERE year = :year "
            "ORDER BY plan_version_id FOR NO KEY UPDATE"
        ),
        {"year": year},
    ).all()
    target = next(row for row in versions if row.plan_version_id == plan_version_id)
    current = next((row for row in versions if row.status == ACTIVE), None)
    if target.status == ACTIVE:
        return ActivationResult(plan_version_id, year, target.code, target.code, changed=False)

    versioning.lock_dataset(connection, DATASET_FIN_PLAN, plan_version_id)
    has_data = connection.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM dataset_version_active a WHERE "
            + APPLIED_PERIODS_CONDITION.format(version=":id", year=":year")
            + ")"
        ),
        {"id": plan_version_id, "year": year},
    ).scalar_one()
    if not has_data:
        raise PlanVersionNotReadyError(plan_version_id, target.code)

    if current is not None:
        connection.execute(
            text("UPDATE plan_version SET status = :archived WHERE plan_version_id = :id"),
            {"archived": ARCHIVED, "id": current.plan_version_id},
        )
    connection.execute(
        text(
            "UPDATE plan_version SET status = :active, activated_at = :now, activated_by = :actor "
            "WHERE plan_version_id = :id"
        ),
        {"active": ACTIVE, "now": occurred_at, "actor": changed_by, "id": plan_version_id},
    )
    previous_code = None if current is None else current.code
    write_audit(
        connection,
        occurred_at=occurred_at,
        action=AUDIT_ACTION,
        entity="plan_version",
        entity_id=plan_version_id,
        user_id=changed_by,
        payload={
            "year": year,
            "new_plan_version_code": target.code,
            "previous_plan_version_code": previous_code,
        },
    )
    return ActivationResult(plan_version_id, year, target.code, previous_code, changed=True)
