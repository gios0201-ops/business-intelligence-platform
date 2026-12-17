"""Ограничение числа строк и единая «Дата актуальности» в файле лимитов прежней версии."""

from datetime import date

from app.services.imports import errors
from app.services.imports.references import ReferenceData
from app.services.imports.templates import spec
from app.services.imports.templates.parser import parse_workbook
from tests.unit.conftest import (
    NAME_ADVANCE,
    NAME_ARTICLE_MATERIALS,
    NAME_ARTICLE_SALARY,
    MakeWorkbook,
)


def _fact_rows(count: int) -> list[dict[str, object]]:
    return [
        {
            "operation_date": date(2026, 3, day),
            "category": NAME_ADVANCE,
            "amount": 1,
            "shift": spec.SHIFT_CURRENT,
        }
        for day in range(1, count + 1)
    ]


def test_row_limit_stops_parsing(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    payload = make_workbook("FIN_FACT", _fact_rows(5))
    result = parse_workbook(payload, references=references, max_rows=3)
    assert errors.TOO_MANY_ROWS in result.validation.codes()
    assert not result.is_valid
    assert result.rows_total == 3


def test_row_limit_is_not_triggered_below_threshold(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = make_workbook("FIN_FACT", _fact_rows(3))
    result = parse_workbook(payload, references=references, max_rows=3)
    assert result.is_valid, result.validation.errors
    assert result.rows_total == 3


def test_limits_input_requires_single_as_of_date(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {"as_of_date": date(2026, 9, 7), "article": NAME_ARTICLE_SALARY, "budget": 1},
        {"as_of_date": date(2026, 3, 1), "article": NAME_ARTICLE_MATERIALS, "budget": 2},
    ]
    result = parse_workbook(make_workbook("LIMITS_INPUT", rows, version=2), references=references)
    assert errors.MIXED_AS_OF_DATE in result.validation.codes()
    assert not result.is_valid


def test_limits_input_accepts_one_as_of_date(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {"as_of_date": date(2026, 9, 7), "article": NAME_ARTICLE_SALARY, "budget": 1},
        {"as_of_date": date(2026, 9, 7), "article": NAME_ARTICLE_MATERIALS, "budget": 2},
    ]
    result = parse_workbook(make_workbook("LIMITS_INPUT", rows, version=2), references=references)
    assert result.is_valid, result.validation.errors
    # Файл прежней версии принят, но о «Дате актуальности» сказано прямо (D145).
    assert errors.LIMITS_AS_OF_DATE_DEPRECATED in result.validation.codes()


def test_limits_snapshot_requires_single_as_of_date(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "year": 2026,
            "as_of_date": date(2026, 9, 7),
            "article": NAME_ARTICLE_SALARY,
            "actual_year": 1,
        },
        {
            "year": 2026,
            "as_of_date": date(2026, 9, 8),
            "article": NAME_ARTICLE_MATERIALS,
            "actual_year": 2,
        },
    ]
    result = parse_workbook(make_workbook("LIMITS_ACTUAL_SNAPSHOT", rows), references=references)
    assert errors.MIXED_AS_OF_DATE in result.validation.codes()
