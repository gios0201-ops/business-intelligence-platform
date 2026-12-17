"""Дата актуализации месяца: откуда она берётся и как складывается для периода (D155, D156).

Главное обещание: у месяца одна дата на весь BI. Её ставит успешное применение файла по
серверному времени; администратор может исправить её отдельным действием. Ни активация
прежней версии, ни неудачное применение её не двигают.
"""

from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.services.calculations.context import build_calculation_context
from app.services.imports.application import periods as periods_module
from app.services.imports.application.import_service import ImportService
from app.services.imports.application.periods import ClosedPeriodError
from tests.integration.imports_admin_helpers import YEAR, Workflow
from tests.integration.imports_helpers import (
    PERSONNEL_WORKERS,
    fact_row,
    headcount_row,
    set_period_status,
)

JANUARY = YEAR * 100 + 1
FEBRUARY = YEAR * 100 + 2
MARCH = YEAR * 100 + 3

APPLIED_ON = date(YEAR, 9, 29)
LATER = date(YEAR, 10, 5)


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


def state(engine: Engine, periods: tuple[int, ...]) -> Any:
    """Состояние актуализации выбранных месяцев — то, что уходит в ответ API."""
    with engine.connect() as connection:
        context = build_calculation_context(connection, year=YEAR)
        return context.actualization_state(periods)


def audit_payloads(engine: Engine) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            row.payload
            for row in connection.execute(
                text(
                    "SELECT payload FROM audit_log "
                    "WHERE action = 'PERIOD_ACTUALIZATION_DATE_CHANGED' ORDER BY id"
                )
            )
        ]


def service_at(workflow: Workflow, moment: datetime) -> ImportService:
    """Прикладной сервис с заданным временем: тест выбирает момент применения."""
    return workflow.imports_at(moment)


# --- дату ставит применение ---------------------------------------------------------------


def test_successful_apply_dates_the_months_it_actualized(workflow: Workflow) -> None:
    moment = datetime(YEAR, 9, 29, 10, 30, tzinfo=UTC)
    details = workflow.upload("FIN_FACT", rows((1, 2, 3)))
    service_at(workflow, moment).apply_validated_batch(
        details.item.batch_id,
        actor_email=workflow.actor.email,
        selected_periods=[JANUARY, FEBRUARY],
    )

    stored = dates_of(workflow.engine)
    assert stored == {JANUARY: APPLIED_ON, FEBRUARY: APPLIED_ON}
    # Март в актуализацию не входил: его дата не появилась.
    assert MARCH not in stored


def test_apply_overwrites_the_previous_date(workflow: Workflow) -> None:
    first = datetime(YEAR, 9, 29, 10, 0, tzinfo=UTC)
    second = datetime(YEAR, 10, 5, 8, 0, tzinfo=UTC)
    details = workflow.upload("FIN_FACT", rows((1,)))
    service_at(workflow, first).apply_validated_batch(
        details.item.batch_id, actor_email=workflow.actor.email
    )
    assert dates_of(workflow.engine)[JANUARY] == APPLIED_ON

    again = workflow.upload("FIN_FACT", rows((1,), amount=2))
    service_at(workflow, second).apply_validated_batch(
        again.item.batch_id, actor_email=workflow.actor.email
    )

    # Дата показывает последнюю актуализацию месяца, а не первую.
    assert dates_of(workflow.engine)[JANUARY] == LATER


def test_date_follows_the_server_clock_across_midnight(workflow: Workflow) -> None:
    """Дата берётся из серверного времени применения, а не из файла и не из часов клиента."""
    late = datetime(YEAR, 9, 29, 23, 59, tzinfo=UTC)
    details = workflow.upload("FIN_FACT", rows((1,)))
    service_at(workflow, late).apply_validated_batch(
        details.item.batch_id, actor_email=workflow.actor.email
    )
    assert dates_of(workflow.engine)[JANUARY] == date(YEAR, 9, 29)

    after = datetime(YEAR, 9, 30, 0, 1, tzinfo=UTC)
    again = workflow.upload("FIN_FACT", rows((1,), amount=2))
    service_at(workflow, after).apply_validated_batch(
        again.item.batch_id, actor_email=workflow.actor.email
    )
    assert dates_of(workflow.engine)[JANUARY] == date(YEAR, 9, 30)


def test_failed_apply_leaves_the_date_untouched(workflow: Workflow) -> None:
    moment = datetime(YEAR, 9, 29, 10, 0, tzinfo=UTC)
    details = workflow.upload("FIN_FACT", rows((1, 2)))
    service_at(workflow, moment).apply_validated_batch(
        details.item.batch_id, actor_email=workflow.actor.email
    )
    workflow.imports.change_period_status(
        "FIN_FACT", FEBRUARY, to_status="CLOSED", reason="закрыт для проверки"
    )
    second = workflow.upload("FIN_FACT", rows((1, 2), amount=2))

    with pytest.raises(ClosedPeriodError):
        service_at(workflow, datetime(YEAR, 10, 5, 8, 0, tzinfo=UTC)).apply_validated_batch(
            second.item.batch_id, actor_email=workflow.actor.email
        )

    # Закрытый месяц отменяет операцию целиком: не изменилась и дата января.
    assert dates_of(workflow.engine) == {JANUARY: APPLIED_ON, FEBRUARY: APPLIED_ON}


def test_restoring_an_older_version_keeps_the_date(workflow: Workflow) -> None:
    first = workflow.applied("FIN_FACT", rows((1,)))
    second = workflow.upload("FIN_FACT", rows((1,), amount=2)).item.batch_id
    workflow.apply(second)
    before = dates_of(workflow.engine)[JANUARY]

    workflow.service.activate(workflow.actor, first)

    # Возврат прежней версии — не актуализация: дату двигает только применение или человек.
    assert dates_of(workflow.engine)[JANUARY] == before


def test_annual_dataset_does_not_date_the_month(workflow: Workflow) -> None:
    workflow.applied("OPENING_BALANCE", [{"year": YEAR, "amount": "100"}])

    # Годовой остаток не обновляет данные января: датировать месяц ему нечем.
    assert dates_of(workflow.engine) == {}


def test_audit_names_the_source_and_the_batch(workflow: Workflow) -> None:
    workflow.applied("FIN_FACT", rows((1, 2)))

    payload = audit_payloads(workflow.engine)[-1]
    assert payload["source"] == "IMPORT_APPLY"
    assert sorted(payload["periods"]) == [JANUARY, FEBRUARY]
    assert payload["previous_dates"] == {str(JANUARY): None, str(FEBRUARY): None}
    assert payload["version_no"] == 1
    assert "batch_id" in payload
    # Набор данных в событии не нужен: дата относится к месяцу целиком (D155).
    assert "dataset_type" not in payload


# --- агрегат для выбранного периода -----------------------------------------------------------


def test_month_reports_its_own_date(workflow: Workflow) -> None:
    details = workflow.upload("FIN_FACT", rows((1,)))
    service_at(workflow, datetime(YEAR, 9, 29, 9, 0, tzinfo=UTC)).apply_validated_batch(
        details.item.batch_id, actor_email=workflow.actor.email
    )

    result = state(workflow.engine, (JANUARY,))

    assert result.status == "COMPLETE"
    assert result.effective_date == APPLIED_ON
    assert result.missing_periods == ()


def test_range_reports_the_oldest_date(workflow: Workflow) -> None:
    january = workflow.upload("FIN_FACT", rows((1,)))
    service_at(workflow, datetime(YEAR, 9, 25, 9, 0, tzinfo=UTC)).apply_validated_batch(
        january.item.batch_id, actor_email=workflow.actor.email
    )
    february = workflow.upload("FIN_FACT", rows((2,)))
    service_at(workflow, datetime(YEAR, 9, 29, 9, 0, tzinfo=UTC)).apply_validated_batch(
        february.item.batch_id, actor_email=workflow.actor.email
    )

    assert state(workflow.engine, (FEBRUARY,)).effective_date == APPLIED_ON
    both = state(workflow.engine, (JANUARY, FEBRUARY))
    # Диапазон целиком актуален только до самой старой из дат своих месяцев.
    assert both.status == "COMPLETE"
    assert both.effective_date == date(YEAR, 9, 25)


def test_month_without_a_date_makes_the_range_incomplete(workflow: Workflow) -> None:
    workflow.applied("FIN_FACT", rows((1, 2)))
    workflow.applied_without_date("FIN_FACT", rows((3,)))

    result = state(workflow.engine, (JANUARY, FEBRUARY, MARCH))

    # Общей даты не существует: показать минимум значило бы соврать про март.
    assert result.status == "INCOMPLETE"
    assert result.effective_date is None
    assert result.missing_periods == (MARCH,)


def test_period_without_any_date_states_nothing(workflow: Workflow) -> None:
    workflow.applied_without_date("FIN_FACT", rows((1, 2)))

    result = state(workflow.engine, (JANUARY, FEBRUARY))

    assert result.status == "NONE"
    assert result.effective_date is None


def test_months_without_data_are_not_counted_as_missing(workflow: Workflow) -> None:
    workflow.applied("FIN_FACT", rows((1,)))

    # Февраля в данных нет: актуализировать в нём нечего, и неполнотой это не является.
    result = state(workflow.engine, (JANUARY, FEBRUARY))

    assert result.status == "COMPLETE"


def test_second_dataset_does_not_affect_completeness(workflow: Workflow) -> None:
    """Дата у месяца одна: наличие второго набора данных на полноту не влияет (D155).

    Раньше месяц с датой у денег и без даты у численности показывался как «не полностью» —
    именно это и убрано.
    """
    # Численность за январь пришла раньше и месяц не датировала (данные прежних версий).
    workflow.applied_without_date(
        "HEADCOUNT_FACT", [headcount_row(date(YEAR, 1, 1), PERSONNEL_WORKERS, value=12)]
    )
    assert state(workflow.engine, (JANUARY,)).status == "NONE"

    workflow.applied("FIN_FACT", rows((1,)))

    result = state(workflow.engine, (JANUARY,))
    assert result.status == "COMPLETE"
    assert result.missing_periods == ()


# --- ручная правка и следующее применение (D154, D156) -------------------------------------


def set_manually(workflow: Workflow, period_ids: tuple[int, ...], value: date) -> None:
    """Ручная простановка даты администратором — тот же путь, что у действия ADMIN."""
    with workflow.engine.begin() as connection:
        periods_module.set_actualization_date(
            connection, period_ids=list(period_ids), value=value, changed_by=None
        )


def test_manual_date_replaces_the_date_set_by_apply(workflow: Workflow) -> None:
    """Администратор поправил дату: она и становится текущей (D154)."""
    details = workflow.upload("FIN_FACT", rows((1,)))
    service_at(workflow, datetime(YEAR, 9, 29, 10, 0, tzinfo=UTC)).apply_validated_batch(
        details.item.batch_id, actor_email=workflow.actor.email
    )
    assert dates_of(workflow.engine)[JANUARY] == APPLIED_ON

    corrected = date(YEAR, 9, 30)
    set_manually(workflow, (JANUARY,), corrected)

    assert dates_of(workflow.engine)[JANUARY] == corrected


def test_next_apply_overwrites_the_manual_date(workflow: Workflow) -> None:
    """Сценарий §9: авто 29.09 → правка 30.09 → новое применение 05.10 даёт 05.10."""
    first = workflow.upload("FIN_FACT", rows((1,)))
    service_at(workflow, datetime(YEAR, 9, 29, 10, 0, tzinfo=UTC)).apply_validated_batch(
        first.item.batch_id, actor_email=workflow.actor.email
    )
    set_manually(workflow, (JANUARY,), date(YEAR, 9, 30))
    assert dates_of(workflow.engine)[JANUARY] == date(YEAR, 9, 30)

    again = workflow.upload("FIN_FACT", rows((1,), amount=2))
    service_at(workflow, datetime(YEAR, 10, 5, 8, 0, tzinfo=UTC)).apply_validated_batch(
        again.item.batch_id, actor_email=workflow.actor.email
    )

    # Успешное применение — новая фактическая актуализация месяца, ручное значение не «липнет».
    assert dates_of(workflow.engine)[JANUARY] == LATER


def test_partial_apply_dates_only_the_selected_months(workflow: Workflow) -> None:
    """Частичное применение датирует ровно выбранные месяцы, остальные не трогает."""
    first = workflow.upload("FIN_FACT", rows((1, 2)))
    service_at(workflow, datetime(YEAR, 9, 29, 10, 0, tzinfo=UTC)).apply_validated_batch(
        first.item.batch_id, actor_email=workflow.actor.email
    )
    assert dates_of(workflow.engine) == {JANUARY: APPLIED_ON, FEBRUARY: APPLIED_ON}

    again = workflow.upload("FIN_FACT", rows((1, 2), amount=3))
    service_at(workflow, datetime(YEAR, 10, 5, 8, 0, tzinfo=UTC)).apply_validated_batch(
        again.item.batch_id, actor_email=workflow.actor.email, selected_periods=[FEBRUARY]
    )

    assert dates_of(workflow.engine) == {JANUARY: APPLIED_ON, FEBRUARY: LATER}


def test_year_mode_reports_the_date_of_its_closed_months(workflow: Workflow) -> None:
    """Режим «весь год» тоже отвечает «на какую дату» (2.5P).

    У года нет запрошенных месяцев: показана непрерывная цепочка закрытых (D46). Пока
    отметка считалась по запрошенным месяцам, за год она молчала, хотя данные были.
    """
    details = workflow.upload("FIN_FACT", rows((1, 2)))
    service_at(workflow, datetime(YEAR, 9, 29, 10, 0, tzinfo=UTC)).apply_validated_batch(
        details.item.batch_id, actor_email=workflow.actor.email
    )
    with workflow.engine.begin() as connection:
        for period in (JANUARY, FEBRUARY):
            set_period_status(connection, "FIN_FACT", period, "CLOSED")

    with workflow.engine.connect() as connection:
        context = build_calculation_context(connection, year=YEAR)
        year_period = context.period_context(None)
        year_state = context.metadata(year_period).actualization

    assert year_state.status == "COMPLETE"
    assert year_state.effective_date == APPLIED_ON
