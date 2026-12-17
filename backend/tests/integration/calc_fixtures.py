"""Синтетические данные для тестов слоя расчётов.

Корпоративные книги здесь не нужны: наборы собираются прямо в БД через тот же набор
таблиц, что заполняет импорт. Все вставки идут в транзакции фикстуры `conn`, которая
откатывается после теста, поэтому чистить за собой не требуется.

Каждый набор создаёт `import_batch` **и** запись в `dataset_version_active`: расчёты
видят только активные версии, поэтому батч без указателя намеренно остаётся невидимым —
это используется в тестах вытеснения версий.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from itertools import count
from typing import Any

from sqlalchemy import Connection, text

from tests.integration.helpers import TEST_SHA256, category_id, execute, group_id, scalar

_VERSION_NUMBERS = count(1)

CLOSED = "CLOSED"
OPEN = "OPEN"
NO_DATA = "NO_DATA"


def period_of(year: int, month: int) -> int:
    return year * 100 + month


def create_batch(
    conn: Connection,
    *,
    dataset_type: str,
    periods: Sequence[int],
    plan_version_id: int | None = None,
    source_system: str = "EXCEL",
    status: str = "APPLIED",
) -> int:
    """Батч набора данных за указанные периоды; по умолчанию применённый."""
    return scalar(
        conn,
        "INSERT INTO import_batch "
        "(dataset_type, status, source_system, year, version_no, period_from, period_to, "
        " plan_version_id, file_name, file_sha256) "
        "VALUES (:dataset_type, :status, :source_system, :year, :version_no, "
        " :period_from, :period_to, :plan_version_id, 'synthetic.xlsx', :sha256) "
        "RETURNING batch_id",
        dataset_type=dataset_type,
        status=status,
        source_system=source_system,
        year=min(periods) // 100,
        version_no=next(_VERSION_NUMBERS),
        period_from=min(periods),
        period_to=max(periods),
        plan_version_id=plan_version_id,
        sha256=TEST_SHA256,
    )


def activate(
    conn: Connection,
    *,
    dataset_type: str,
    batch_id: int,
    periods: Sequence[int],
    plan_version_id: int | None = None,
) -> None:
    """Делает батч активной версией в периодах, вытесняя предыдущую."""
    for period in periods:
        execute(
            conn,
            "INSERT INTO dataset_version_active "
            "(dataset_type, plan_version_id, period_id, batch_id) "
            "VALUES (:dataset_type, :plan_version_id, :period_id, :batch_id) "
            "ON CONFLICT ON CONSTRAINT uq_dataset_version_active_scope DO UPDATE "
            "SET batch_id = EXCLUDED.batch_id",
            dataset_type=dataset_type,
            plan_version_id=plan_version_id,
            period_id=period,
            batch_id=batch_id,
        )


def set_status(conn: Connection, dataset_type: str, period: int, status: str) -> None:
    """Задаёт статус периода напрямую: правила переходов здесь не проверяются."""
    execute(
        conn,
        "INSERT INTO period_data_status (dataset_type, period_id, status) "
        "VALUES (:dataset_type, :period_id, :status) "
        "ON CONFLICT (dataset_type, period_id) DO UPDATE SET status = EXCLUDED.status",
        dataset_type=dataset_type,
        period_id=period,
        status=status,
    )


def add_finance_fact(
    conn: Connection,
    rows: Mapping[int, Mapping[str, Any]],
    *,
    statuses: Mapping[int, str] | None = None,
    activate_periods: Sequence[int] | None = None,
) -> int:
    """Факт финансов: `{период: {код категории: сумма}}`.

    По умолчанию все периоды получают статус `CLOSED`: тесты, которым нужен `OPEN` или
    `NO_DATA`, задают статусы явно.
    """
    periods = sorted(rows)
    batch_id = create_batch(conn, dataset_type="FIN_FACT", periods=periods)
    site = scalar(conn, "SELECT site_id FROM dim_site ORDER BY site_id LIMIT 1")
    for period, amounts in rows.items():
        month = period % 100
        for code, amount in amounts.items():
            execute(
                conn,
                "INSERT INTO fact_finance "
                "(import_batch_id, period_id, operation_date, shift_rule, site_id, "
                " site_source, category_id, amount_rub) "
                "VALUES (:batch_id, :period_id, :operation_date, 0, :site_id, 'ORIGIN', "
                " :category_id, :amount)",
                batch_id=batch_id,
                period_id=period,
                operation_date=date(period // 100, month, 1),
                site_id=site,
                category_id=category_id(conn, code),
                amount=Decimal(str(amount)),
            )
    activate(
        conn,
        dataset_type="FIN_FACT",
        batch_id=batch_id,
        periods=activate_periods if activate_periods is not None else periods,
    )
    for period in periods:
        status = (statuses or {}).get(period, CLOSED)
        if status != NO_DATA:
            set_status(conn, "FIN_FACT", period, status)
    return batch_id


def add_plan(
    conn: Connection,
    plan_version_id: int,
    rows: Mapping[int, Sequence[tuple[str, str | None, Any]]],
) -> int:
    """План: `{период: [(код группы, код категории или None, сумма)]}`."""
    periods = sorted(rows)
    batch_id = create_batch(
        conn, dataset_type="FIN_PLAN", periods=periods, plan_version_id=plan_version_id
    )
    for period, entries in rows.items():
        for group_code, category_code, amount in entries:
            execute(
                conn,
                "INSERT INTO fact_plan_finance "
                "(plan_version_id, import_batch_id, period_id, group_id, category_id, "
                " amount_rub) "
                "VALUES (:plan_version_id, :batch_id, :period_id, :group_id, :category_id, "
                " :amount)",
                plan_version_id=plan_version_id,
                batch_id=batch_id,
                period_id=period,
                group_id=group_id(conn, group_code),
                category_id=None if category_code is None else category_id(conn, category_code),
                amount=Decimal(str(amount)),
            )
    activate(
        conn,
        dataset_type="FIN_PLAN",
        batch_id=batch_id,
        periods=periods,
        plan_version_id=plan_version_id,
    )
    return batch_id


def add_headcount(
    conn: Connection,
    measure: str,
    rows: Mapping[int, Mapping[str, Any]],
    *,
    statuses: Mapping[int, str] | None = None,
) -> int:
    """Численность: `{период: {код группы персонала: значение или None}}`."""
    dataset_type = f"HEADCOUNT_{measure}"
    periods = sorted(rows)
    batch_id = create_batch(conn, dataset_type=dataset_type, periods=periods)
    for period, values in rows.items():
        for code, value in values.items():
            execute(
                conn,
                "INSERT INTO fact_headcount "
                "(import_batch_id, period_id, personnel_group_id, measure, value) "
                "VALUES (:batch_id, :period_id, :group_id, :measure, :value)",
                batch_id=batch_id,
                period_id=period,
                group_id=scalar(
                    conn,
                    "SELECT personnel_group_id FROM dim_personnel_group WHERE code = :code",
                    code=code,
                ),
                measure=measure,
                value=None if value is None else Decimal(str(value)),
            )
    activate(conn, dataset_type=dataset_type, batch_id=batch_id, periods=periods)
    if measure == "FACT":
        for period in periods:
            status = (statuses or {}).get(period, CLOSED)
            if status != NO_DATA:
                set_status(conn, "HEADCOUNT_FACT", period, status)
    return batch_id


def add_opening_balance(
    conn: Connection, year: int, amount: Any, *, is_confirmed: bool = False
) -> int:
    """Начальный остаток года."""
    january = period_of(year, 1)
    batch_id = create_batch(conn, dataset_type="OPENING_BALANCE", periods=[january])
    execute(
        conn,
        "INSERT INTO fact_opening_balance "
        "(import_batch_id, year, balance_date, amount_rub, is_confirmed, source_ref) "
        "VALUES (:batch_id, :year, :balance_date, :amount, :confirmed, 'TEST:Янв!G24')",
        batch_id=batch_id,
        year=year,
        balance_date=date(year, 1, 1),
        amount=Decimal(str(amount)),
        confirmed=is_confirmed,
    )
    activate(conn, dataset_type="OPENING_BALANCE", batch_id=batch_id, periods=[january])
    return batch_id


def create_plan_version(
    conn: Connection, year: int, *, code: str = "SYNTHETIC_V1", active: bool = True
) -> int:
    """Версия плана; активная версия года может быть только одна."""
    return scalar(
        conn,
        "INSERT INTO plan_version (year, code, name, status) "
        "VALUES (:year, :code, :name, :status) RETURNING plan_version_id",
        year=year,
        code=code,
        name=f"Тестовый план {code}",
        status="ACTIVE" if active else "DRAFT",
    )


def category_codes_of(conn: Connection, group_code: str) -> list[str]:
    rows = conn.execute(
        text(
            "SELECT c.code FROM dim_category c JOIN dim_group g ON g.group_id = c.group_id "
            "WHERE g.code = :group_code ORDER BY c.sort_order"
        ),
        {"group_code": group_code},
    ).scalars()
    return list(rows)
