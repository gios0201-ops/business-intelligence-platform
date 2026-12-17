# Modified for the Nova BI demo edition. See NOTICE.
"""Год загрузки лимитов задаёт пользователь, а не файл (фаза 2.5E, D145).

Три сущности, которые раньше сливались в одну колонку, здесь проверяются раздельно:

* год загрузки — выбирается при загрузке и определяет период активной версии;
* дата исторического факта — свойство самих данных, остаётся в файле и в строке;
* дата актуальности BI — параметр представления раздела лимитов (D147), в загрузке её нет.

Файл прежней версии (v2) продолжает приниматься: у него год берётся из «Даты
актуальности», но о том, что колонка устарела, сказано предупреждением.
"""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.services.imports import errors
from app.services.imports.admin.errors import ImportFileRejectedError
from tests.integration.imports_admin_helpers import YEAR, Workflow
from tests.integration.imports_helpers import (
    ARTICLE_MATERIALS,
    ARTICLE_SALARY_NTH,
    active_batch,
)

JANUARY = YEAR * 100 + 1
HISTORICAL = date(YEAR, 1, 1)


def article(name: str = ARTICLE_SALARY_NTH, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "article": name,
        "budget": 10,
        "historical_actual": 4,
        "historical_actual_as_of": HISTORICAL,
    }
    row.update(extra)
    return row


ARTICLES = [article(), article(ARTICLE_MATERIALS, budget=20)]


def codes(details: Any) -> set[str]:
    return {issue.code for issue in details.issues}


def limit_rows(engine: Engine, batch_id: int) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            (row.as_of_date, row.budget_rub, row.historical_actual_as_of)
            for row in connection.execute(
                text(
                    "SELECT as_of_date, budget_rub, historical_actual_as_of "
                    "FROM fact_limit_input WHERE import_batch_id = :batch_id "
                    "ORDER BY limit_article_id"
                ),
                {"batch_id": batch_id},
            )
        ]


def test_current_template_needs_explicit_year(workflow: Workflow) -> None:
    """Без года период загрузки неизвестен: файл отклоняется целиком, а не угадывается."""
    with pytest.raises(ImportFileRejectedError) as rejected:
        workflow.upload("LIMITS_INPUT", ARTICLES)

    # Причина названа прямо; «периоды не определены» — следствие того же отказа.
    codes_of = {issue.code for issue in rejected.value.issues}
    assert errors.LIMITS_YEAR_REQUIRED in codes_of, codes_of
    assert codes_of <= {errors.LIMITS_YEAR_REQUIRED, errors.SCOPE_UNDETERMINED}, codes_of
    with workflow.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM import_batch")).scalar_one() == 0


def test_explicit_year_defines_scope_and_keeps_historical_date(workflow: Workflow) -> None:
    details = workflow.upload("LIMITS_INPUT", ARTICLES, limits_year=YEAR)

    assert details.item.status == "VALIDATED"
    assert details.item.year == YEAR
    assert details.item.period_from == details.item.period_to == JANUARY

    applied = workflow.apply(details.item.batch_id)
    assert applied.item.status == "APPLIED"
    assert active_batch(workflow.engine, "LIMITS_INPUT", JANUARY) == details.item.batch_id
    # Дата актуальности файла исчезла, дата исторического факта осталась: это разные вещи.
    assert limit_rows(workflow.engine, details.item.batch_id) == [
        (None, Decimal("10000000.00"), HISTORICAL),
        (None, Decimal("20000000.00"), HISTORICAL),
    ]


def test_year_outside_calendar_is_rejected(workflow: Workflow) -> None:
    """Года нет в календаре — отказ всего файла: ни одной строки принять нельзя."""
    with pytest.raises(ImportFileRejectedError) as rejected:
        workflow.upload("LIMITS_INPUT", ARTICLES, limits_year=2023)

    assert errors.UNKNOWN_PERIOD in {issue.code for issue in rejected.value.issues}
    with workflow.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM import_batch")).scalar_one() == 0


def test_previous_template_version_is_still_accepted(workflow: Workflow) -> None:
    """Файл, который пользователь получил раньше, грузится и активируется как прежде."""
    as_of = date(YEAR, 3, 1)
    rows = [article(as_of_date=as_of), article(ARTICLE_MATERIALS, as_of_date=as_of)]

    details = workflow.upload("LIMITS_INPUT", rows, version=2)

    assert details.item.status == "VALIDATED"
    assert details.item.period_from == JANUARY
    # Колонка устарела, но её не игнорируют молча: об этом сказано предупреждением (D145).
    assert errors.LIMITS_AS_OF_DATE_DEPRECATED in codes(details)
    assert details.can_apply is True

    applied = workflow.apply(details.item.batch_id)
    assert applied.item.status == "APPLIED"
    assert limit_rows(workflow.engine, details.item.batch_id)[0][0] == date(YEAR, 3, 1)


def test_previous_version_year_must_match_the_chosen_year(workflow: Workflow) -> None:
    """Два источника года не мирят молча: расхождение — ошибка, а не выбор одного из них."""
    rows = [article(as_of_date=date(YEAR, 3, 1))]

    with pytest.raises(ImportFileRejectedError) as rejected:
        workflow.upload("LIMITS_INPUT", rows, version=2, limits_year=YEAR - 1)

    assert errors.LIMITS_YEAR_MISMATCH in {issue.code for issue in rejected.value.issues}


def test_previous_version_year_may_repeat_the_chosen_year(workflow: Workflow) -> None:
    rows = [article(as_of_date=date(YEAR, 3, 1))]

    details = workflow.upload("LIMITS_INPUT", rows, version=2, limits_year=YEAR)

    assert details.item.status == "VALIDATED"
    assert errors.LIMITS_YEAR_MISMATCH not in codes(details)
