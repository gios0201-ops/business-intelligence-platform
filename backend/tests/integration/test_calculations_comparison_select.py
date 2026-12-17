"""Сравнение периодов с базой, выбранной пользователем (Phase 1.1).

Ожидаемые значения выведены вручную из канонического синтетического года
(`synthetic_year.py`), а не производственным кодом:

* 2025: январь 1000/650, февраль 1000/520, март 500/730 (все CLOSED), апрель 100/310
  (OPEN), май–декабрь — NO_DATA;
* группы: январь — персонал 100, проект 200, прочие 50; февраль — прочие −20 (отрицательная
  база); март — персонал 0 (строк нет, но период с фактом), проект 400, прочие 30;
  апрель — персонал, проект и прочие 0;
* 2026: январь 777/333 (CLOSED) — соседний год для сравнения между годами.

Доходы/расходы — «доходы/расходы» в формате A/B; изменение — A − B.
"""

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection

from app.services.calculations.comparison import (
    BASIS_PREVIOUS,
    BASIS_SELECTED,
    REASON_COMPARISON_NOT_AVAILABLE,
    REASON_NO_COMPARISON_FACT,
    REASON_NO_CURRENT_FACT,
    ComparisonTarget,
    InvalidComparisonError,
    comparison_from_context,
)
from app.services.calculations.context import build_calculation_context
from app.services.calculations.dashboard import dashboard_from_context
from app.services.calculations.drivers import REASON_NO_COMPARISON_FACT as DRIVERS_NO_BASE_FACT
from app.services.calculations.dto import PeriodComparison
from tests.integration import synthetic_year_oracle as oracle

YEAR = oracle.YEAR
NEXT_YEAR = YEAR + 1

pytestmark = pytest.mark.usefixtures("synthetic_year")


def context(conn: Connection, year: int = YEAR) -> Any:
    return build_calculation_context(conn, year=year)


def money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def metric(result: PeriodComparison, key: str) -> tuple[str | None, str | None, str | None, Any]:
    item = next(entry for entry in (*result.totals, *result.groups) if entry.key == key)
    return money(item.current), money(item.previous), money(item.delta), item.delta_pct


def reason(result: PeriodComparison, key: str) -> str | None:
    """Почему нет процента изменения (D59); `None`, если процент посчитан."""
    item = next(entry for entry in (*result.totals, *result.groups) if entry.key == key)
    return item.delta_pct_reason


# --- месяцы ---------------------------------------------------------------------------------


def test_default_comparison_is_unchanged_and_marked_as_previous(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=3)

    assert (result.available, result.basis, result.adjacent) == (True, BASIS_PREVIOUS, True)
    assert result.previous is not None and result.previous.period_id == 202502
    assert metric(result, "expenses") == ("730.00", "520.00", "210.00", Decimal("40.38"))


def test_selected_non_adjacent_month_march_against_january(conn: Connection) -> None:
    target = ComparisonTarget(year=YEAR, month=1)

    result = comparison_from_context(context(conn), month=3, target=target)

    assert (result.available, result.basis, result.adjacent) == (True, BASIS_SELECTED, False)
    assert result.previous is not None and result.previous.period_id == 202501
    assert metric(result, "income") == ("500.00", "1000.00", "-500.00", Decimal("-50.00"))
    # 80 / 650 = 12.3077 %.
    assert metric(result, "expenses") == ("730.00", "650.00", "80.00", Decimal("12.31"))
    # Денежный результат: −230 против 350 → −580 ₽; разные знаки — процента нет (D59, вариант D),
    # раньше было бы −165,71 %.
    assert metric(result, "net_cashflow") == ("-230.00", "350.00", "-580.00", None)
    assert reason(result, "net_cashflow") == "SIGN_MISMATCH"
    # NULL ≠ 0: у персонала в марте строк нет, но месяц с фактом — это настоящий ноль.
    assert metric(result, "PERSONNEL") == ("0.00", "100.00", "-100.00", Decimal("-100.00"))
    assert metric(result, "PROJECT") == ("400.00", "200.00", "200.00", Decimal("100.00"))


def test_selected_adjacent_month_gives_the_same_numbers_as_default(conn: Connection) -> None:
    ctx = context(conn)

    selected = comparison_from_context(ctx, month=3, target=ComparisonTarget(YEAR, month=2))
    default = comparison_from_context(ctx, month=3)

    assert (selected.basis, selected.adjacent) == (BASIS_SELECTED, True)
    assert selected.totals == default.totals
    assert selected.groups == default.groups


def test_open_month_is_compared_and_preliminary_on_the_right_side(conn: Connection) -> None:
    ctx = context(conn)

    open_current = comparison_from_context(ctx, month=4, target=ComparisonTarget(YEAR, month=1))
    open_base = comparison_from_context(ctx, month=3, target=ComparisonTarget(YEAR, month=4))

    assert open_current.available is True
    assert open_current.current.preliminary is True
    assert open_current.previous is not None and open_current.previous.preliminary is False
    # 310 против 650: −340, −52.31 %.
    assert metric(open_current, "expenses") == ("310.00", "650.00", "-340.00", Decimal("-52.31"))

    assert open_base.available is True
    assert open_base.current.preliminary is False
    assert open_base.previous is not None and open_base.previous.preliminary is True
    # 730 против 310: +420, 135.48 %.
    assert metric(open_base, "expenses") == ("730.00", "310.00", "420.00", Decimal("135.48"))


def test_selected_base_without_fact_is_unavailable_not_zero(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=3, target=ComparisonTarget(YEAR, month=5))

    assert (result.available, result.reason) == (False, REASON_NO_COMPARISON_FACT)
    assert result.previous is not None
    assert (result.previous.status, result.previous.has_fact) == ("NO_DATA", False)
    assert result.totals == ()


def test_current_period_without_fact_is_unavailable(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=5, target=ComparisonTarget(YEAR, month=1))

    assert (result.available, result.reason, result.basis) == (
        False,
        REASON_NO_CURRENT_FACT,
        BASIS_SELECTED,
    )
    assert result.totals == ()


def test_negative_base_follows_d59_variant_d(conn: Connection) -> None:
    ctx = context(conn)
    # Прочие: апрель 0 против февраля −20 → +20 ₽; нулевое значение при отрицательной базе —
    # процента нет (раньше 20 / −20 = −100 %).
    against_february = comparison_from_context(ctx, month=4, target=ComparisonTarget(YEAR, month=2))
    # Денежный результат: апрель 100 − 310 = −210 против марта 500 − 730 = −230 → +20 ₽;
    # обе величины отрицательные: (−210 − (−230)) / |−230| = +8,70 % — знак как у рублей.
    against_march = comparison_from_context(ctx, month=4, target=ComparisonTarget(YEAR, month=3))

    assert metric(against_february, "OTHER") == ("0.00", "-20.00", "20.00", None)
    assert reason(against_february, "OTHER") == "ZERO_VALUE"
    assert metric(against_february, "expenses") == (
        "310.00",
        "520.00",
        "-210.00",
        Decimal("-40.38"),
    )
    assert reason(against_february, "expenses") is None
    assert metric(against_march, "net_cashflow") == ("-210.00", "-230.00", "20.00", Decimal("8.70"))
    assert reason(against_march, "net_cashflow") is None


# --- другой год --------------------------------------------------------------------------------


def test_month_of_another_year_is_read_in_the_same_snapshot(conn: Connection) -> None:
    result = comparison_from_context(
        context(conn, NEXT_YEAR), month=1, target=ComparisonTarget(YEAR, month=1)
    )

    assert (result.available, result.basis, result.adjacent) == (True, BASIS_SELECTED, False)
    assert result.current.periods == (202601,)
    assert result.previous is not None and result.previous.periods == (202501,)
    # 777 против 1000: −223, −22.30 %; 333 против 650: −317, −48.77 %.
    assert metric(result, "income") == ("777.00", "1000.00", "-223.00", Decimal("-22.30"))
    assert metric(result, "expenses") == ("333.00", "650.00", "-317.00", Decimal("-48.77"))


def test_december_of_previous_year_is_adjacent_but_without_fact(conn: Connection) -> None:
    result = comparison_from_context(
        context(conn, NEXT_YEAR), month=1, target=ComparisonTarget(YEAR, month=12)
    )

    assert (result.adjacent, result.available, result.reason) == (
        True,
        False,
        REASON_NO_COMPARISON_FACT,
    )


def test_year_outside_calendar_makes_comparison_unavailable(conn: Connection) -> None:
    result = comparison_from_context(context(conn), month=3, target=ComparisonTarget(2024, month=3))

    assert (result.available, result.reason, result.previous) == (
        False,
        REASON_COMPARISON_NOT_AVAILABLE,
        None,
    )


# --- кварталы -----------------------------------------------------------------------------------


def test_selected_quarter_against_previous_quarter(conn: Connection) -> None:
    result = comparison_from_context(
        context(conn), quarter=2, target=ComparisonTarget(YEAR, quarter=1)
    )

    assert (result.available, result.basis, result.adjacent) == (True, BASIS_SELECTED, True)
    assert result.current.preliminary is True
    # II квартал — только открытый апрель: 100/310 против I квартала 2500/1900.
    assert metric(result, "income") == ("100.00", "2500.00", "-2400.00", Decimal("-96.00"))
    assert metric(result, "expenses") == ("310.00", "1900.00", "-1590.00", Decimal("-83.68"))


def test_arbitrary_quarter_of_another_year(conn: Connection) -> None:
    result = comparison_from_context(
        context(conn, NEXT_YEAR), quarter=1, target=ComparisonTarget(YEAR, quarter=1)
    )

    assert (result.available, result.adjacent) == (True, False)
    assert result.previous is not None and result.previous.quarter == 1
    # I квартал 2026 — январь 777/333 против I квартала 2025 — 2500/1900.
    assert metric(result, "income") == ("777.00", "2500.00", "-1723.00", Decimal("-68.92"))
    assert metric(result, "expenses") == ("333.00", "1900.00", "-1567.00", Decimal("-82.47"))


def test_quarter_without_fact_is_not_compared(conn: Connection) -> None:
    result = comparison_from_context(
        context(conn), quarter=3, target=ComparisonTarget(YEAR, quarter=1)
    )

    assert (result.available, result.reason) == (False, REASON_NO_CURRENT_FACT)


# --- противоречивые запросы -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "target"),
    [
        ({"month": 3}, ComparisonTarget(YEAR, quarter=1)),
        ({"quarter": 2}, ComparisonTarget(YEAR, month=1)),
        ({}, ComparisonTarget(YEAR, month=1)),
        ({"month": 3}, ComparisonTarget(YEAR, month=3)),
        ({"quarter": 1}, ComparisonTarget(YEAR, quarter=1)),
    ],
)
def test_contradictory_comparison_is_rejected(
    conn: Connection, kwargs: dict[str, int], target: ComparisonTarget
) -> None:
    with pytest.raises(InvalidComparisonError):
        comparison_from_context(context(conn), target=target, **kwargs)


@pytest.mark.parametrize("fields", [{}, {"month": 1, "quarter": 1}])
def test_target_is_either_month_or_quarter(fields: dict[str, int]) -> None:
    with pytest.raises(InvalidComparisonError):
        ComparisonTarget(YEAR, **fields)


# --- драйверы, рейтинги и утверждения идут за выбранной базой ----------------------------------


def test_drivers_and_rankings_use_the_selected_base(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), month=3, compare=ComparisonTarget(YEAR, month=1))

    drivers = result.drivers.comparison
    assert drivers.available is True
    # Сумма вкладов = изменение факта: доходы −500 и расходы +80 → −420.
    assert money(drivers.total) == "-420.00"
    assert sum((item.contribution for item in drivers.items), Decimal(0)) == drivers.total
    materials = next(item for item in drivers.items if item.category_code == "MATERIALS")
    assert (money(materials.current), money(materials.base), money(materials.contribution)) == (
        "400.00",
        "200.00",
        "200.00",
    )
    # Рост — к выбранному январю: материалы +200 — наибольший рост.
    assert result.rankings.growth[0].category_code == "MATERIALS"


def test_drivers_of_another_year_read_the_base_from_its_context(conn: Connection) -> None:
    result = dashboard_from_context(
        context(conn, NEXT_YEAR), month=1, compare=ComparisonTarget(YEAR, month=1)
    )

    drivers = result.drivers.comparison
    # Доходы −223, расходы −317 → −540.
    assert (drivers.available, money(drivers.total)) == (True, "-540.00")
    salary = next(item for item in drivers.items if item.category_code == "SALARY")
    assert (money(salary.current), money(salary.base)) == ("333.00", "300.00")


def test_drivers_explain_missing_fact_of_the_base(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), month=3, compare=ComparisonTarget(YEAR, month=5))

    assert (result.drivers.comparison.available, result.drivers.comparison.reason) == (
        False,
        DRIVERS_NO_BASE_FACT,
    )


def test_statements_name_the_selected_periods(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), month=3, compare=ComparisonTarget(YEAR, month=1))

    change = next(item for item in result.insights if item.code == "COMPARISON_CHANGE")
    assert change.values["basis"] == BASIS_SELECTED
    assert (change.values["current_period"], change.values["previous_period"]) == (
        "2025-03",
        "2025-01",
    )
    assert (change.values["current_year"], change.values["previous_year"]) == (YEAR, YEAR)
    assert (change.values["amount"], change.values["pct"]) == ("80.00", "12.31")

    # Доходы −50 % — выше технического порога 20 %: уведомление называет период B.
    large = next(
        item
        for item in result.alerts
        if item.code == "LARGE_COMPARISON_CHANGE" and item.values["metric"] == "income"
    )
    assert large.values["previous_period"] == "2025-01"

    growth = next(item for item in result.insights if item.code == "TOP_GROWTH_DRIVER")
    assert (growth.values["category_code"], growth.values["previous_period"]) == (
        "MATERIALS",
        "2025-01",
    )


def test_default_statements_keep_the_previous_period(conn: Connection) -> None:
    result = dashboard_from_context(context(conn), month=3)

    change = next(item for item in result.insights if item.code == "COMPARISON_CHANGE")
    assert (change.values["basis"], change.values["previous_period"]) == (
        BASIS_PREVIOUS,
        "2025-02",
    )
