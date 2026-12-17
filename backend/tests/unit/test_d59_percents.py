"""D59, вариант D: проценты к базе, которая может быть отрицательной.

Ожидаемые значения выведены вручную. Примеры аудита фазы 2.1 — в млн ₽ с округлением до
тысяч: правило не зависит от масштаба, а рубли в выводах не меняются.
"""

from decimal import Decimal

import pytest

from app.services.calculations.dto import (
    PCT_SIGN_MISMATCH,
    PCT_ZERO_BASE,
    PCT_ZERO_VALUE,
    BasePercents,
    ComparisonMetric,
    Metrics,
    base_percents,
)


def d(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


@pytest.mark.parametrize(
    ("value", "base", "expected"),
    [
        # A. база > 0, значение > 0 — обычные формулы: (120 − 100) / 100, 120 / 100.
        ("120", "100", BasePercents(Decimal("20.00"), Decimal("120.00"))),
        # База > 0, значение = 0 — осмысленные −100 % и 0 % (решение по правилу E).
        ("0", "100", BasePercents(Decimal("-100.00"), Decimal("0.00"))),
        # B. обе отрицательные: (−120 − (−100)) / |−100| = −20 %, −120 / −100 = 120 %.
        ("-120", "-100", BasePercents(Decimal("-20.00"), Decimal("120.00"))),
        ("-80", "-100", BasePercents(Decimal("20.00"), Decimal("80.00"))),
        # C. разные знаки — процентов нет.
        ("50", "-100", BasePercents(reason=PCT_SIGN_MISMATCH)),
        ("-50", "100", BasePercents(reason=PCT_SIGN_MISMATCH)),
        # D. нулевая база.
        ("50", "0", BasePercents(reason=PCT_ZERO_BASE)),
        ("0", "0", BasePercents(reason=PCT_ZERO_BASE)),
        # E. нулевое значение при отрицательной базе.
        ("0", "-100", BasePercents(reason=PCT_ZERO_VALUE)),
        # Нет значения или базы — это отсутствие данных, а не D59: причины нет.
        (None, "100", BasePercents()),
        ("100", None, BasePercents()),
        (None, None, BasePercents()),
    ],
)
def test_base_percents_cases(value: str | None, base: str | None, expected: BasePercents) -> None:
    assert base_percents(d(value), d(base)) == expected


def test_metrics_keep_rubles_and_carry_reason() -> None:
    # Аренда квартир, апрель: план −2,449, факт +1,686 (млн ₽): перерасход 4,135 без процента.
    apartment = Metrics.of(Decimal("1.686"), Decimal("-2.449"))
    # Денежный результат январь–август: план −352,020, факт +801,936.
    ytd_net = Metrics.of(Decimal("801.936"), Decimal("-352.020"))

    assert apartment.variance_amount == Decimal("4.135")
    assert (apartment.variance_pct, apartment.progress_pct) == (None, None)
    assert apartment.pct_reason == PCT_SIGN_MISMATCH
    assert ytd_net.variance_amount == Decimal("1153.956")
    assert (ytd_net.variance_pct, ytd_net.progress_pct, ytd_net.pct_reason) == (
        None,
        None,
        PCT_SIGN_MISMATCH,
    )


@pytest.mark.parametrize(
    ("fact", "plan", "variance_pct", "progress_pct"),
    [
        # Февраль: (−419,270 + 397,333) / 397,333 = −5,5210 %; −419,270 / −397,333 = 105,5210 %.
        ("-419.270", "-397.333", "-5.52", "105.52"),
        # I квартал: (−235,100 + 204,029) / 204,029 = −15,2287 %; 235,100 / 204,029 = 115,2287 %.
        ("-235.100", "-204.029", "-15.23", "115.23"),
    ],
)
def test_both_negative_audit_examples(
    fact: str, plan: str, variance_pct: str, progress_pct: str
) -> None:
    metrics = Metrics.of(Decimal(fact), Decimal(plan))

    assert metrics.variance_amount is not None and metrics.variance_amount < 0
    assert (metrics.variance_pct, metrics.progress_pct) == (
        Decimal(variance_pct),
        Decimal(progress_pct),
    )
    assert metrics.pct_reason is None


def test_comparison_august_against_july_has_no_percent() -> None:
    # Денежный результат: август +889,823 против июля −3,903 (млн ₽). Раньше −22 901,24 %.
    metric = ComparisonMetric.of(
        key="net_cashflow",
        name="Денежный результат",
        kind=None,
        current=Decimal("889.823"),
        previous=Decimal("-3.903"),
    )

    assert metric.delta == Decimal("893.726")
    assert metric.direction == "UP"
    assert (metric.delta_pct, metric.delta_pct_reason) == (None, PCT_SIGN_MISMATCH)
