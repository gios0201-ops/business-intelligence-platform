"""Версии плана: применение без активации, явная активация, инварианты (этап 12, D85–D90)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from typing import Any

import pytest
from sqlalchemy import event, text

from app.services.calculations import queries
from app.services.plans import activation
from app.services.plans.errors import PlanVersionNotFoundError, PlanVersionNotReadyError
from app.services.plans.service import PlanVersionService
from tests.integration.imports_admin_helpers import YEAR, Workflow, fact_rows
from tests.integration.plans_helpers import (
    active_count,
    dashboard_json,
    import_plan,
    income_plan,
    plan_audit,
    statuses,
    version_id,
)
from tests.integration.test_user_management_service import (
    LOCK_WAIT_TIMEOUT_SECONDS,
    wait_for_lock_waiter,
)

# Годовой план дохода: 12 месяцев × сумма версии, млн ₽ → рубли.
V1_INCOME = "12000000.00"
V2_INCOME = "24000000.00"


@pytest.fixture
def plans(workflow: Workflow) -> PlanVersionService:
    return PlanVersionService(workflow.engine)


def item(service: PlanVersionService, code: str) -> Any:
    return next(
        version for version in service.list_versions(year=YEAR).items if version.code == code
    )


# --- применение не активирует ------------------------------------------------------------------


def test_apply_writes_version_data_but_does_not_activate_it(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    outcome = import_plan(workflow, "SYNTH_2027_V1", 1)

    version = item(plans, "SYNTH_2027_V1")
    assert outcome.applied and not outcome.plan_version_activated
    assert (version.status, version.is_active) == ("DRAFT", False)
    assert (version.has_applied_data, version.can_activate) == (True, True)
    assert version.activation_block_reason is None
    assert version.coverage.periods == tuple(YEAR * 100 + month for month in range(1, 13))
    assert (version.coverage.covered_months, version.coverage.is_complete) == (12, True)
    assert version.coverage.plan_rows == 12
    payload = dashboard_json(workflow.engine)
    assert payload["meta"]["plan_version_code"] is None
    assert income_plan(payload) is None
    assert plan_audit(workflow.engine) == []


# --- активация и повторная активация --------------------------------------------------------------


def test_activation_switches_version_and_reactivation_restores_previous(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2)
    v1, v2 = (
        version_id(workflow.engine, "SYNTH_2027_V1"),
        version_id(workflow.engine, "SYNTH_2027_V2"),
    )

    first = plans.activate(workflow.actor, v1)
    assert (first.status, first.is_active, first.activation_block_reason) == (
        "ACTIVE",
        True,
        "ALREADY_ACTIVE",
    )
    assert first.activated_by == workflow.actor.email
    payload = dashboard_json(workflow.engine)
    assert (payload["meta"]["plan_version_code"], income_plan(payload)) == (
        "SYNTH_2027_V1",
        V1_INCOME,
    )

    plans.activate(workflow.actor, v2)
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ARCHIVED", "SYNTH_2027_V2": "ACTIVE"}
    payload = dashboard_json(workflow.engine)
    assert (payload["meta"]["plan_version_code"], income_plan(payload)) == (
        "SYNTH_2027_V2",
        V2_INCOME,
    )

    # Возврат к прежнему плану — активация прежней версии, без повторного импорта.
    assert item(plans, "SYNTH_2027_V1").can_activate
    plans.activate(workflow.actor, v1)
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ACTIVE", "SYNTH_2027_V2": "ARCHIVED"}
    payload = dashboard_json(workflow.engine)
    assert (payload["meta"]["plan_version_code"], income_plan(payload)) == (
        "SYNTH_2027_V1",
        V1_INCOME,
    )

    assert plan_audit(workflow.engine) == [
        (
            str(v1),
            workflow.admin_id,
            {
                "year": YEAR,
                "new_plan_version_code": "SYNTH_2027_V1",
                "previous_plan_version_code": None,
            },
        ),
        (
            str(v2),
            workflow.admin_id,
            {
                "year": YEAR,
                "new_plan_version_code": "SYNTH_2027_V2",
                "previous_plan_version_code": "SYNTH_2027_V1",
            },
        ),
        (
            str(v1),
            workflow.admin_id,
            {
                "year": YEAR,
                "new_plan_version_code": "SYNTH_2027_V1",
                "previous_plan_version_code": "SYNTH_2027_V2",
            },
        ),
    ]


def test_activating_active_version_is_idempotent_without_audit(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    v1 = version_id(workflow.engine, "SYNTH_2027_V1")
    first = plans.activate(workflow.actor, v1)

    again = plans.activate(workflow.actor, v1)

    assert again == first
    assert len(plan_audit(workflow.engine)) == 1


# --- предусловия ----------------------------------------------------------------------------------


def test_version_without_applied_data_cannot_be_activated(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_EMPTY", 1, apply=False)
    empty = version_id(workflow.engine, "SYNTH_2027_EMPTY")

    version = item(plans, "SYNTH_2027_EMPTY")
    assert (version.has_applied_data, version.can_activate) == (False, False)
    assert version.activation_block_reason == "NO_APPLIED_DATA"
    assert version.coverage.periods == () and version.coverage.first_period is None
    with pytest.raises(PlanVersionNotReadyError):
        plans.activate(workflow.actor, empty)
    with pytest.raises(PlanVersionNotFoundError):
        plans.activate(workflow.actor, 999_999)

    assert statuses(workflow.engine) == {"SYNTH_2027_EMPTY": "DRAFT"}
    assert plan_audit(workflow.engine) == []


def test_partial_coverage_is_reported_and_activation_is_allowed(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_Q1", 3, months=(1, 2, 3))

    version = item(plans, "SYNTH_2027_Q1")
    assert version.coverage.covered_months == 3
    assert (version.coverage.first_period, version.coverage.last_period) == (202701, 202703)
    assert not version.coverage.is_complete and version.can_activate
    assert plans.activate(workflow.actor, version.plan_version_id).is_active


# --- данные активной версии: дополнительный импорт и откат ----------------------------------------


def test_additional_import_into_active_version_needs_no_reactivation(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    v1 = version_id(workflow.engine, "SYNTH_2027_V1")
    plans.activate(workflow.actor, v1)

    import_plan(workflow, "SYNTH_2027_V1", 5, months=(1,))

    payload = dashboard_json(workflow.engine)
    # Январь заменён новым батчем той же версии: 5 + 11 × 1 млн ₽.
    assert (payload["meta"]["plan_version_code"], income_plan(payload)) == (
        "SYNTH_2027_V1",
        "16000000.00",
    )
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ACTIVE"}
    assert len(plan_audit(workflow.engine)) == 1


def test_rollback_inside_active_version_keeps_selection_even_without_data(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    base = import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2)
    v1 = version_id(workflow.engine, "SYNTH_2027_V1")
    plans.activate(workflow.actor, v1)
    january = import_plan(workflow, "SYNTH_2027_V1", 5, months=(1,))

    workflow.service.rollback(workflow.actor, january.batch_id, reason="ошибочный январь")
    payload = dashboard_json(workflow.engine)
    assert (payload["meta"]["plan_version_code"], income_plan(payload)) == (
        "SYNTH_2027_V1",
        V1_INCOME,
    )

    workflow.service.rollback(workflow.actor, base.batch_id, reason="весь план ошибочен")

    version = item(plans, "SYNTH_2027_V1")
    # Выбор не переключается на другую версию автоматически: план в Dashboard пуст.
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ACTIVE", "SYNTH_2027_V2": "DRAFT"}
    assert (version.is_active, version.has_applied_data, version.coverage.covered_months) == (
        True,
        False,
        0,
    )
    payload = dashboard_json(workflow.engine)
    assert (payload["meta"]["plan_version_code"], income_plan(payload)) == ("SYNTH_2027_V1", None)


# --- CLI и прочие пути активации ------------------------------------------------------------------


def test_import_activate_flag_activates_only_after_successful_apply(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    not_applied = import_plan(workflow, "SYNTH_2027_V1", 1, apply=False, activate=True)
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "DRAFT"}
    assert not not_applied.plan_version_activated

    applied = import_plan(workflow, "SYNTH_2027_V2", 2, activate=True)

    assert applied.applied and applied.plan_version_activated
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "DRAFT", "SYNTH_2027_V2": "ACTIVE"}
    assert [entry[1] for entry in plan_audit(workflow.engine)] == [workflow.admin_id]


def test_activation_in_one_year_does_not_touch_other_years(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    legacy = import_plan(workflow, "LEGACY_STYLE_2026_V1", 1, year=2026, activate=True)
    import_plan(workflow, "SYNTH_2026_V2", 2, year=2026)
    import_plan(workflow, "SYNTH_2027_V1", 1)

    plans.activate(workflow.actor, version_id(workflow.engine, "SYNTH_2027_V1"))

    assert legacy.plan_version_activated
    assert statuses(workflow.engine, 2026) == {
        "LEGACY_STYLE_2026_V1": "ACTIVE",
        "SYNTH_2026_V2": "DRAFT",
    }
    assert active_count(workflow.engine, 2026) == 1 and active_count(workflow.engine) == 1


def test_list_filters_years_and_uses_two_queries(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2026_V1", 1, year=2026)
    import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2, months=(1, 2))
    workflow.upload("FIN_FACT", fact_rows(1))

    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(workflow.engine, "before_cursor_execute", listener)
    try:
        everything = plans.list_versions()
    finally:
        event.remove(workflow.engine, "before_cursor_execute", listener)

    assert [(v.year, v.code) for v in everything.items] == [
        (2027, "SYNTH_2027_V1"),
        (2027, "SYNTH_2027_V2"),
        (2026, "SYNTH_2026_V1"),
    ]
    assert len([s for s in statements if s.lstrip().upper().startswith("SELECT")]) == 2
    assert {2026, 2027} <= set(everything.years)
    assert [v.code for v in plans.list_versions(year=2026).items] == ["SYNTH_2026_V1"]
    assert plans.list_versions(year=2030).items == ()


# --- конкурентность -------------------------------------------------------------------------------


def test_concurrent_activations_leave_exactly_one_active_version(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2)
    ids = [version_id(workflow.engine, code) for code in ("SYNTH_2027_V1", "SYNTH_2027_V2")]

    for _ in range(5):
        barrier = Barrier(2)

        def activate(target: int, barrier: Barrier = barrier) -> Any:
            barrier.wait()
            return plans.activate(workflow.actor, target)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = [future.result() for future in [executor.submit(activate, i) for i in ids]]

        assert all(result.plan_version_id in ids for result in results)
        assert active_count(workflow.engine) == 1
        assert sorted(statuses(workflow.engine).values()) in (
            ["ACTIVE", "ARCHIVED"],
            ["ACTIVE", "DRAFT"],
        )


def test_activation_waits_for_year_lock_and_sees_committed_switch(
    workflow: Workflow, plans: PlanVersionService
) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2)
    v1, v2 = (
        version_id(workflow.engine, "SYNTH_2027_V1"),
        version_id(workflow.engine, "SYNTH_2027_V2"),
    )
    plans.activate(workflow.actor, v1)

    with workflow.engine.connect() as blocker, ThreadPoolExecutor(max_workers=1) as executor:
        transaction = blocker.begin()
        activation.activate_plan_version(
            blocker, v2, changed_by=workflow.admin_id, occurred_at=datetime.now(UTC)
        )
        future = executor.submit(plans.activate, workflow.actor, v1)
        wait_for_lock_waiter(workflow.engine)
        # До фиксации блокирующей транзакции второй запрос ждёт и ничего не меняет.
        assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ACTIVE", "SYNTH_2027_V2": "DRAFT"}
        transaction.commit()

        result = future.result(timeout=LOCK_WAIT_TIMEOUT_SECONDS)

    assert result.is_active and result.plan_version_id == v1
    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ACTIVE", "SYNTH_2027_V2": "ARCHIVED"}
    assert [entry[2]["previous_plan_version_code"] for entry in plan_audit(workflow.engine)] == [
        None,
        "SYNTH_2027_V1",
        "SYNTH_2027_V2",
    ]


# --- согласованность снимка Dashboard -------------------------------------------------------------


def test_dashboard_request_uses_one_plan_version_while_activation_commits(
    workflow: Workflow, plans: PlanVersionService, monkeypatch: pytest.MonkeyPatch
) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2)
    v1, v2 = (
        version_id(workflow.engine, "SYNTH_2027_V1"),
        version_id(workflow.engine, "SYNTH_2027_V2"),
    )
    plans.activate(workflow.actor, v1)
    expected_v1 = dashboard_json(workflow.engine)
    original = queries.load_active_versions

    def activate_in_the_middle(*args: Any, **kwargs: Any) -> Any:
        # Указатели уже прочитаны, версия плана и строки плана — ещё нет.
        versions = original(*args, **kwargs)
        plans.activate(workflow.actor, v2)
        return versions

    monkeypatch.setattr(queries, "load_active_versions", activate_in_the_middle)
    during = dashboard_json(workflow.engine)
    monkeypatch.setattr(queries, "load_active_versions", original)
    after = dashboard_json(workflow.engine)

    assert statuses(workflow.engine) == {"SYNTH_2027_V1": "ARCHIVED", "SYNTH_2027_V2": "ACTIVE"}
    # Весь ответ, начатый на V1, остаётся ответом V1: метаданные и все блоки плана.
    assert during == expected_v1
    assert (after["meta"]["plan_version_code"], income_plan(after)) == ("SYNTH_2027_V2", V2_INCOME)


def test_database_rejects_second_active_version_of_a_year(workflow: Workflow) -> None:
    import_plan(workflow, "SYNTH_2027_V1", 1)
    import_plan(workflow, "SYNTH_2027_V2", 2)

    with pytest.raises(Exception, match="uq_plan_version_active_year"):
        with workflow.engine.begin() as connection:
            connection.execute(
                text("UPDATE plan_version SET status = 'ACTIVE' WHERE year = :y"), {"y": YEAR}
            )

    assert active_count(workflow.engine) == 0
