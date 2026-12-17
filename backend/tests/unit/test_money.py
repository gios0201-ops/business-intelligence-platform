# Modified for the Nova BI demo edition. See NOTICE.
"""Перевод млн ₽ → рубли: только Decimal, округление half-up, границы numeric(18,2)."""

from decimal import Decimal

import pytest

from app.services.imports.money import MAX_RUB, AmountOutOfRangeError, fits_numeric_18_2, mln_to_rub


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", "1000000.00"),
        ("0", "0.00"),
        ("-2.5", "-2500000.00"),
        ("0.0000005", "0.50"),
        ("284.123789", "284123789.00"),
    ],
)
def test_mln_to_rub_converts_exactly(value: str, expected: str) -> None:
    assert mln_to_rub(Decimal(value)) == Decimal(expected)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.000000005", "0.01"),
        ("0.000000004", "0.00"),
        ("-0.000000005", "-0.01"),
        ("0.000000015", "0.02"),
    ],
)
def test_rounding_is_half_up(value: str, expected: str) -> None:
    assert mln_to_rub(Decimal(value)) == Decimal(expected)


def test_result_always_has_two_decimal_places() -> None:
    assert mln_to_rub(Decimal("1")).as_tuple().exponent == -2


def test_float_is_rejected() -> None:
    # Деньги через float не проходят даже случайно.
    with pytest.raises(TypeError):
        mln_to_rub(1.5)  # type: ignore[arg-type]


def test_largest_value_fits_numeric_18_2() -> None:
    assert mln_to_rub(Decimal("9999999999.99999999")) == MAX_RUB
    assert fits_numeric_18_2(MAX_RUB)


@pytest.mark.parametrize("value", ["10000000000", "1E+30", "-1E+30"])
def test_out_of_range_raises_domain_error(value: str) -> None:
    with pytest.raises(AmountOutOfRangeError):
        mln_to_rub(Decimal(value))
