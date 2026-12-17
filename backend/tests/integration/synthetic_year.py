"""Канонический синтетический год для слоя расчётов (этап 5B).

Набор собирается прямо в БД, в транзакции фикстуры `conn`, без Excel, legacy-извлечения
и корпоративных значений. Суммы — условные рубли, подобранные так, чтобы каждое правило
слоя расчётов давало различимый результат. Ожидаемые значения записаны отдельно, вручную,
в `synthetic_year_oracle.py` и производственным кодом не вычисляются.

Структура года 2025:

* **Периоды `FIN_FACT` и `HEADCOUNT_FACT`:** январь–март `CLOSED`, апрель `OPEN`,
  май–декабрь без записи (`NO_DATA`).
* **Факт.** Батч A — январь–март. Батч B заменяет только февраль: версия A за февраль
  вытеснена и невидима. Батч C — открытый апрель. В феврале есть настоящий ноль (строка
  `CATERING = 0`) и отрицательное значение (`OTHER_EXPENSES = −20`); в марте у группы
  `PERSONNEL` нет строк (ноль, а не `NULL`). Факт соседнего года 2026 в расчёт не входит.
* **План** активной версии `SYNTH_2025_V1`:
  уровень группы (доходы, персонал), уровень категорий (ФОТ), недопустимая для импорта
  комбинация «группа + категория» в одном периоде (проект, январь — побеждает группа),
  `plan = 0` (прочие, январь) и отсутствие плана (прочие, февраль). Вытесненный батч плана
  активной версии и черновая версия с активным указателем расчёт не меняют.
* **Остаток на начало года** — 1000, `is_confirmed = false`.
* **Численность:** план по дочерним группам рабочих и по РСиС, факт рабочих — только по
  родителю; `NULL` в закрытом марте (РСиС) и в будущем мае.
* **Лимиты:** батч `LIMITS_INPUT` в статусе `VALIDATED` без указателя активности.
"""

from dataclasses import dataclass
from typing import Final

from sqlalchemy import Connection

from tests.integration.calc_fixtures import (
    CLOSED,
    NO_DATA,
    OPEN,
    add_finance_fact,
    add_headcount,
    add_opening_balance,
    add_plan,
    create_batch,
    create_plan_version,
    period_of,
    set_status,
)
from tests.integration.helpers import execute

YEAR: Final = 2025
ACTIVE_PLAN_CODE: Final = "SYNTH_2025_V1"
DRAFT_PLAN_CODE: Final = "SYNTH_2025_DRAFT"

JANUARY: Final = period_of(YEAR, 1)
FEBRUARY: Final = period_of(YEAR, 2)
MARCH: Final = period_of(YEAR, 3)
APRIL: Final = period_of(YEAR, 4)
MAY: Final = period_of(YEAR, 5)
FUTURE_MONTHS: Final = tuple(period_of(YEAR, month) for month in range(5, 13))


@dataclass(frozen=True, slots=True)
class SyntheticYear:
    """Идентификаторы созданных объектов — для тестов переключения версий."""

    year: int
    active_plan_version_id: int
    draft_plan_version_id: int
    fact_batch_main: int
    fact_batch_february: int
    fact_batch_april: int
    plan_batch_superseded: int
    plan_batch_active: int
    limits_batch: int


def build_synthetic_year(conn: Connection) -> SyntheticYear:
    """Создаёт канонический синтетический год в транзакции теста."""
    # --- факт: батч A (январь–март), февраль будет вытеснен ---
    fact_main = add_finance_fact(
        conn,
        {
            JANUARY: {"ADV_SMR": 1000, "SALARY": 300, "CATERING": 100, "MATERIALS": 200, "VAT": 50},
            FEBRUARY: {"ADV_SMR": 700, "SALARY": 300},
            MARCH: {"ADV_SMR": 500, "SALARY": 300, "MATERIALS": 400, "VAT": 30},
        },
    )
    # --- факт: батч B заменяет только февраль ---
    fact_february = add_finance_fact(
        conn,
        {
            FEBRUARY: {
                "ADV_SMR": 800,
                "EXEC_SMR": 200,
                "SALARY": 300,
                "SOCIAL_INS": 90,
                "CATERING": 0,
                "FUEL": 150,
                "OTHER_EXPENSES": -20,
            }
        },
    )
    # --- факт: батч C, открытый апрель ---
    fact_april = add_finance_fact(
        conn, {APRIL: {"ADV_SMR": 100, "SALARY": 310}}, statuses={APRIL: OPEN}
    )
    # --- соседний год: не должен попасть в расчёт 2025 ---
    add_finance_fact(conn, {period_of(YEAR + 1, 1): {"ADV_SMR": 777, "SALARY": 333}})

    # --- план ---
    active_version = create_plan_version(conn, YEAR, code=ACTIVE_PLAN_CODE)
    plan_superseded = add_plan(conn, active_version, {JANUARY: [("INCOME", None, 5000)]})
    execute(
        conn,
        "UPDATE import_batch SET status = 'SUPERSEDED' WHERE batch_id = :batch_id",
        batch_id=plan_superseded,
    )
    plan_rows: dict[int, list[tuple[str, str | None, int]]] = {
        JANUARY: [
            ("INCOME", None, 1200),
            ("PAYROLL", "SALARY", 280),
            ("PAYROLL", "SOCIAL_INS", 80),
            ("PERSONNEL", None, 120),
            ("PROJECT", None, 300),
            ("PROJECT", "MATERIALS", 999),
            ("OTHER", "VAT", 0),
        ],
        FEBRUARY: [
            ("INCOME", None, 900),
            ("PAYROLL", "SALARY", 300),
            ("PAYROLL", "SOCIAL_INS", 100),
            ("PERSONNEL", None, 100),
            ("PROJECT", "MATERIALS", 100),
            ("PROJECT", "FUEL", 100),
        ],
        MARCH: [
            ("INCOME", None, 600),
            ("PAYROLL", "SALARY", 300),
            ("PERSONNEL", None, 100),
            ("PROJECT", None, 500),
            ("OTHER", "VAT", 40),
        ],
        APRIL: [
            ("INCOME", None, 100),
            ("PAYROLL", "SALARY", 300),
            ("PERSONNEL", None, 100),
            ("PROJECT", None, 100),
            ("OTHER", "VAT", 10),
        ],
    }
    for period in FUTURE_MONTHS:
        plan_rows[period] = [("INCOME", None, 1000), ("PAYROLL", "SALARY", 300)]
    plan_active = add_plan(conn, active_version, plan_rows)

    draft_version = create_plan_version(conn, YEAR, code=DRAFT_PLAN_CODE, active=False)
    add_plan(
        conn,
        draft_version,
        {
            JANUARY: [("INCOME", None, 99999), ("PAYROLL", "SALARY", 99999)],
            MAY: [("OTHER", "LEASING", 99999)],
        },
    )

    # --- остаток на начало года ---
    add_opening_balance(conn, YEAR, 1000, is_confirmed=False)

    # --- численность ---
    add_headcount(
        conn,
        "PLAN",
        {
            period_of(YEAR, month): {"WORKERS_BUILDERS": 100, "WORKERS_DRIVERS": 10, "RSIS": 20}
            for month in range(1, 13)
        },
    )
    add_headcount(
        conn,
        "FACT",
        {
            JANUARY: {"WORKERS": 105, "RSIS": 19},
            FEBRUARY: {"WORKERS": 108, "RSIS": 21},
            MARCH: {"WORKERS": 111, "RSIS": None},
            APRIL: {"WORKERS": 200, "RSIS": 25},
            MAY: {"WORKERS": None, "RSIS": None},
        },
        statuses={APRIL: OPEN, MAY: NO_DATA},
    )

    # --- лимиты: проверены, но не применены ---
    limits_batch = create_batch(
        conn, dataset_type="LIMITS_INPUT", periods=[JANUARY], status="VALIDATED"
    )

    return SyntheticYear(
        year=YEAR,
        active_plan_version_id=active_version,
        draft_plan_version_id=draft_version,
        fact_batch_main=fact_main,
        fact_batch_february=fact_february,
        fact_batch_april=fact_april,
        plan_batch_superseded=plan_superseded,
        plan_batch_active=plan_active,
        limits_batch=limits_batch,
    )


def switch_synthetic_year_versions(conn: Connection, synthetic: SyntheticYear) -> None:
    """Меняет всё, что влияет на расчёт: активную версию факта, статусы и версию плана.

    После переключения: февраль — только `ADV_SMR 5000`, апрель закрыт для финансов и
    численности, активна черновая версия плана (доходы — только январь 99999).
    """
    add_finance_fact(conn, {FEBRUARY: {"ADV_SMR": 5000}})
    set_status(conn, "FIN_FACT", APRIL, CLOSED)
    set_status(conn, "HEADCOUNT_FACT", APRIL, CLOSED)
    execute(
        conn,
        "UPDATE plan_version SET status = 'ARCHIVED' WHERE plan_version_id = :id",
        id=synthetic.active_plan_version_id,
    )
    execute(
        conn,
        "UPDATE plan_version SET status = 'ACTIVE' WHERE plan_version_id = :id",
        id=synthetic.draft_plan_version_id,
    )
