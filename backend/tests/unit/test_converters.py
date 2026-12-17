"""Преобразование значений ячеек: проверки на уровне конвертеров, без Excel.

Через файл такие случаи проверить нельзя: колонкам шаблона задан формат даты, и Excel сам
трактует введённое в них число как дату. Здесь проверяется поведение для «сырых» значений.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from app.services.imports import errors
from app.services.imports.templates import converters, spec


def expect_error(code: str, function, value) -> None:
    with pytest.raises(converters.CellValueError) as exc_info:
        function(value)
    assert exc_info.value.code == code


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (date(2026, 3, 15), date(2026, 3, 15)),
        (datetime(2026, 3, 15, 14, 30), date(2026, 3, 15)),
        ("15.03.2026", date(2026, 3, 15)),
        ("2026-03-15", date(2026, 3, 15)),
        ("  15.03.2026  ", date(2026, 3, 15)),
    ],
)
def test_to_date_accepts_dates(value: object, expected: date) -> None:
    assert converters.to_date(value) == expected


@pytest.mark.parametrize("value", [45000, 45000.0, Decimal(45000), "не дата", "15.13.2026", True])
def test_to_date_rejects_non_dates(value: object) -> None:
    """Число в ячейке без формата даты датой не считается: серийный номер не угадывается."""
    expect_error(errors.INVALID_DATE, converters.to_date, value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (date(2026, 4, 17), 202604),
        (datetime(2026, 4, 1), 202604),
        ("04.2026", 202604),
        ("2026-04", 202604),
        ("17.04.2026", 202604),
    ],
)
def test_to_period_id_ignores_day_of_month(value: object, expected: int) -> None:
    assert converters.to_period_id(value) == expected


@pytest.mark.parametrize("value", [202604, "квартал", date(1999, 1, 1)])
def test_to_period_id_rejects_invalid_values(value: object) -> None:
    expect_error(errors.INVALID_PERIOD, converters.to_period_id, value)


@pytest.mark.parametrize(("value", "expected"), [(2026, 2026), ("2026", 2026), (2026.0, 2026)])
def test_to_year_accepts_numbers(value: object, expected: int) -> None:
    assert converters.to_year(value) == expected


@pytest.mark.parametrize("value", [1999, 2101, 2026.5, date(2026, 1, 1), "две тысячи", True])
def test_to_year_rejects_invalid_values(value: object) -> None:
    expect_error(errors.INVALID_YEAR, converters.to_year, value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5, "5"),
        (0.1, "0.1"),
        (Decimal("1.23"), "1.23"),
        ("1,5", "1.5"),
        ("1 234,56", "1234.56"),
        (" 1 234,56 ", "1234.56"),
        ("-3", "-3"),
    ],
)
def test_to_decimal_parses_numbers(value: object, expected: str) -> None:
    """float переводится через строку: 0.1 остаётся 0.1, а не 0.1000000000000000055."""
    assert converters.to_decimal(value) == Decimal(expected)


@pytest.mark.parametrize("value", ["много", "12%", "1,234.56", "", True, date(2026, 1, 1)])
def test_to_decimal_rejects_non_numbers(value: object) -> None:
    expect_error(errors.INVALID_DECIMAL, converters.to_decimal, value)


def test_to_money_rub_converts_millions() -> None:
    assert converters.to_money_rub("1,5") == Decimal("1500000.00")
    assert converters.to_money_rub(Decimal("0.000001")) == Decimal("1.00")


def test_to_money_rub_rejects_overflow() -> None:
    expect_error(errors.AMOUNT_OUT_OF_RANGE, converters.to_money_rub, 10_000_000_000)


@pytest.mark.parametrize("value", [5, 5.0, "5", Decimal("5.00")])
def test_to_count_accepts_whole_numbers(value: object) -> None:
    assert converters.to_count(value) == Decimal(5)


def test_to_count_rejects_fractions_and_negatives() -> None:
    expect_error(errors.INVALID_INTEGER, converters.to_count, 2.5)
    expect_error(errors.INVALID_INTEGER, converters.to_count, True)
    expect_error(errors.INVALID_INTEGER, converters.to_count, date(2026, 1, 1))
    expect_error(errors.NEGATIVE_VALUE, converters.to_count, -1)


def test_to_text_trims_only_outer_spaces() -> None:
    assert converters.to_text("  Оплата  ") == "Оплата"
    # Внутренние пробелы — часть значения и не схлопываются.
    assert converters.to_text("Оплата  по  договору") == "Оплата  по  договору"
    assert converters.to_text(42) == "42"


@pytest.mark.parametrize("value", [date(2026, 1, 1), 1.5, True])
def test_to_text_rejects_non_text(value: object) -> None:
    expect_error(errors.INVALID_TEXT, converters.to_text, value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (spec.SHIFT_PREVIOUS, -1),
        (spec.SHIFT_CURRENT, 0),
        (spec.SHIFT_NEXT, 1),
        ("  текущий месяц  ", 0),
    ],
)
def test_to_shift_rule_maps_labels(value: str, expected: int) -> None:
    assert converters.to_shift_rule(value) == expected


@pytest.mark.parametrize("value", ["Через месяц", "", 0, None])
def test_to_shift_rule_rejects_other_values(value: object) -> None:
    expect_error(errors.INVALID_SHIFT_RULE, converters.to_shift_rule, value)


@pytest.mark.parametrize(
    ("value", "expected"), [(None, True), ("", True), ("  ", True), (0, False)]
)
def test_is_blank(value: object, expected: bool) -> None:
    assert converters.is_blank(value) is expected


def test_every_column_kind_has_converter() -> None:
    kinds = {
        column.kind
        for template in spec.TEMPLATES.values()
        for column in template.columns
        if column.kind != spec.KIND_REFERENCE
    }
    assert kinds <= set(converters.CONVERTERS)
