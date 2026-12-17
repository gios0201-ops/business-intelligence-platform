"""Восстановление дат актуализации по журналу версий (D161).

Источник — только `dataset_version_log`: период, реально затронутый успешным применением, и
момент этого применения. Ни имя файла, ни время файла на диске в расчёт не входят.
"""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Engine, text

from app.services.imports.application import backfill
from tests.integration.imports_admin_helpers import YEAR, Workflow
from tests.integration.imports_helpers import fact_row

JANUARY = YEAR * 100 + 1
FEBRUARY = YEAR * 100 + 2
MARCH = YEAR * 100 + 3

APPLIED_ON = datetime(YEAR, 9, 28, 10, 21, tzinfo=UTC)
LATER = datetime(YEAR, 9, 29, 6, 40, tzinfo=UTC)


def rows(months: tuple[int, ...], amount: float = 1.5) -> list[dict[str, Any]]:
    return [fact_row(date(YEAR, month, 10), amount=amount) for month in months]


def dates_of(engine: Engine) -> dict[int, date]:
    with engine.connect() as connection:
        return {
            row.period_id: row.actualization_date
            for row in connection.execute(
                text("SELECT period_id, actualization_date FROM period_actualization")
            )
        }


def forget_dates(engine: Engine) -> None:
    """Состояние «данные применены до появления дат»: строки дат удаляются."""
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM period_actualization"))


def backdate(engine: Engine, batch_id: int, moment: datetime) -> None:
    """Состаривает записи журнала версий: так выглядит загрузка, применённая раньше.

    Журнал пишется часами БД, а не часами сервиса, поэтому «историю» в тесте приходится
    задавать прямо. Это данные теста, а не обход правила: восстановление читает журнал как
    есть и другого источника не знает.
    """
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE dataset_version_log SET changed_at = :moment "
                "WHERE batch_id = :batch_id AND action = 'ACTIVATE' AND reason = 'APPLY'"
            ),
            {"moment": moment, "batch_id": batch_id},
        )


def plan_of(engine: Engine) -> backfill.BackfillPlan:
    with engine.connect() as connection:
        return backfill.plan_backfill(connection)


def test_dry_run_derives_the_date_of_the_last_apply(workflow: Workflow) -> None:
    """Сухой прогон выводит дату последнего применения и ничего не меняет."""
    details = workflow.upload("FIN_FACT", rows((1, 2, 3)))
    workflow.apply(details.item.batch_id)
    backdate(workflow.engine, details.item.batch_id, APPLIED_ON)
    forget_dates(workflow.engine)

    plan = plan_of(workflow.engine)

    assert {row.period_id: row.derived_date for row in plan.rows} == {
        JANUARY: APPLIED_ON.date(),
        FEBRUARY: APPLIED_ON.date(),
        MARCH: APPLIED_ON.date(),
    }
    assert plan.deterministic
    assert len(plan.changing) == 3
    # Сухой прогон ничего не записал.
    assert dates_of(workflow.engine) == {}


def test_backfill_writes_the_derived_dates(workflow: Workflow) -> None:
    details = workflow.upload("FIN_FACT", rows((1, 2, 3)))
    workflow.apply(details.item.batch_id)
    backdate(workflow.engine, details.item.batch_id, APPLIED_ON)
    forget_dates(workflow.engine)

    with workflow.engine.begin() as connection:
        updated = backfill.apply_backfill(connection, backfill.plan_backfill(connection))

    assert set(updated) == {JANUARY, FEBRUARY, MARCH}
    assert dates_of(workflow.engine) == {
        JANUARY: APPLIED_ON.date(),
        FEBRUARY: APPLIED_ON.date(),
        MARCH: APPLIED_ON.date(),
    }


def test_last_apply_wins_per_period(workflow: Workflow) -> None:
    """У месяца берётся дата последнего применения, затронувшего именно его."""
    first = workflow.upload("FIN_FACT", rows((1, 2, 3)))
    workflow.apply(first.item.batch_id)
    backdate(workflow.engine, first.item.batch_id, APPLIED_ON)
    second = workflow.upload("FIN_FACT", rows((1, 2, 3), amount=2))
    workflow.apply(second.item.batch_id, selected_periods=[JANUARY])
    backdate(workflow.engine, second.item.batch_id, LATER)
    forget_dates(workflow.engine)

    with workflow.engine.begin() as connection:
        backfill.apply_backfill(connection, backfill.plan_backfill(connection))

    assert dates_of(workflow.engine) == {
        JANUARY: LATER.date(),
        FEBRUARY: APPLIED_ON.date(),
        MARCH: APPLIED_ON.date(),
    }


def test_backfill_writes_audit_with_its_own_source(workflow: Workflow) -> None:
    details = workflow.upload("FIN_FACT", rows((1,)))
    workflow.apply(details.item.batch_id)
    backdate(workflow.engine, details.item.batch_id, APPLIED_ON)
    forget_dates(workflow.engine)

    with workflow.engine.begin() as connection:
        backfill.apply_backfill(connection, backfill.plan_backfill(connection))

    with workflow.engine.connect() as connection:
        payload = connection.execute(
            text(
                "SELECT payload FROM audit_log "
                "WHERE action = 'PERIOD_ACTUALIZATION_DATE_CHANGED' "
                "AND payload->>'source' = :source ORDER BY id DESC LIMIT 1"
            ),
            {"source": backfill.BACKFILL_SOURCE},
        ).scalar_one()

    assert payload["source"] == "HISTORICAL_BACKFILL"
    assert payload["periods"] == [JANUARY]
    assert payload["new_dates"][str(JANUARY)] == APPLIED_ON.date().isoformat()
    assert payload["source_batches"][str(JANUARY)] == details.item.batch_id


def test_backfill_does_not_touch_business_data(workflow: Workflow) -> None:
    details = workflow.upload("FIN_FACT", rows((1, 2)))
    workflow.apply(details.item.batch_id)
    backdate(workflow.engine, details.item.batch_id, APPLIED_ON)
    forget_dates(workflow.engine)

    def fingerprints() -> dict[str, str]:
        tables = ("fact_finance", "import_batch", "dataset_version_active", "period_data_status")
        with workflow.engine.connect() as connection:
            return {
                table: connection.execute(
                    text(
                        f"SELECT coalesce(md5(string_agg(md5(to_jsonb(x)::text), '' "  # noqa: S608
                        f"ORDER BY md5(to_jsonb(x)::text))), 'empty') FROM {table} x"
                    )
                ).scalar_one()
                for table in tables
            }

    before = fingerprints()
    with workflow.engine.begin() as connection:
        backfill.apply_backfill(connection, backfill.plan_backfill(connection))

    assert fingerprints() == before


def test_repeated_backfill_changes_nothing(workflow: Workflow) -> None:
    details = workflow.upload("FIN_FACT", rows((1, 2)))
    workflow.apply(details.item.batch_id)
    backdate(workflow.engine, details.item.batch_id, APPLIED_ON)
    forget_dates(workflow.engine)

    with workflow.engine.begin() as connection:
        backfill.apply_backfill(connection, backfill.plan_backfill(connection))
    with workflow.engine.begin() as connection:
        again = backfill.apply_backfill(connection, backfill.plan_backfill(connection))

    assert again == ()


def test_manual_date_is_replaced_by_the_derived_one(workflow: Workflow) -> None:
    """Восстановление опирается на историю, а не на то, что стоит в таблице сейчас."""
    details = workflow.upload("FIN_FACT", rows((1,)))
    workflow.apply(details.item.batch_id)
    backdate(workflow.engine, details.item.batch_id, APPLIED_ON)
    with workflow.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE period_actualization SET actualization_date = :value "
                "WHERE period_id = :period"
            ),
            {"value": date(YEAR, 1, 1), "period": JANUARY},
        )

    plan = plan_of(workflow.engine)

    assert plan.changing[0].current_date == date(YEAR, 1, 1)
    assert plan.changing[0].derived_date == APPLIED_ON.date()
