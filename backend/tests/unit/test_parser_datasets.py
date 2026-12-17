# Modified for the Nova BI demo edition. See NOTICE.
"""Разбор данных по наборам: нормализация, справочники, правила строк."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.imports import errors
from app.services.imports.application import scope
from app.services.imports.references import ReferenceData
from app.services.imports.templates import spec
from app.services.imports.templates.normalization import scope_period_id, shifted_period_id
from app.services.imports.templates.parser import parse_workbook
from app.services.imports.templates.records import (
    SITE_SOURCE_CATEGORY_DEFAULT,
    SITE_SOURCE_EXPLICIT,
)
from tests.unit.conftest import (
    ARTICLE_MATERIALS,
    ARTICLE_SALARY,
    CATEGORY_ADVANCE,
    CATEGORY_SALARY,
    GROUP_INCOME,
    NAME_ADVANCE,
    NAME_ARTICLE_MATERIALS,
    NAME_ARTICLE_SALARY,
    NAME_DUPLICATED,
    NAME_GROUP_INCOME,
    NAME_GROUP_PAYROLL,
    NAME_INACTIVE,
    NAME_NO_SITE,
    NAME_RSIS,
    NAME_SALARY,
    NAME_SITE_CTR,
    NAME_WORKERS,
    PERSONNEL_RSIS,
    PERSONNEL_WORKERS,
    SITE_CTR,
    SITE_NTH,
    MakeWorkbook,
)


def parse(
    make_workbook: MakeWorkbook,
    references: ReferenceData,
    dataset_type: str,
    rows,
    *,
    version: int | None = None,
):
    return parse_workbook(
        make_workbook(dataset_type, rows, version=version),
        references=references,
        expected_dataset_type=dataset_type,
    )


# --- FIN_FACT ---------------------------------------------------------------


def test_finance_fact_is_normalised(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    rows = [
        {
            "operation_date": date(2026, 3, 15),
            "category": NAME_ADVANCE,
            "amount": 1.5,
            "shift": spec.SHIFT_CURRENT,
            "description": "Аванс по договору",
        },
        {
            "operation_date": date(2026, 3, 31),
            "category": NAME_SALARY,
            "amount": "0,25",
            "shift": spec.SHIFT_NEXT,
            "site": NAME_SITE_CTR,
        },
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert result.is_valid, result.validation.errors
    assert result.rows_total == 2
    assert result.rows_valid == 2

    first, second = result.records
    assert (first.period_id, first.category_id, first.amount_rub) == (
        202603,
        CATEGORY_ADVANCE,
        Decimal("1500000.00"),
    )
    assert (first.site_id, first.site_source) == (SITE_NTH, SITE_SOURCE_CATEGORY_DEFAULT)
    assert first.description == "Аванс по договору"
    assert (second.period_id, second.shift_rule) == (202604, 1)
    assert (second.site_id, second.site_source) == (SITE_CTR, SITE_SOURCE_EXPLICIT)
    assert second.amount_rub == Decimal("250000.00")
    assert second.category_id == CATEGORY_SALARY


@pytest.mark.parametrize(
    ("operation_date", "shift", "expected"),
    [
        (date(2026, 1, 10), spec.SHIFT_PREVIOUS, 202512),
        (date(2026, 12, 31), spec.SHIFT_NEXT, 202701),
        (date(2024, 2, 29), spec.SHIFT_CURRENT, 202402),
        (date(2026, 6, 1), spec.SHIFT_PREVIOUS, 202605),
    ],
)
def test_reporting_period_follows_shift_rule(
    make_workbook: MakeWorkbook,
    references: ReferenceData,
    operation_date: date,
    shift: str,
    expected: int,
) -> None:
    rows = [
        {
            "operation_date": operation_date,
            "category": NAME_ADVANCE,
            "amount": 1,
            "shift": shift,
        }
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert result.is_valid, result.validation.errors
    record = result.records[0]
    assert record.period_id == expected
    assert record.period_id == shifted_period_id(operation_date, spec.SHIFT_VALUES[shift])


def test_period_outside_calendar_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "operation_date": date(2031, 5, 5),
            "category": NAME_ADVANCE,
            "amount": 1,
            "shift": spec.SHIFT_CURRENT,
        }
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert errors.UNKNOWN_PERIOD in result.validation.codes()
    assert result.rows_rejected == 1


@pytest.mark.parametrize(
    ("row", "expected_code"),
    [
        ({"category": "Нет такой статьи"}, errors.UNKNOWN_CATEGORY),
        ({"category": NAME_DUPLICATED}, errors.AMBIGUOUS_CATEGORY),
        ({"category": NAME_INACTIVE}, errors.INACTIVE_CATEGORY),
        ({"category": NAME_NO_SITE}, errors.MISSING_SITE),
        ({"site": "Нет такой площадки"}, errors.UNKNOWN_SITE),
        ({"amount": "много"}, errors.INVALID_DECIMAL),
        ({"amount": "12%"}, errors.INVALID_DECIMAL),
        ({"amount": 10_000_000_000}, errors.AMOUNT_OUT_OF_RANGE),
        ({"operation_date": "не дата"}, errors.INVALID_DATE),
        ({"shift": "Через месяц"}, errors.INVALID_SHIFT_RULE),
    ],
)
def test_invalid_cells_are_reported(
    make_workbook: MakeWorkbook,
    references: ReferenceData,
    row: dict,
    expected_code: str,
) -> None:
    base = {
        "operation_date": date(2026, 3, 15),
        "category": NAME_ADVANCE,
        "amount": 1.5,
        "shift": spec.SHIFT_CURRENT,
    }
    result = parse(make_workbook, references, "FIN_FACT", [base | row])
    assert expected_code in result.validation.codes()
    assert not result.is_valid
    assert result.rows_rejected == 1
    assert result.records == []


def test_formula_in_data_cell_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "operation_date": date(2026, 3, 15),
            "category": NAME_ADVANCE,
            "amount": "=1+1",
            "shift": spec.SHIFT_CURRENT,
        }
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert errors.FORMULA_NOT_ALLOWED in result.validation.codes()


def test_excel_error_value_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "operation_date": date(2026, 3, 15),
            "category": "#REF!",
            "amount": 1,
            "shift": spec.SHIFT_CURRENT,
        }
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert errors.EXCEL_ERROR_VALUE in result.validation.codes()


def test_partially_filled_row_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(make_workbook, references, "FIN_FACT", [{"operation_date": date(2026, 3, 1)}])
    assert errors.PARTIAL_ROW in result.validation.codes()
    assert result.rows_total == 1
    assert result.rows_rejected == 1


def test_repeated_fact_row_is_warning_not_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    row = {
        "operation_date": date(2026, 3, 15),
        "category": NAME_ADVANCE,
        "amount": 1.5,
        "shift": spec.SHIFT_CURRENT,
    }
    result = parse(make_workbook, references, "FIN_FACT", [row, dict(row)])
    duplicates = [issue for issue in result.validation if issue.code == errors.DUPLICATE_ROW]
    assert len(duplicates) == 1
    assert duplicates[0].severity == "WARNING"
    # Повторная операция допустима: строки сохраняются, файл остаётся применимым.
    assert result.is_valid
    assert result.rows_valid == 2


def test_negative_amount_is_warning(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    rows = [
        {
            "operation_date": date(2026, 9, 30),
            "category": NAME_ADVANCE,
            "amount": -0.5,
            "shift": spec.SHIFT_CURRENT,
        }
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert result.is_valid
    assert errors.NEGATIVE_AMOUNT in result.validation.codes()
    assert result.records[0].amount_rub == Decimal("-500000.00")


def test_outer_spaces_are_trimmed_but_inner_spaces_are_not(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    base = {
        "operation_date": date(2026, 3, 15),
        "amount": 1,
        "shift": spec.SHIFT_CURRENT,
    }
    padded = parse(
        make_workbook, references, "FIN_FACT", [base | {"category": f"  {NAME_ADVANCE}  "}]
    )
    assert padded.is_valid, padded.validation.errors
    assert padded.records[0].category_id == CATEGORY_ADVANCE

    inner = parse(
        make_workbook,
        references,
        "FIN_FACT",
        [base | {"category": NAME_ADVANCE.replace("_", "_ ")}],
    )
    assert errors.UNKNOWN_CATEGORY in inner.validation.codes()


def test_thousand_separators_in_amount_are_accepted(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "operation_date": date(2026, 3, 15),
            "category": NAME_ADVANCE,
            "amount": "1 234,56",
            "shift": spec.SHIFT_CURRENT,
        }
    ]
    result = parse(make_workbook, references, "FIN_FACT", rows)
    assert result.is_valid, result.validation.errors
    assert result.records[0].amount_rub == Decimal("1234560000.00")


# --- FIN_PLAN ---------------------------------------------------------------


def test_plan_group_level_row_has_no_category(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {"period": date(2026, 1, 1), "group": NAME_GROUP_INCOME, "amount": 10},
        {
            "period": date(2026, 1, 20),
            "group": NAME_GROUP_PAYROLL,
            "category": NAME_SALARY,
            "amount": 2,
            "site": NAME_SITE_CTR,
        },
    ]
    result = parse(make_workbook, references, "FIN_PLAN", rows)
    assert result.is_valid, result.validation.errors
    group_row, category_row = result.records
    assert (group_row.period_id, group_row.group_id, group_row.category_id) == (
        202601,
        GROUP_INCOME,
        None,
    )
    assert group_row.amount_rub == Decimal("10000000.00")
    assert category_row.category_id == CATEGORY_SALARY
    assert category_row.site_id == SITE_CTR


def test_plan_category_must_belong_to_group(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "period": date(2026, 1, 1),
            "group": NAME_GROUP_INCOME,
            "category": NAME_SALARY,
            "amount": 1,
        }
    ]
    result = parse(make_workbook, references, "FIN_PLAN", rows)
    assert errors.CATEGORY_GROUP_MISMATCH in result.validation.codes()
    assert result.rows_rejected == 1


def test_plan_duplicate_key_is_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    row = {
        "period": date(2026, 2, 1),
        "group": NAME_GROUP_PAYROLL,
        "category": NAME_SALARY,
        "amount": 1,
    }
    result = parse(make_workbook, references, "FIN_PLAN", [row, dict(row)])
    assert errors.DUPLICATE_ROW in result.validation.codes()
    assert not result.is_valid


def test_plan_levels_cannot_be_mixed(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {"period": date(2026, 3, 1), "group": NAME_GROUP_PAYROLL, "amount": 5},
        {
            "period": date(2026, 3, 1),
            "group": NAME_GROUP_PAYROLL,
            "category": NAME_SALARY,
            "amount": 2,
        },
    ]
    result = parse(make_workbook, references, "FIN_PLAN", rows)
    assert errors.PLAN_LEVEL_CONFLICT in result.validation.codes()


def test_plan_period_accepts_month_string(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [{"period": "04.2026", "group": NAME_GROUP_INCOME, "amount": 1}]
    result = parse(make_workbook, references, "FIN_PLAN", rows)
    assert result.is_valid, result.validation.errors
    assert result.records[0].period_id == 202604


def test_plan_period_rejects_numeric_period_id(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Технический ключ периода не является пользовательским значением."""
    rows = [{"period": 202604, "group": NAME_GROUP_INCOME, "amount": 1}]
    result = parse(make_workbook, references, "FIN_PLAN", rows)
    assert errors.INVALID_PERIOD in result.validation.codes()


# --- HEADCOUNT --------------------------------------------------------------


@pytest.mark.parametrize(
    ("dataset_type", "measure"), [("HEADCOUNT_PLAN", "PLAN"), ("HEADCOUNT_FACT", "FACT")]
)
def test_headcount_measure_comes_from_dataset_type(
    make_workbook: MakeWorkbook, references: ReferenceData, dataset_type: str, measure: str
) -> None:
    rows = [
        {"period": date(2026, 5, 1), "personnel_group": NAME_WORKERS, "value": 120},
        {"period": date(2026, 5, 1), "personnel_group": NAME_RSIS, "value": 0},
    ]
    result = parse(make_workbook, references, dataset_type, rows)
    assert result.is_valid, result.validation.errors
    assert [record.measure for record in result.records] == [measure, measure]
    assert result.records[0].value == Decimal(120)
    assert result.records[0].personnel_group_id == PERSONNEL_WORKERS
    # Явный ноль сохраняется как 0, а не как «нет данных».
    assert result.records[1].value == Decimal(0)
    assert result.records[1].personnel_group_id == PERSONNEL_RSIS


def test_headcount_empty_value_is_not_zero(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [{"period": date(2026, 5, 1), "personnel_group": NAME_WORKERS}]
    result = parse(make_workbook, references, "HEADCOUNT_PLAN", rows)
    assert result.is_valid, result.validation.errors
    assert result.records[0].value is None
    assert errors.PARTIAL_ROW in result.validation.codes()
    assert result.validation.warnings


@pytest.mark.parametrize(
    ("value", "expected_code"),
    [(2.5, errors.INVALID_INTEGER), (-1, errors.NEGATIVE_VALUE)],
)
def test_headcount_value_must_be_whole_and_non_negative(
    make_workbook: MakeWorkbook, references: ReferenceData, value: float, expected_code: str
) -> None:
    rows = [{"period": date(2026, 5, 1), "personnel_group": NAME_WORKERS, "value": value}]
    result = parse(make_workbook, references, "HEADCOUNT_FACT", rows)
    assert expected_code in result.validation.codes()


def test_headcount_duplicate_key_is_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    row = {"period": date(2026, 5, 1), "personnel_group": NAME_WORKERS, "value": 1}
    result = parse(make_workbook, references, "HEADCOUNT_FACT", [row, dict(row)])
    assert errors.DUPLICATE_ROW in result.validation.codes()
    assert not result.is_valid


# --- OPENING_BALANCE --------------------------------------------------------


def test_opening_balance_is_normalised(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [{"year": 2026, "amount": "284.123789"}]
    result = parse(make_workbook, references, "OPENING_BALANCE", rows)
    assert result.is_valid, result.validation.errors
    record = result.records[0]
    assert (record.year, record.site_id) == (2026, None)
    assert record.balance_date == date(2026, 1, 1)
    assert record.amount_rub == Decimal("284123789.00")


def test_opening_balance_rejects_bad_year(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(make_workbook, references, "OPENING_BALANCE", [{"year": 1900, "amount": 1}])
    assert errors.INVALID_YEAR in result.validation.codes()


@pytest.mark.parametrize("year", [2023, 2030])
def test_opening_balance_rejects_year_outside_calendar(
    make_workbook: MakeWorkbook, references: ReferenceData, year: int
) -> None:
    """Год вне календаря — доменное замечание, а не нарушение внешнего ключа при записи.

    Год проходит проверку диапазона конвертера (2000–2100), но периода января этого года в
    `dim_period` нет, а именно он попадает в `import_batch.period_from`.
    """
    result = parse(make_workbook, references, "OPENING_BALANCE", [{"year": year, "amount": 1}])
    assert errors.UNKNOWN_PERIOD in result.validation.codes()
    assert not result.is_valid
    # Строка отклонена целиком: в записи, из которых считается scope, она не попадает.
    assert result.records == []


def test_opening_balance_duplicate_key_is_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [{"year": 2026, "amount": 1}, {"year": 2026, "amount": 2}]
    result = parse(make_workbook, references, "OPENING_BALANCE", rows)
    assert errors.DUPLICATE_ROW in result.validation.codes()


# --- LIMITS -----------------------------------------------------------------


def test_limits_input_is_normalised(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    rows = [
        {
            "as_of_date": date(2026, 9, 7),
            "article": NAME_ARTICLE_SALARY,
            "budget": 10,
            "historical_actual": 3,
            "historical_actual_as_of": date(2026, 1, 1),
            "note": "по данным бюджета",
        },
        {"as_of_date": date(2026, 9, 7), "article": NAME_ARTICLE_MATERIALS},
    ]
    # Файл прежней версии: дата актуальности в нём ещё есть (D145).
    result = parse(make_workbook, references, "LIMITS_INPUT", rows, version=2)
    assert result.is_valid, result.validation.errors
    full, sparse = result.records
    assert full.limit_article_id == ARTICLE_SALARY
    assert full.budget_rub == Decimal("10000000.00")
    # ГГЭ шаблона v2 задаётся на группу вторым листом, не на статью (D117).
    assert full.gge_current_limit_rub is None
    assert full.historical_actual_rub == Decimal("3000000.00")
    assert full.historical_actual_as_of == date(2026, 1, 1)
    assert full.note == "по данным бюджета"
    # Необязательные показатели остаются пустыми, а не нулевыми.
    assert sparse.limit_article_id == ARTICLE_MATERIALS
    assert sparse.budget_rub is None
    assert sparse.historical_actual_rub is None
    assert sparse.historical_actual_as_of is None


def test_limits_input_duplicate_article_is_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    row = {"as_of_date": date(2026, 9, 7), "article": NAME_ARTICLE_SALARY, "budget": 1}
    result = parse(make_workbook, references, "LIMITS_INPUT", [row, dict(row)], version=2)
    assert errors.DUPLICATE_ROW in result.validation.codes()
    assert not result.is_valid


@pytest.mark.parametrize("year", [2023, 2030])
def test_limits_input_rejects_as_of_year_outside_calendar(
    make_workbook: MakeWorkbook, references: ReferenceData, year: int
) -> None:
    """Файл прежней версии попадает в scope январём года «Даты актуальности» (D145)."""
    rows = [{"as_of_date": date(year, 9, 7), "article": NAME_ARTICLE_SALARY, "budget": 1}]
    result = parse(make_workbook, references, "LIMITS_INPUT", rows, version=2)
    assert errors.UNKNOWN_PERIOD in result.validation.codes()
    assert not result.is_valid
    assert result.records == []


@pytest.mark.parametrize("year", [2023, 2030])
def test_limits_snapshot_rejects_year_outside_calendar(
    make_workbook: MakeWorkbook, references: ReferenceData, year: int
) -> None:
    rows = [
        {
            "year": year,
            "as_of_date": date(2026, 9, 7),
            "article": NAME_ARTICLE_MATERIALS,
            "actual_year": 1,
        }
    ]
    result = parse(make_workbook, references, "LIMITS_ACTUAL_SNAPSHOT", rows)
    assert errors.UNKNOWN_PERIOD in result.validation.codes()
    assert not result.is_valid
    assert result.records == []


def test_year_datasets_validate_exactly_the_scope_period(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Проверяемый период совпадает с тем, который уйдёт в `import_batch`.

    Иначе проверка календаря и область действия загрузки разъедутся, и внешний ключ снова
    сможет сработать раньше валидации.
    """
    result = parse(make_workbook, references, "OPENING_BALANCE", [{"year": 2026, "amount": 1}])
    assert result.is_valid, result.validation.errors
    assert scope.covered_periods("OPENING_BALANCE", result.records) == (scope_period_id(2026),)


def test_limits_snapshot_is_normalised(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "year": 2026,
            "as_of_date": date(2026, 9, 7),
            "article": NAME_ARTICLE_MATERIALS,
            "actual_year": 7.25,
        }
    ]
    result = parse(make_workbook, references, "LIMITS_ACTUAL_SNAPSHOT", rows)
    assert result.is_valid, result.validation.errors
    record = result.records[0]
    assert (record.year, record.limit_article_id) == (2026, ARTICLE_MATERIALS)
    assert record.as_of_date == date(2026, 9, 7)
    assert record.actual_year_rub == Decimal("7250000.00")


def test_unknown_limit_article_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        {
            "year": 2026,
            "as_of_date": date(2026, 9, 7),
            "article": "Неизвестная статья",
            "actual_year": 1,
        }
    ]
    result = parse(make_workbook, references, "LIMITS_ACTUAL_SNAPSHOT", rows)
    assert errors.UNKNOWN_LIMIT_ARTICLE in result.validation.codes()
