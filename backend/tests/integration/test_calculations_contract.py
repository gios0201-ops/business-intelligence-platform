"""JSON-контракт v1 на каноническом синтетическом году (этап 5B).

Проверяется настоящий JSON: ответ проходит `serialization.to_json` и обратно `json.loads`,
причём любое дробное число при разборе — ошибка. Ожидаемые значения берутся из оракула.
"""

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Connection

from app.services.calculations import serialization
from app.services.calculations.dashboard import calculate_dashboard
from tests.integration import synthetic_year_oracle as oracle
from tests.integration.synthetic_year import SyntheticYear

MONEY_KEYS = {
    "fact",
    "plan",
    "variance_amount",
    "opening_balance",
    "closing_balance",
    "income",
    "expenses",
    "net_cashflow",
    "total",
    "total_expenses",
    "amount",
    "income_fact",
    "expenses_fact",
    "net_cashflow_fact",
    "income_plan",
    "expenses_plan",
    "net_cashflow_plan",
    "closing_balance_fact",
}
PERCENT_KEYS = {"variance_pct", "progress_pct", "share_pct"}
PERIOD_KEYS = {"period", "requested_period", "last_closed_period", "fact_through_period"}
STATUS_KEYS = {"status", "requested_period_status"}
TWO_DECIMALS = re.compile(r"^-?\d+\.\d{2}$")
YEAR_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def reject_float(value: str) -> None:
    raise AssertionError(f"в JSON появилось дробное число: {value}")


def dashboard_json(conn: Connection, month: int | None = None) -> Any:
    result = calculate_dashboard(conn, year=oracle.YEAR, month=month)
    text = serialization.to_json(serialization.dashboard(result))
    return json.loads(text, parse_float=reject_float)


def without_actualization(payload: dict[str, Any]) -> dict[str, Any]:
    """Ответ без блока актуализации: у него свой словарь значений (D153).

    `meta.actualization.status` — это `COMPLETE` / `INCOMPLETE` / `NONE`, а не состояние
    периода, и общее правило «status — это OPEN/CLOSED/NO_DATA» к нему не относится. Блок
    проверяется отдельным тестом, а не общим обходом.
    """
    meta = {key: value for key, value in payload["meta"].items() if key != "actualization"}
    return {**payload, "meta": meta}


def walk(node: Any) -> Iterator[tuple[str, Any]]:
    """Все пары «ключ, значение» вложенного JSON."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            yield from walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)


# `pct_reason` — причина отсутствия процентов по D59; кортеж оракула без неё означает `None`.
METRIC_KEYS = ("fact", "plan", "variance_amount", "variance_pct", "progress_pct", "pct_reason")


def metrics(values: tuple[str | None, ...]) -> dict[str, str | None]:
    if len(values) == len(METRIC_KEYS) - 1:
        values = (*values, None)
    return dict(zip(METRIC_KEYS, values, strict=True))


def metrics_of(item: dict[str, Any]) -> dict[str, Any]:
    return {key: item[key] for key in METRIC_KEYS}


@pytest.fixture
def ytd(conn: Connection, synthetic_year: SyntheticYear) -> Any:
    return dashboard_json(conn)


# --- общие правила -------------------------------------------------------------------------


@pytest.mark.parametrize("month", [None, 1, 2, 4, 5, 12])
def test_every_value_follows_the_contract(
    conn: Connection, synthetic_year: SyntheticYear, month: int | None
) -> None:
    payload = without_actualization(dashboard_json(conn, month))
    checked = 0

    # В численности `plan` и `fact` — люди (целые), а не деньги: проверяются отдельно.
    money_sections = {key: value for key, value in payload.items() if key != "headcount"}
    for key, value in walk(money_sections):
        if key in MONEY_KEYS and not isinstance(value, dict | list):
            assert value is None or TWO_DECIMALS.fullmatch(value), (key, value)
            checked += 1

    for key, value in walk(payload):
        if key in PERCENT_KEYS or key == "average":
            assert value is None or TWO_DECIMALS.fullmatch(value), (key, value)
        elif key in PERIOD_KEYS:
            assert value is None or YEAR_MONTH.fullmatch(value), (key, value)
        elif key in STATUS_KEYS:
            assert value in (None, "CLOSED", "OPEN", "NO_DATA"), (key, value)
        elif key in {"preliminary", "opening_balance_confirmed", "limits_available", "available"}:
            assert isinstance(value, bool), (key, value)
        elif key in {"year", "rank", "limit", "excluded_zero", "negative_included"}:
            assert type(value) is int, (key, value)

    assert checked > 100
    assert payload["meta"]["month"] == month
    assert payload["meta"]["mode"] == ("YTD" if month is None else "MONTH")


def test_meta_block(ytd: Any) -> None:
    assert ytd["meta"] == oracle.META_YTD
    assert all("metadata" not in block for block in ytd.values())
    headcount = ytd["headcount"]
    assert (
        headcount["requested_period_status"],
        headcount["preliminary"],
        headcount["last_closed_period"],
    ) == (None, False, oracle.LAST_CLOSED)


# --- сводка финансов --------------------------------------------------------------------------


def test_finance_summary_json(ytd: Any) -> None:
    finance = ytd["finance_summary"]

    assert [group["code"] for group in finance["groups"]] == list(oracle.GROUPS)
    for group in finance["groups"]:
        assert metrics_of(group) == metrics(oracle.YTD_GROUPS[group["code"]]), group["code"]
        assert group["kind"] == ("income" if group["code"] == "INCOME" else "expense")
    assert finance["totals"] == {
        name: metrics(values) for name, values in oracle.YTD_TOTALS.items()
    }
    assert {item["code"]: item["plan"] for item in finance["full_year_plan"]} == (
        oracle.FULL_YEAR_PLAN
    )


def test_plan_zero_and_missing_values_are_null(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    january = {
        group["code"]: group for group in dashboard_json(conn, 1)["finance_summary"]["groups"]
    }
    may = dashboard_json(conn, 5)

    assert metrics_of(january["OTHER"]) == metrics(oracle.JANUARY_OTHER)
    may_income = next(
        group for group in may["finance_summary"]["groups"] if group["code"] == "INCOME"
    )
    assert may_income["fact"] is None
    assert may_income["plan"] == "1000.00"
    assert may["meta"]["requested_period_status"] == "NO_DATA"
    assert may["cashflow"]["periods"] == []
    assert may["cashflow"]["opening_balance"] is None
    assert may["cashflow"]["closing_balance"] is None


def test_open_month_is_preliminary(conn: Connection, synthetic_year: SyntheticYear) -> None:
    april = dashboard_json(conn, 4)

    assert april["meta"]["preliminary"] is True
    assert april["meta"]["requested_period"] == "2025-04"
    assert april["meta"]["requested_period_status"] == "OPEN"
    assert april["meta"]["month"] == 4
    assert april["headcount"]["requested_period_status"] == "OPEN"
    assert april["headcount"]["preliminary"] is True


def test_nested_group_and_categories(ytd: Any) -> None:
    groups = {group["code"]: group for group in ytd["plan_fact"]["groups"]}

    for group_code, categories in oracle.CATEGORIES_YTD.items():
        group = groups[group_code]
        assert group["plan_level"] == oracle.PLAN_LEVELS_YTD[group_code]
        assert metrics_of(group) == metrics(oracle.YTD_GROUPS[group_code])
        assert {category["code"]: metrics_of(category) for category in group["categories"]} == {
            code: metrics(values) for code, values in categories.items()
        }
        assert all(type(category["sort_order"]) is int for category in group["categories"])


# --- денежный поток и динамика ---------------------------------------------------------------


def cashflow_json(rows: tuple[tuple[Any, ...], ...]) -> list[dict[str, Any]]:
    keys = ("period", "status", "preliminary", "opening_balance", "income", "expenses")
    keys += ("net_cashflow", "closing_balance")
    return [dict(zip(keys, row, strict=True)) for row in rows]


def test_cashflow_json(conn: Connection, ytd: Any) -> None:
    cashflow = ytd["cashflow"]

    assert cashflow["opening_balance"] == oracle.OPENING_BALANCE
    assert cashflow["opening_balance_confirmed"] is False
    assert cashflow["closing_balance"] == oracle.CASHFLOW_YTD_CLOSING
    assert cashflow["periods"] == cashflow_json(oracle.CASHFLOW_YTD)
    assert dashboard_json(conn, 4)["cashflow"]["periods"] == cashflow_json(oracle.CASHFLOW_APRIL)


def test_monthly_dynamics_json(ytd: Any) -> None:
    periods = ytd["dynamics"]["periods"]

    assert [item["period"] for item in periods] == list(oracle.MONTHS)
    for item in periods:
        row = oracle.DYNAMICS[item["period"]]
        income_fact, expenses_fact, net_fact = row["fact"]
        income_plan, expenses_plan, net_plan = row["plan"]
        # Накопительные поля проверяются отдельно (test_calculations_analytics.py): здесь
        # сравнивается помесячный ряд, каким он был в контракте до их появления.
        monthly = {key: value for key, value in item.items() if not key.endswith("_cumulative")}
        assert monthly == {
            "period": item["period"],
            "status": row["status"],
            "preliminary": row["preliminary"],
            "income_fact": income_fact,
            "expenses_fact": expenses_fact,
            "net_cashflow_fact": net_fact,
            "income_plan": income_plan,
            "expenses_plan": expenses_plan,
            "net_cashflow_plan": net_plan,
            "closing_balance_fact": row["closing"],
        }


# --- структуры и Top-N --------------------------------------------------------------------------


def structure_json(values: tuple[str, tuple[tuple[str, str, str], ...]]) -> dict[str, Any]:
    total, items = values
    return {
        "total": total,
        "items": [
            {"code": code, "amount": amount, "share_pct": share} for code, amount, share in items
        ],
    }


def test_structures_json(ytd: Any) -> None:
    structures = ytd["structures"]

    for key, values in (
        ("expenses", oracle.STRUCTURE_EXPENSES),
        ("income_categories", oracle.STRUCTURE_INCOME),
        ("project_categories", oracle.STRUCTURE_PROJECT),
    ):
        actual = structures[key]
        assert {
            "total": actual["total"],
            "items": [
                {name: item[name] for name in ("code", "amount", "share_pct")}
                for item in actual["items"]
            ],
        } == structure_json(values), key


def test_top_expenses_json(ytd: Any) -> None:
    top = ytd["top_expenses"]

    assert top["limit"] == 20
    assert top["total_expenses"] == oracle.TOP_TOTAL_EXPENSES
    assert top["excluded_zero"] == oracle.TOP_EXCLUDED_ZERO
    assert top["negative_included"] == oracle.TOP_NEGATIVE_INCLUDED
    assert [
        (item["rank"], item["group_code"], item["category_code"], item["amount"], item["share_pct"])
        for item in top["items"]
    ] == list(oracle.TOP_EXPENSES)


# --- численность и лимиты ---------------------------------------------------------------------


def test_headcount_json(ytd: Any) -> None:
    headcount = ytd["headcount"]

    assert headcount["average_periods"] == list(oracle.HEADCOUNT_AVERAGE_PERIODS)
    assert {item["code"]: item["average"] for item in headcount["average_closed_actual"]} == (
        oracle.HEADCOUNT_AVERAGES
    )
    assert [period["period"] for period in headcount["periods"]] == list(oracle.MONTHS)
    for period in headcount["periods"]:
        expected = oracle.HEADCOUNT[period["period"]]
        assert period["status"] == oracle.STATUSES[period["period"]]
        for group in period["groups"]:
            plan, fact, variance, pct = expected[group["code"]]
            assert (
                group["plan"],
                group["fact"],
                group["variance_count"],
                group["variance_pct"],
            ) == (plan, fact, variance, pct), (period["period"], group["code"])
            for key in ("plan", "fact", "variance_count"):
                assert group[key] is None or type(group[key]) is int
    parents = {group["code"]: group["parent_code"] for group in headcount["periods"][0]["groups"]}
    assert parents == {
        "WORKERS": None,
        "WORKERS_BUILDERS": "WORKERS",
        "RSIS": None,
        "WORKERS_DRIVERS": "WORKERS",
    }


@pytest.mark.parametrize("month", [1, 4, 5])
def test_average_closed_actual_is_not_a_month_value(
    conn: Connection, synthetic_year: SyntheticYear, month: int
) -> None:
    """Средняя численность — по CLOSED-месяцам с фактом, а не среднее выбранного месяца."""
    headcount = dashboard_json(conn, month)["headcount"]

    assert "average_actual" not in headcount
    assert list(headcount).index("average_periods") == (
        list(headcount).index("average_closed_actual") + 1
    )
    assert {item["code"]: item["average"] for item in headcount["average_closed_actual"]} == (
        oracle.HEADCOUNT_AVERAGES
    )
    assert headcount["average_periods"] == list(oracle.HEADCOUNT_AVERAGE_PERIODS)


def test_limits_json(ytd: Any) -> None:
    assert ytd["limits"]["available"] is False
    assert ytd["limits"]["reason"] == oracle.LIMITS_REASON
    assert "LIMITS_INPUT" in ytd["limits"]["details"]


def test_actualization_block_follows_its_own_contract(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    """Блок актуализации: свой словарь состояний и согласованные поля (D153)."""
    actualization = dashboard_json(conn, None)["meta"]["actualization"]

    assert actualization["status"] in ("COMPLETE", "INCOMPLETE", "NONE")
    assert set(actualization) == {"status", "effective_date", "missing_periods"}
    if actualization["status"] == "COMPLETE":
        assert ISO_DATE.fullmatch(actualization["effective_date"])
        assert actualization["missing_periods"] == []
    else:
        # Общей даты нет ни при неполноте, ни когда период не актуализировали ни разу.
        assert actualization["effective_date"] is None
    for period in actualization["missing_periods"]:
        assert YEAR_MONTH.fullmatch(period)
