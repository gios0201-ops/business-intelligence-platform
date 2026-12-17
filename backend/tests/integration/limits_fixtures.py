# Modified for the Nova BI demo edition. See NOTICE.
"""Синтетические данные для тестов лимитов и ГГЭ (фаза 2.3C).

Год — 2027: подтверждённый маппинг миграции 0011 действует с 2026-01-01. Суммы
синтетические, в рублях. Вставки идут в переданное подключение: в транзакции `conn` они
откатываются после теста, в `engine.begin()` — остаются до явной очистки.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection

from tests.integration.calc_fixtures import (
    CLOSED,
    NO_DATA,
    activate,
    create_batch,
    period_of,
    set_status,
)
from tests.integration.helpers import category_id, execute, scalar, site_id

YEAR = 2027
JANUARY = period_of(YEAR, 1)
AS_OF = date(YEAR, 9, 21)
HISTORICAL_DATE = date(YEAR, 1, 1)

FactRows = Mapping[int, Sequence[tuple[str, Any] | tuple[str, Any, str]]]


def month(number: int, year: int = YEAR) -> int:
    return period_of(year, number)


def add_fact(
    conn: Connection,
    rows: FactRows,
    *,
    statuses: Mapping[int, str] | None = None,
    activate_periods: Sequence[int] | None = None,
) -> int:
    """Факт `FIN_FACT`: `{период: [(категория, сумма[, площадка])]}`; по умолчанию `CLOSED`.

    Без площадки строка относится к Север (`NTH`).
    """
    periods = sorted(rows)
    batch_id = create_batch(conn, dataset_type="FIN_FACT", periods=periods)
    for period, items in rows.items():
        for item in items:
            code, amount = item[0], item[1]
            site = item[2] if len(item) > 2 else "NTH"
            execute(
                conn,
                "INSERT INTO fact_finance "
                "(import_batch_id, period_id, operation_date, shift_rule, site_id, "
                " site_source, category_id, amount_rub) "
                "VALUES (:batch_id, :period_id, :operation_date, 0, :site_id, 'ORIGIN', "
                " :category_id, :amount)",
                batch_id=batch_id,
                period_id=period,
                operation_date=date(period // 100, period % 100, 1),
                site_id=site_id(conn, site),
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


def add_limits_input(
    conn: Connection,
    articles: Mapping[str, Mapping[str, Any]],
    gge: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    year: int = YEAR,
    as_of: date | None = None,
    make_active: bool = True,
) -> int:
    """Загрузка `LIMITS_INPUT` года: статьи `{код: {budget, historical, historical_date, note}}`,
    лимиты ГГЭ `{код группы: {limit, adjustment, note}}`; по умолчанию — активная версия года.
    """
    january = period_of(year, 1)
    batch_id = create_batch(conn, dataset_type="LIMITS_INPUT", periods=[january])
    for code, values in articles.items():
        execute(
            conn,
            "INSERT INTO fact_limit_input "
            "(import_batch_id, limit_article_id, as_of_date, budget_rub, historical_actual_rub, "
            " historical_actual_as_of, note) "
            "SELECT :batch_id, limit_article_id, :as_of, :budget, :historical, :historical_date, "
            "       :note "
            "FROM dim_limit_article WHERE code = :code",
            batch_id=batch_id,
            as_of=as_of or date(year, 9, 21),
            budget=_money(values.get("budget")),
            historical=_money(values.get("historical", 0)),
            historical_date=values.get("historical_date", date(year, 1, 1)),
            note=values.get("note"),
            code=code,
        )
    for code, values in (gge or {}).items():
        execute(
            conn,
            "INSERT INTO fact_gge_limit_input "
            "(import_batch_id, gge_group_id, gge_current_limit_rub, adjustment_rub, "
            " adjustment_note) "
            "SELECT :batch_id, gge_group_id, :limit, :adjustment, :note "
            "FROM dim_gge_group WHERE code = :code",
            batch_id=batch_id,
            limit=_money(values["limit"]),
            adjustment=_money(values.get("adjustment")),
            note=values.get("note"),
            code=code,
        )
    if make_active:
        activate_limits(conn, batch_id, year=year)
    return batch_id


def activate_limits(conn: Connection, batch_id: int, *, year: int = YEAR) -> None:
    """Делает загрузку `LIMITS_INPUT` активной версией года (как применение или откат)."""
    activate(conn, dataset_type="LIMITS_INPUT", batch_id=batch_id, periods=[period_of(year, 1)])


def all_articles(**values: Any) -> dict[str, dict[str, Any]]:
    """Все 19 статей справочника с одинаковыми входными значениями."""
    return {code: dict(values) for code in ARTICLE_CODES}


def set_mapping(conn: Connection, article: str, category: str, **fields: Any) -> None:
    """Меняет правило маппинга статьи на категорию (в откатываемой транзакции теста)."""
    assignments = ", ".join(f"{name} = :{name}" for name in fields)
    execute(
        conn,
        f"UPDATE map_limit_article_category SET {assignments} "
        "WHERE limit_article_id = (SELECT limit_article_id FROM dim_limit_article "
        "                          WHERE code = :article) "
        "  AND category_id = (SELECT category_id FROM dim_category WHERE code = :category)",
        article=article,
        category=category,
        **fields,
    )


def mapping_count(conn: Connection) -> int:
    return int(scalar(conn, "SELECT count(*) FROM map_limit_article_category"))


def _money(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


ARTICLE_CODES = (
    "SALARY_NTH",
    "SOCIAL_INS_NTH",
    "SALARY_CTR",
    "SOCIAL_INS_CTR",
    "CATERING",
    "ACCOMMODATION",
    "APARTMENT_RENT",
    "PATENTS",
    "MEDICINE",
    "PPE",
    "AIR_TICKETS",
    "WORKER_TRANSPORT",
    "OFFICE_RENT",
    "MATERIALS",
    "EQUIPMENT",
    "SUBCONTRACT_SMR",
    "SUBCONTRACT_PIR",
    "TRANSPORT_SERVICES",
    "SCAFFOLD_RENT",
)
GGE_CODES = (
    "DIRECT_LABOR_NTH",
    "OVERHEAD",
    "MATERIALS",
    "EQUIPMENT",
    "PIR",
    "MACHINE_OPERATION",
)
