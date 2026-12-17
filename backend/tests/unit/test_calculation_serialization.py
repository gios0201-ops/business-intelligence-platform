# Modified for the Nova BI demo edition. See NOTICE.
"""Контракт сериализации расчётов: примитивы, округление и JSON без float (этап 5B).

Модульные тесты работают с вручную собранными DTO и не требуют БД. Полный ответ
синтетического года проверяется интеграционным `test_calculations_contract.py`.
"""

import json
from decimal import Decimal
from typing import Any

import pytest

from app.services.calculations import serialization
from app.services.calculations.dto import (
    CalculationMetadata,
    Cashflow,
    DashboardCalculations,
    Dynamics,
    FinanceSummary,
    GroupMetrics,
    Headcount,
    LimitsAvailability,
    Metrics,
    PlanFactBreakdown,
    TopExpenses,
)
from app.services.calculations.errors import DataStateInconsistentError
from app.services.calculations.serialization import ContractError


def parse(text: str) -> Any:
    """Разбор JSON, при котором любое число с дробной частью — ошибка контракта."""

    def reject_float(value: str) -> None:
        raise AssertionError(f"в JSON появилось дробное число: {value}")

    return json.loads(text, parse_float=reject_float)


# --- деньги ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", "0.00"),
        ("12.5", "12.50"),
        ("5615321000", "5615321000.00"),
        ("5615321000.00", "5615321000.00"),
        ("-1234567.5", "-1234567.50"),
        ("1E+3", "1000.00"),
        ("0.005", "0.01"),
        ("0.004", "0.00"),
        ("-12.345", "-12.35"),
        ("-0.001", "0.00"),
        ("9999999999999999.99", "9999999999999999.99"),
    ],
)
def test_money_is_string_with_two_decimals(value: str, expected: str) -> None:
    assert serialization.money(Decimal(value)) == expected


def test_missing_money_is_null() -> None:
    assert serialization.money(None) is None


@pytest.mark.parametrize("value", [12.5, 12, True])
def test_money_rejects_non_decimal(value: Any) -> None:
    with pytest.raises(TypeError):
        serialization.money(value)


# --- проценты и средние ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("44.0345", "44.03"),
        ("44.035", "44.04"),
        ("0", "0.00"),
        ("100", "100.00"),
        ("-7.4074", "-7.41"),
        ("214.285714", "214.29"),
    ],
)
def test_percentage_is_string_with_two_decimals(value: str, expected: str) -> None:
    assert serialization.percentage(Decimal(value)) == expected


def test_undefined_percentage_is_null() -> None:
    assert serialization.percentage(None) is None


def test_average_is_string_with_two_decimals() -> None:
    assert serialization.average(Decimal("1875.5")) == "1875.50"
    assert serialization.average(None) is None


# --- численность, периоды -----------------------------------------------------------------


def test_people_count_is_integer() -> None:
    value = serialization.people(Decimal("105.00"))

    assert value == 105
    assert type(value) is int
    assert serialization.people(Decimal("-5.00")) == -5
    assert serialization.people(None) is None


def test_fractional_people_count_is_a_contract_error() -> None:
    with pytest.raises(ContractError) as raised:
        serialization.people(Decimal("10.50"))

    # Дробь в БД возможна только в обход импорта: для API это несогласованные данные (409).
    assert isinstance(raised.value, DataStateInconsistentError)


@pytest.mark.parametrize(
    ("period_id", "expected"),
    [(202501, "2025-01"), (202612, "2026-12"), (None, None)],
)
def test_period_is_year_dash_month(period_id: int | None, expected: str | None) -> None:
    assert serialization.period(period_id) == expected


@pytest.mark.parametrize("period_id", [202500, 202513])
def test_invalid_period_is_a_contract_error(period_id: int) -> None:
    with pytest.raises(ContractError):
        serialization.period(period_id)


# --- составные части ------------------------------------------------------------------------


def metadata(**overrides: Any) -> CalculationMetadata:
    values: dict[str, Any] = {
        "year": 2025,
        "period_id": 202504,
        "period_status": "OPEN",
        "preliminary": True,
        "last_closed_period": 202503,
        "fact_through_period": 202503,
        "opening_balance_confirmed": False,
        "limits_available": False,
        "limits_reason": "NO_LIMITS_INPUT",
        "plan_version_code": "SYNTH_V1",
    }
    values.update(overrides)
    return CalculationMetadata(**values)


def dashboard_result(month: int | None, **overrides: Any) -> DashboardCalculations:
    """Минимальный набор расчётов: пустые блоки, метаданные из `metadata()`.

    Режим берётся из метаданных, как и в реальном расчёте (его называет контекст периода),
    поэтому у месяца он задаётся явно — иначе объект был бы противоречивым.
    """
    mode = overrides.pop("mode", "MONTH" if month is not None else "YTD")
    finance_meta = metadata(mode=mode, **overrides)
    headcount_meta = metadata(
        **{
            "mode": mode,
            **overrides,
            "period_status": "CLOSED",
            "preliminary": False,
            "last_closed_period": 202504,
        }
    )
    return DashboardCalculations(
        year=2025,
        month=month,
        finance=FinanceSummary(finance_meta, (), Metrics(), Metrics(), Metrics()),
        plan_fact=PlanFactBreakdown(finance_meta, ()),
        cashflow=Cashflow(finance_meta, (), None, None, None),
        structures={},
        top_expenses=TopExpenses(finance_meta, 20, None, ()),
        dynamics=Dynamics(finance_meta, ()),
        headcount=Headcount(headcount_meta, ()),
        limits=LimitsAvailability(False, "NO_LIMITS_INPUT", "D34"),
    )


def test_meta_contract_for_month() -> None:
    assert serialization.meta(dashboard_result(4)) == {
        "year": 2025,
        "month": 4,
        "quarter": None,
        # Поля режима RANGE (2.5C): у месяца границ диапазона нет.
        "period_from": None,
        "period_to": None,
        "mode": "MONTH",
        "requested_period": "2025-04",
        "requested_periods": [],
        "requested_period_statuses": [],
        "requested_period_status": "OPEN",
        "preliminary": True,
        "last_closed_period": "2025-03",
        "fact_through_period": "2025-03",
        "plan_version_code": "SYNTH_V1",
        "opening_balance_confirmed": False,
        "limits_available": False,
        "limits_reason": "NO_LIMITS_INPUT",
        # Дат актуализации нет: система ничего не утверждает о свежести данных (D153).
        "actualization": {"status": "NONE", "effective_date": None, "missing_periods": []},
    }


def test_ytd_meta_has_null_month_and_period() -> None:
    result = serialization.meta(
        dashboard_result(None, period_id=None, period_status=None, preliminary=False)
    )

    assert result["mode"] == "YTD"
    assert result["month"] is None
    assert result["requested_period"] is None
    assert result["requested_period_status"] is None


def test_dashboard_shape_has_one_meta_and_blocks_without_metadata() -> None:
    payload = serialization.dashboard(dashboard_result(4))

    assert list(payload) == [
        "meta",
        "finance_summary",
        "plan_fact",
        "cashflow",
        "structures",
        "top_expenses",
        "dynamics",
        "headcount",
        "limits",
        # Блоки аналитики добавлены отдельными полями: старые блоки не изменились.
        "selected_period",
        "ytd",
        "comparison",
        "drivers",
        "rankings",
        "data_quality",
        "insights",
        "alerts",
        "filters",
    ]
    assert all("metadata" not in block for block in payload.values() if isinstance(block, dict))
    # Состояние численности — собственное (HEADCOUNT_FACT), а не копия meta.
    assert payload["headcount"]["requested_period_status"] == "CLOSED"
    assert payload["headcount"]["preliminary"] is False
    assert payload["headcount"]["last_closed_period"] == "2025-04"
    assert "average_actual" not in payload["headcount"]
    parse(serialization.to_json(payload))


def test_zero_plan_and_sign_mismatch_give_null_percentages_with_reason() -> None:
    summary = FinanceSummary(
        metadata=metadata(),
        groups=(
            GroupMetrics(
                code="OTHER",
                name="Прочие расходы",
                kind="expense",
                metrics=Metrics.of(Decimal("50.00"), Decimal("0.00")),
            ),
        ),
        total_income=Metrics.of(None, Decimal("1000.00")),
        total_expenses=Metrics.of(Decimal("50.00"), Decimal("0.00")),
        net_cashflow=Metrics.of(Decimal("-50.00"), Decimal("1000.00")),
        full_year_plan=(),
    )

    payload = parse(serialization.to_json(serialization.finance_summary(summary)))

    assert payload["groups"][0] == {
        "code": "OTHER",
        "name": "Прочие расходы",
        "kind": "expense",
        "fact": "50.00",
        "plan": "0.00",
        "variance_amount": "50.00",
        "variance_pct": None,
        "progress_pct": None,
        "pct_reason": "ZERO_BASE",
        # Долю считает слой расчётов; сериализация её только переносит (D157).
        "share_pct": None,
    }
    # Нет факта — это отсутствие данных, а не D59: причины нет.
    assert payload["totals"]["income"]["fact"] is None
    assert payload["totals"]["income"]["variance_amount"] is None
    assert payload["totals"]["income"]["pct_reason"] is None
    # План +1000 и факт −50 разных знаков: вместо −105 % — «не значимо», рубли остаются.
    net = payload["totals"]["net_cashflow"]
    assert (net["variance_amount"], net["variance_pct"], net["progress_pct"]) == (
        "-1050.00",
        None,
        None,
    )
    assert net["pct_reason"] == "SIGN_MISMATCH"


# --- JSON --------------------------------------------------------------------------------


def test_to_json_rejects_float_anywhere() -> None:
    with pytest.raises(ContractError, match=r"\$\.items\[1\]\.amount"):
        serialization.to_json({"items": [{"amount": "1.00"}, {"amount": 1.0}]})


def test_to_json_rejects_raw_decimal() -> None:
    with pytest.raises(ContractError):
        serialization.to_json({"amount": Decimal("1.00")})


def test_to_json_keeps_strings_and_integers_exact() -> None:
    text = serialization.to_json(
        {"amount": "5615321000.00", "rank": 1, "preliminary": False, "value": None, "name": "НДС"}
    )

    assert text == (
        '{"amount": "5615321000.00", "rank": 1, "preliminary": false, "value": null, "name": "НДС"}'
    )
