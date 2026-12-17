"""Воспроизводимый набор для локальной Nova BI. Только свежая демонстрационная БД."""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from hashlib import sha256
from itertools import count
from random import Random
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings
from app.core.database import get_engine

_VERSION_NUMBERS = count(1)
CLOSED = "CLOSED"
NO_DATA = "NO_DATA"
YEAR = 2026
GUEST = "director@nova.test"


def demo_enabled(settings: Settings) -> bool:
    return (
        settings.app_env == "development"
        and settings.dev_login_enabled
        and settings.auth_mail_provider == "console"
        and make_url(settings.sqlalchemy_url()).database == "nova_demo"
    )


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar_one()


def execute(conn: Connection, sql: str, **params: Any) -> None:
    conn.execute(text(sql), params)


def id_by_code(conn: Connection, table: str, id_column: str, code: str) -> int:
    return scalar(conn, f"SELECT {id_column} FROM {table} WHERE code = :code", code=code)


def category_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_category", "category_id", code)


def group_id(conn: Connection, code: str) -> int:
    return id_by_code(conn, "dim_group", "group_id", code)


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
        " :period_from, :period_to, :plan_version_id, 'Nova-demo.xlsx', :sha256) "
        "RETURNING batch_id",
        dataset_type=dataset_type,
        status=status,
        source_system=source_system,
        year=min(periods) // 100,
        version_no=next(_VERSION_NUMBERS),
        period_from=min(periods),
        period_to=max(periods),
        plan_version_id=plan_version_id,
        sha256=sha256(f"nova-v1:{dataset_type}:{min(periods)}".encode()).hexdigest(),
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

    По умолчанию все периоды получают статус `CLOSED`: для текущего периода используется `OPEN` или
    `NO_DATA`.
    """
    periods = sorted(rows)
    batch_id = create_batch(conn, dataset_type="FIN_FACT", periods=periods)
    sites = list(conn.execute(text("SELECT site_id FROM dim_site ORDER BY sort_order")).scalars())
    for period, amounts in rows.items():
        month = period % 100
        for index, (code, amount) in enumerate(amounts.items()):
            # Зарплатные статьи закреплены за двумя расчётными центрами.
            site = sites[(index + month) % len(sites)]
            if code in ("SALARY", "SOCIAL_INS"):
                site = sites[0]
            elif code.endswith("_CTR"):
                site = sites[1]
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
        "VALUES (:batch_id, :year, :balance_date, :amount, :confirmed, 'NOVA:opening')",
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
        name=f"Бюджет на {year} год",
        status="ACTIVE" if active else "DRAFT",
    )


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


def _money(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def seed_year(conn: Connection, year: int, opening: int) -> int:
    rng = Random(year)
    categories = conn.execute(
        text(
            "SELECT g.code, c.code FROM dim_category c JOIN dim_group g USING(group_id) "
            "ORDER BY g.sort_order,c.sort_order"
        )
    ).all()
    # Объёмы в тыс. рублей, для остальных статей берётся небольшой случайный бюджет.
    base = dict(
        ADV_SMR=16500,
        EXEC_SMR=31000,
        ADV_PIR=4300,
        EXEC_PIR=8500,
        OTHER_INCOME=700,
        SALARY=16300,
        SOCIAL_INS=4900,
        SALARY_CTR=7100,
        SOCIAL_INS_CTR=2100,
        MATERIALS=7400,
        EQUIPMENT=3900,
        SUBCONTRACT_SMR=2800,
        SUBCONTRACT_PIR=1100,
        VAT=3200,
        CATERING=1100,
    )
    fact: dict[int, dict[str, int]] = {}
    plan: dict[int, list[tuple[str, str, int]]] = {}
    heads: dict[int, dict[str, int]] = {}
    targets: dict[int, dict[str, int]] = {}
    add_opening_balance(conn, year, opening, is_confirmed=True)
    for month in range(1, 13):
        period = period_of(year, month)
        fact[period] = {}
        plan[period] = []
        for group, code in categories:
            season = (82, 89, 95, 96, 105, 107, 110, 115, 111, 101, 103, 116)[month - 1]
            if group not in ("PROJECT", "INCOME"):
                season = 100
            budget = base.get(code, rng.randint(80, 420)) * (100 + 7 * (year - 2024)) * season // 10
            amount = budget * rng.randint(79, 122) // 100
            fact[period][code] = amount
            plan[period].append((group, code, budget))
            opening += amount if group == "INCOME" else -amount
        workers = 225 + (year - 2024) * 10 + min(month, 8)
        targets[period] = {"WORKERS_BUILDERS": workers - 38, "WORKERS_DRIVERS": 38, "RSIS": 98}
        heads[period] = {"WORKERS": workers + rng.randint(-9, 6), "RSIS": rng.randint(91, 101)}
    statuses = {202612: "OPEN"} if year == YEAR else {}
    add_finance_fact(conn, fact, statuses=statuses)
    version = create_plan_version(conn, year, code=f"NOVA_{year}_V1")
    add_plan(conn, version, plan)
    add_headcount(conn, "FACT", heads, statuses=statuses)
    add_headcount(conn, "PLAN", targets)
    articles = {}
    for code in conn.execute(text("SELECT code FROM dim_limit_article ORDER BY code")).scalars():
        category = code.removesuffix("_NTH")
        annual = sum(row.get(category, 0) for row in fact.values())
        if code == "TRANSPORT_SERVICES":
            annual = sum(
                sum(row[k] for k in ("FUEL", "SPECIAL_MACHINERY", "SPARE_PARTS"))
                for row in fact.values()
            )
        articles[code] = {"budget": max(annual, 900000) * rng.randint(88, 130) // 100}
    groups = {
        code: {"limit": million * 1000000}
        for code, million in zip(
            ["DIRECT_LABOR_NTH", "OVERHEAD", "MATERIALS", "EQUIPMENT", "PIR", "MACHINE_OPERATION"],
            [310, 185, 97, 53, 19, 14],
            strict=True,
        )
    }
    add_limits_input(conn, articles, groups, year=year, as_of=date(year, 12, 15))
    execute(
        conn,
        "INSERT INTO period_actualization(period_id,actualization_date) "
        "SELECT period_id, CASE WHEN year = 2026 THEN "
        "DATE '2026-12-15' ELSE make_date(year,12,31) END"
        " FROM dim_period WHERE year=:year",
        year=year,
    )
    for dataset, count_rows in {
        "FIN_FACT": len(categories) * 12,
        "FIN_PLAN": len(categories) * 12,
        "HEADCOUNT_FACT": 24,
        "HEADCOUNT_PLAN": 36,
        "LIMITS_INPUT": len(articles) + len(groups),
        "OPENING_BALANCE": 1,
    }.items():
        execute(
            conn,
            "UPDATE import_batch SET file_name=:name, "
            "uploaded_at=:stamp, validated_at=:stamp, applied_at=:stamp, "
            "rows_total=:n,rows_valid=:n,comment='Сгенерировано локально, без файла' "
            "WHERE year=:year AND dataset_type=:dataset",
            name=f"Nova-{dataset}-{year}.xlsx",
            stamp=date(year, 12, 15 if year == YEAR else 31),
            n=count_rows,
            year=year,
            dataset=dataset,
        )
    return opening


def seed(conn: Connection) -> None:
    if scalar(conn, "SELECT current_database()") != "nova_demo":
        raise RuntimeError("Требуется база nova_demo")
    execute(conn, "SELECT pg_advisory_xact_lock(706027)")
    if scalar(conn, "SELECT to_regclass('public.nova_demo_marker') IS NOT NULL"):
        return
    if scalar(conn, "SELECT EXISTS(SELECT FROM app_user) OR EXISTS(SELECT FROM import_batch)"):
        raise RuntimeError("База содержит сторонние данные")
    execute(
        conn,
        "INSERT INTO dim_period (period_id,year,quarter,month,month_name,month_short,"
        "start_date,end_date) "
        "SELECT 202400+month,2024,quarter,month,month_name,month_short,make_date(2024,month,1), "
        "(make_date(2024,month,1)+interval '1 month -1 day')::date FROM dim_period WHERE year=2025 "
        "ON CONFLICT DO NOTHING",
    )
    for idx, (code, label) in enumerate([("WST", "Запад"), ("EST", "Восток"), ("STH", "Юг")], 3):
        execute(
            conn,
            "INSERT INTO dim_site (code,name,sort_order) VALUES (:code,:label,:idx)",
            code=code,
            label=label,
            idx=idx,
        )
    for email, name, role in [
        (GUEST, "Директор", "USER"),
        ("economist@nova.test", "Экономист", "ADMIN"),
        ("admin@nova.test", "Администратор", "ADMIN"),
    ]:
        uid = scalar(
            conn,
            "INSERT INTO app_user(email,full_name,is_active) VALUES (:email,:name,true) "
            "RETURNING user_id",
            email=email,
            name=name,
        )
        execute(
            conn,
            "INSERT INTO user_role(user_id,role_id) SELECT :uid,role_id FROM role WHERE code=:role",
            uid=uid,
            role=role,
        )
    balance = 95000000
    for year in range(2024, YEAR + 1):
        balance = seed_year(conn, year, balance)
    execute(conn, "CREATE TABLE nova_demo_marker AS SELECT 1 AS version")


if __name__ == "__main__":
    if not demo_enabled(get_settings()):
        raise SystemExit("Требуется локальная конфигурация Nova Demo")
    with get_engine().begin() as connection:
        seed(connection)
