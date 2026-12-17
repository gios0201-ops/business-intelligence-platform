"""Лимиты следуют за активной версией `LIMITS_INPUT`: штатное применение и откат (D118).

Загрузки проходят настоящий Admin workflow (разбор шаблона, применение, откат), расчёт —
в отдельной транзакции `snapshot_connection`, как у HTTP-запроса.
"""

from decimal import Decimal

from app.services.calculations.context import snapshot_connection
from app.services.calculations.dto import LimitsReport
from app.services.calculations.limits import calculate_limits_report
from tests.integration.imports_admin_helpers import YEAR, Workflow
from tests.integration.imports_helpers import GGE_DIRECT_LABOR, GGE_MATERIALS
from tests.integration.test_import_limits_input import ARTICLES, upload


def limits(workflow: Workflow) -> LimitsReport:
    with snapshot_connection(workflow.engine) as connection:
        return calculate_limits_report(connection, year=YEAR)


def budget(result: LimitsReport, code: str) -> Decimal | None:
    return next(item.budget for item in result.articles if item.code == code)


def gge_limit(result: LimitsReport, code: str) -> Decimal | None:
    return next(item.limit for item in result.gge_groups if item.code == code)


def test_limits_follow_applied_version_and_rollback(workflow: Workflow) -> None:
    assert limits(workflow).meta.available is False

    first = upload(workflow).item.batch_id
    workflow.apply(first)
    applied = limits(workflow)

    changed = [
        {"gge_group": GGE_DIRECT_LABOR, "gge_current_limit": 1600},
        {"gge_group": GGE_MATERIALS, "gge_current_limit": 18000},
    ]
    second_rows = [{**row, "budget": 999} for row in ARTICLES[:3]]
    second = upload(workflow, second_rows, changed).item.batch_id
    workflow.apply(second)
    switched = limits(workflow)

    workflow.service.rollback(workflow.actor, second, reason="неверные лимиты")
    restored = limits(workflow)

    assert (applied.meta.limits_input_batch_id, applied.meta.limits_input_version_no) == (first, 1)
    assert budget(applied, "MATERIALS") == Decimal("80750000.00")
    assert gge_limit(applied, "MATERIALS") == Decimal("90600000.00")

    assert (switched.meta.limits_input_batch_id, switched.meta.limits_input_version_no) == (
        second,
        2,
    )
    assert budget(switched, "MATERIALS") == Decimal("999000000.00")
    # Статьи и группы, которых нет во второй версии, — не в загрузке, а не «ноль».
    assert budget(switched, "TRANSPORT_SERVICES") is None
    assert gge_limit(switched, "MATERIALS") == Decimal("18000000000.00")
    assert gge_limit(switched, "MACHINE_OPERATION") is None

    assert restored.meta.limits_input_batch_id == first
    assert budget(restored, "MATERIALS") == Decimal("80750000.00")
    assert gge_limit(restored, "MACHINE_OPERATION") == Decimal("8800000.00")
    assert restored.meta.limits_as_of_date == applied.meta.limits_as_of_date
