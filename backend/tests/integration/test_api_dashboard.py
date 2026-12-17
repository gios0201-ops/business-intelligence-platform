"""HTTP-контракт `GET /api/v1/dashboard` на каноническом синтетическом году (этап 6).

Проверяется настоящий HTTP-ответ: байты тела разбираются как JSON, причём любое число с
дробной частью — ошибка. Ожидаемые значения — из независимого оракула 5B.
"""

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, event

from app.services.calculations import serialization
from app.services.calculations.context import snapshot_connection
from app.services.calculations.dashboard import calculate_dashboard
from tests.integration import synthetic_year_oracle as oracle
from tests.integration.synthetic_year import SyntheticYear

URL = "/api/v1/dashboard"
YEAR = oracle.YEAR
# 12 запросов слоя расчётов + 1 запрос проверки сессии (этап 8).
CALCULATION_QUERIES = 12
MAX_DASHBOARD_QUERIES = 14

TOP_LEVEL_KEYS = [
    "meta",
    "finance_summary",
    "plan_fact",
    "cashflow",
    "structures",
    "top_expenses",
    "dynamics",
    "headcount",
    "limits",
    # Блоки аналитики этапа Modern BI: добавлены полями, старые блоки не изменились.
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
PERCENT_KEYS = {"variance_pct", "progress_pct", "share_pct", "average"}
PERIOD_KEYS = {"period", "requested_period", "last_closed_period", "fact_through_period"}
STATUS_KEYS = {"status", "requested_period_status"}
TWO_DECIMALS = re.compile(r"^-?\d+\.\d{2}$")
YEAR_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# `pct_reason` — причина отсутствия процентов по D59; кортеж оракула без неё означает `None`.
METRIC_KEYS = ("fact", "plan", "variance_amount", "variance_pct", "progress_pct", "pct_reason")

pytestmark = pytest.mark.usefixtures("committed_synthetic_year")


def reject_float(value: str) -> None:
    raise AssertionError(f"в JSON появилось дробное число: {value}")


def parse(response: Response) -> Any:
    return json.loads(response.content.decode("utf-8"), parse_float=reject_float)


def get_dashboard(client: TestClient, month: int | None = None) -> Any:
    params = {"year": YEAR} if month is None else {"year": YEAR, "month": month}
    response = client.get(URL, params=params)
    assert response.status_code == 200, response.text
    return parse(response)


def walk(node: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            yield from walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)


def metrics(values: tuple[str | None, ...]) -> dict[str, str | None]:
    if len(values) == len(METRIC_KEYS) - 1:
        values = (*values, None)
    return dict(zip(METRIC_KEYS, values, strict=True))


def metrics_of(item: dict[str, Any]) -> dict[str, Any]:
    return {key: item[key] for key in METRIC_KEYS}


@pytest.fixture(scope="module")
def ytd(api_client: TestClient, committed_synthetic_year: SyntheticYear) -> Any:
    return get_dashboard(api_client)


# --- 200: режимы и состояния периодов ------------------------------------------------------


def test_ytd_returns_200_with_json_and_no_store(api_client: TestClient) -> None:
    response = api_client.get(URL, params={"year": YEAR})

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    assert parse(response)["meta"] == oracle.META_YTD


def test_closed_month(api_client: TestClient) -> None:
    payload = get_dashboard(api_client, 3)
    meta = payload["meta"]

    assert (meta["mode"], meta["requested_period"], meta["requested_period_status"]) == (
        "MONTH",
        "2025-03",
        "CLOSED",
    )
    assert meta["preliminary"] is False
    assert {group["code"]: group["fact"] for group in payload["finance_summary"]["groups"]} == (
        oracle.MONTHLY_FACT["2025-03"]
    )


def test_open_month_is_preliminary(api_client: TestClient) -> None:
    payload = get_dashboard(api_client, 4)

    assert payload["meta"]["requested_period_status"] == "OPEN"
    assert payload["meta"]["preliminary"] is True
    assert payload["cashflow"]["periods"][0]["preliminary"] is True
    assert payload["cashflow"]["opening_balance"] == "1600.00"
    assert payload["cashflow"]["closing_balance"] == "1390.00"
    assert payload["headcount"]["requested_period_status"] == "OPEN"
    assert payload["headcount"]["preliminary"] is True


def test_no_data_month_returns_null_facts_and_existing_plan(api_client: TestClient) -> None:
    payload = get_dashboard(api_client, 5)
    finance = payload["finance_summary"]

    assert payload["meta"]["requested_period_status"] == "NO_DATA"
    assert payload["meta"]["preliminary"] is False
    assert all(group["fact"] is None for group in finance["groups"])
    assert {group["code"]: group["plan"] for group in finance["groups"]} == (
        oracle.MONTHLY_PLAN["2025-05"]
    )
    assert metrics_of(finance["groups"][0]) == metrics(oracle.MAY_INCOME)
    assert finance["totals"]["expenses"]["fact"] is None
    assert payload["cashflow"]["periods"] == []
    assert payload["cashflow"]["opening_balance"] is None
    assert payload["cashflow"]["closing_balance"] is None
    assert payload["structures"]["expenses"] == {"total": None, "items": []}
    assert payload["top_expenses"]["items"] == []
    assert payload["top_expenses"]["total_expenses"] is None


def test_business_gaps_are_not_errors(api_client: TestClient) -> None:
    """Нет плана, остаток не подтверждён, лимиты недоступны — это 200, а не ошибка."""
    payload = get_dashboard(api_client, 2)
    other = next(g for g in payload["finance_summary"]["groups"] if g["code"] == "OTHER")

    assert metrics_of(other) == metrics(oracle.FEBRUARY_OTHER)
    assert payload["meta"]["opening_balance_confirmed"] is False
    assert payload["cashflow"]["opening_balance_confirmed"] is False
    assert payload["meta"]["limits_available"] is False
    assert payload["limits"]["available"] is False


# --- 422 и 404 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "params",
    [
        {"year": YEAR, "month": 0},
        {"year": YEAR, "month": 13},
        {"year": YEAR, "month": "x"},
        {"year": "abc"},
        {"year": 1999},
        {"year": 2101},
        {},
    ],
)
def test_invalid_query_returns_standard_422(api_client: TestClient, params: dict[str, Any]) -> None:
    response = api_client.get(URL, params=params)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


def test_unknown_year_returns_404(api_client: TestClient) -> None:
    response = api_client.get(URL, params={"year": 2030})

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "YEAR_NOT_AVAILABLE", "message": "Requested year is not available"}
    }
    assert response.headers["cache-control"] == "no-store"


# --- контракт ----------------------------------------------------------------------------------


def test_top_level_structure(ytd: Any) -> None:
    assert list(ytd) == TOP_LEVEL_KEYS
    assert all("metadata" not in block for block in ytd.values() if isinstance(block, dict))


def without_actualization(payload: dict[str, Any]) -> dict[str, Any]:
    """Ответ без блока актуализации: у него свой словарь значений (D153).

    `meta.actualization.status` — это `COMPLETE` / `INCOMPLETE` / `NONE`, а не состояние
    периода, и общее правило «status — это OPEN/CLOSED/NO_DATA» к нему не относится. Блок
    проверяется отдельным тестом, а не общим обходом.
    """
    meta = {key: value for key, value in payload["meta"].items() if key != "actualization"}
    return {**payload, "meta": meta}


@pytest.mark.parametrize("month", [None, 1, 2, 4, 5, 12])
def test_every_value_follows_the_contract(api_client: TestClient, month: int | None) -> None:
    payload = without_actualization(get_dashboard(api_client, month))
    money_checked = 0

    # В численности `plan` и `fact` — люди (целые), а не деньги: проверяются отдельно.
    for key, value in walk({k: v for k, v in payload.items() if k != "headcount"}):
        if key in MONEY_KEYS and not isinstance(value, dict | list):
            assert value is None or TWO_DECIMALS.fullmatch(value), (key, value)
            money_checked += 1
    for key, value in walk(payload):
        if key in PERCENT_KEYS:
            assert value is None or TWO_DECIMALS.fullmatch(value), (key, value)
        elif key in PERIOD_KEYS:
            assert value is None or YEAR_MONTH.fullmatch(value), (key, value)
        elif key in STATUS_KEYS:
            assert value in (None, "CLOSED", "OPEN", "NO_DATA"), (key, value)
        elif key in {"preliminary", "opening_balance_confirmed", "limits_available", "available"}:
            assert value is None or isinstance(value, bool), (key, value)
        elif key in {"year", "rank", "limit", "excluded_zero", "negative_included", "sort_order"}:
            assert type(value) is int, (key, value)
    for group in (g for period in payload["headcount"]["periods"] for g in period["groups"]):
        for key in ("plan", "fact", "variance_count"):
            assert group[key] is None or type(group[key]) is int

    assert money_checked > 100
    assert payload["meta"]["mode"] == ("YTD" if month is None else "MONTH")


def test_finance_summary(ytd: Any) -> None:
    finance = ytd["finance_summary"]

    assert [group["code"] for group in finance["groups"]] == list(oracle.GROUPS)
    for group in finance["groups"]:
        assert metrics_of(group) == metrics(oracle.YTD_GROUPS[group["code"]]), group["code"]
    assert finance["totals"] == {name: metrics(v) for name, v in oracle.YTD_TOTALS.items()}
    assert {item["code"]: item["plan"] for item in finance["full_year_plan"]} == (
        oracle.FULL_YEAR_PLAN
    )


def test_plan_fact_tree(ytd: Any) -> None:
    groups = {group["code"]: group for group in ytd["plan_fact"]["groups"]}

    for group_code, categories in oracle.CATEGORIES_YTD.items():
        assert groups[group_code]["plan_level"] == oracle.PLAN_LEVELS_YTD[group_code]
        assert {c["code"]: metrics_of(c) for c in groups[group_code]["categories"]} == {
            code: metrics(values) for code, values in categories.items()
        }


def test_cashflow(ytd: Any) -> None:
    keys = ("period", "status", "preliminary", "opening_balance", "income", "expenses")
    keys += ("net_cashflow", "closing_balance")

    assert ytd["cashflow"]["opening_balance"] == oracle.OPENING_BALANCE
    assert ytd["cashflow"]["closing_balance"] == oracle.CASHFLOW_YTD_CLOSING
    assert ytd["cashflow"]["periods"] == [
        dict(zip(keys, row, strict=True)) for row in oracle.CASHFLOW_YTD
    ]


def test_dynamics(ytd: Any) -> None:
    periods = ytd["dynamics"]["periods"]

    assert [item["period"] for item in periods] == list(oracle.MONTHS)
    for item in periods:
        row = oracle.DYNAMICS[item["period"]]
        assert (item["status"], item["preliminary"]) == (row["status"], row["preliminary"])
        assert (item["income_fact"], item["expenses_fact"], item["net_cashflow_fact"]) == row[
            "fact"
        ]
        assert (item["income_plan"], item["expenses_plan"], item["net_cashflow_plan"]) == row[
            "plan"
        ]
        assert item["closing_balance_fact"] == row["closing"]


def test_structures(ytd: Any) -> None:
    for key, (total, items) in (
        ("expenses", oracle.STRUCTURE_EXPENSES),
        ("income_categories", oracle.STRUCTURE_INCOME),
        ("project_categories", oracle.STRUCTURE_PROJECT),
    ):
        structure = ytd["structures"][key]
        assert structure["total"] == total
        assert [(i["code"], i["amount"], i["share_pct"]) for i in structure["items"]] == list(items)


def test_top_expenses(ytd: Any) -> None:
    top = ytd["top_expenses"]

    assert (top["limit"], top["total_expenses"]) == (20, oracle.TOP_TOTAL_EXPENSES)
    assert (top["excluded_zero"], top["negative_included"]) == (
        oracle.TOP_EXCLUDED_ZERO,
        oracle.TOP_NEGATIVE_INCLUDED,
    )
    assert [
        (i["rank"], i["group_code"], i["category_code"], i["amount"], i["share_pct"])
        for i in top["items"]
    ] == list(oracle.TOP_EXPENSES)


def test_headcount_average_closed_actual(api_client: TestClient) -> None:
    for month in (None, 1, 4, 5):
        response = api_client.get(URL, params={"year": YEAR, **({"month": month} if month else {})})
        headcount = parse(response)["headcount"]

        assert b"average_actual" not in response.content
        assert {i["code"]: i["average"] for i in headcount["average_closed_actual"]} == (
            oracle.HEADCOUNT_AVERAGES
        )
        assert headcount["average_periods"] == list(oracle.HEADCOUNT_AVERAGE_PERIODS)


def test_headcount_periods(ytd: Any) -> None:
    for period in ytd["headcount"]["periods"]:
        expected = oracle.HEADCOUNT[period["period"]]
        assert {
            g["code"]: (g["plan"], g["fact"], g["variance_count"], g["variance_pct"])
            for g in period["groups"]
        } == expected


def test_limits(ytd: Any) -> None:
    assert ytd["limits"]["available"] is False
    assert ytd["limits"]["reason"] == oracle.LIMITS_REASON
    assert "LIMITS_INPUT" in ytd["limits"]["details"]


def test_cyrillic_names_are_utf8_not_escaped(api_client: TestClient) -> None:
    response = api_client.get(URL, params={"year": YEAR})

    assert "Заработная плата + НДФЛ".encode() in response.content
    assert b"\\u04" not in response.content


def test_http_json_equals_calculation_layer(api_client: TestClient, migrated: Engine) -> None:
    for month in (None, 3, 4, 5):
        with snapshot_connection(migrated) as connection:
            expected = serialization.dashboard(
                calculate_dashboard(connection, year=YEAR, month=month)
            )

        actual = get_dashboard(api_client, month)
        assert actual == json.loads(serialization.to_json(expected))
        # Порядок полей тоже совпадает: модели ответа повторяют сериализацию, а не переставляют.
        assert json.dumps(actual, ensure_ascii=False) == serialization.to_json(expected)


# --- число запросов и одна транзакция -----------------------------------------------------------


def test_full_dashboard_query_budget_and_single_snapshot(
    api_client: TestClient, migrated: Engine
) -> None:
    statements: list[str] = []
    calculation: list[str] = []
    transactions: set[int] = set()
    options: set[tuple[Any, Any]] = set()

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)
        if "user_session" in statement:
            return
        calculation.append(statement)
        transactions.add(id(connection.get_transaction()))
        execution = connection.get_execution_options()
        options.add((execution.get("isolation_level"), execution.get("postgresql_readonly")))

    event.listen(migrated, "before_cursor_execute", listener)
    try:
        get_dashboard(api_client)
    finally:
        event.remove(migrated, "before_cursor_execute", listener)

    # Проверка сессии — один запрос (сессия, пользователь и роли вместе), вне снимка расчётов.
    auth = [statement for statement in statements if "user_session" in statement]
    assert len(auth) == 1
    assert statements.index(auth[0]) == 0, "сессия проверяется до расчётов"
    assert not any(word in auth[0].upper() for word in ("UPDATE", "INSERT", "DELETE"))
    # Слой расчётов делает 12 запросов; FastAPI и Pydantic SQL не добавляют.
    assert len(statements) <= MAX_DASHBOARD_QUERIES
    assert len(calculation) == CALCULATION_QUERIES
    assert len(statements) == CALCULATION_QUERIES + 1
    assert len(transactions) == 1, "весь расчёт Dashboard — одна транзакция"
    assert options == {("REPEATABLE READ", True)}


# --- OpenAPI --------------------------------------------------------------------------------------


def test_openapi_describes_dashboard(api_client: TestClient) -> None:
    schema = api_client.get("/api/openapi.json").json()
    operation = schema["paths"]["/api/v1/dashboard"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}
    components = schema["components"]["schemas"]

    assert parameters["year"]["required"] is True
    assert (parameters["year"]["schema"]["minimum"], parameters["year"]["schema"]["maximum"]) == (
        2000,
        2100,
    )
    assert parameters["month"]["required"] is False
    assert set(operation["responses"]) >= {"200", "401", "403", "404", "409", "422", "500"}
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/DashboardResponse"
    )
    for code in ("401", "403", "404"):
        error_schema = operation["responses"][code]["content"]["application/json"]["schema"]
        assert error_schema["$ref"].endswith("/ErrorResponse")
    assert list(components["DashboardResponse"]["properties"]) == TOP_LEVEL_KEYS
    # Режим квартала добавлен этапом Modern BI, диапазон — фазой 2.5C; прежние значения на месте.
    assert components["DashboardMeta"]["properties"]["mode"]["enum"] == [
        "YTD",
        "MONTH",
        "QUARTER",
        "RANGE",
    ]
    # Границы диапазона — необязательные параметры запроса того же маршрута.
    assert parameters["period_from"]["required"] is False
    assert parameters["period_to"]["required"] is False
    assert {"quarter", "group", "category"} <= set(parameters)
    assert parameters["quarter"]["required"] is False
    headcount = components["HeadcountResponse"]["properties"]
    assert "average_closed_actual" in headcount
    assert "average_actual" not in headcount
    fact = components["FinanceGroup"]["properties"]["fact"]["anyOf"]
    assert {"type": "null"} in fact
    assert any(item.get("type") == "string" and "pattern" in item for item in fact)
    assert api_client.get("/api/docs").status_code == 200


# --- безопасность ответа --------------------------------------------------------------------


def test_response_does_not_expose_import_internals(api_client: TestClient) -> None:
    for month in (None, 4):
        response = api_client.get(URL, params={"year": YEAR, **({"month": month} if month else {})})
        body = response.text.lower()
        payload = parse(response)

        for fragment in (
            "stored_path",
            "sha256",
            "batch",
            "source_ref",
            "synthetic.xlsx",
            "test:",
            "/var/lib",
            "select ",
            "traceback",
            "@",
        ):
            assert fragment not in body, fragment
        assert not [key for key, _ in walk(payload) if key == "id" or key.endswith("_id")]


# --- RANGE: произвольный диапазон месяцев (2.5C, D140) --------------------------------------


def get_range(client: TestClient, first: str, last: str, **extra: Any) -> Response:
    params = {"year": YEAR, "period_from": first, "period_to": last, **extra}
    return client.get(URL, params=params)


def test_range_reports_mode_bounds_and_period_statuses(api_client: TestClient) -> None:
    response = get_range(api_client, f"{YEAR}-03", f"{YEAR}-04")

    assert response.status_code == 200, response.text
    meta = parse(response)["meta"]
    assert meta["mode"] == "RANGE"
    assert (meta["period_from"], meta["period_to"]) == (f"{YEAR}-03", f"{YEAR}-04")
    assert meta["requested_periods"] == [f"{YEAR}-03", f"{YEAR}-04"]
    assert meta["requested_period_statuses"] == [
        {"period": f"{YEAR}-03", "status": "CLOSED"},
        {"period": f"{YEAR}-04", "status": "OPEN"},
    ]
    # Открытый месяц внутри диапазона делает срез предварительным.
    assert meta["preliminary"] is True
    assert meta["month"] is None and meta["quarter"] is None


def test_range_sums_only_selected_months(api_client: TestClient) -> None:
    payload = parse(get_range(api_client, f"{YEAR}-03", f"{YEAR}-04"))

    facts = {group["code"]: group["fact"] for group in payload["finance_summary"]["groups"]}
    assert facts == oracle.RANGE_MAR_APR_FACT


def test_range_of_a_quarter_matches_quarter_mode(api_client: TestClient) -> None:
    ranged = parse(get_range(api_client, f"{YEAR}-01", f"{YEAR}-03"))
    quarter = parse(api_client.get(URL, params={"year": YEAR, "quarter": 1}))

    assert {g["code"]: g["fact"] for g in ranged["finance_summary"]["groups"]} == (
        oracle.RANGE_JAN_MAR_FACT
    )
    assert ranged["finance_summary"]["totals"] == quarter["finance_summary"]["totals"]
    assert ranged["structures"] == quarter["structures"]
    assert ranged["top_expenses"] == quarter["top_expenses"]


def test_range_keeps_ytd_block_on_d46(api_client: TestClient) -> None:
    """Диапазон не подменяет накопленный итог: YTD остаётся цепочкой закрытых месяцев."""
    payload = parse(get_range(api_client, f"{YEAR}-03", f"{YEAR}-04"))

    assert payload["ytd"]["periods"] == list(oracle.YTD_PERIODS)
    assert payload["meta"]["last_closed_period"] == oracle.LAST_CLOSED


def test_range_has_no_comparison_base(api_client: TestClient) -> None:
    payload = parse(get_range(api_client, f"{YEAR}-02", f"{YEAR}-03"))

    assert payload["comparison"]["available"] is False
    assert payload["comparison"]["reason"] == "NOT_APPLICABLE_FOR_RANGE"


def test_range_cashflow_shows_selected_months_with_carried_balance(api_client: TestClient) -> None:
    payload = parse(get_range(api_client, f"{YEAR}-02", f"{YEAR}-03"))
    months = payload["cashflow"]["periods"]

    assert [item["period"] for item in months] == [f"{YEAR}-02", f"{YEAR}-03"]
    single = parse(api_client.get(URL, params={"year": YEAR, "month": 2}))
    # Остаток на начало февраля тот же, что в режиме месяца: цепочка идёт от января.
    assert payload["cashflow"]["opening_balance"] == single["cashflow"]["opening_balance"]


def test_range_headcount_averages_selected_months(api_client: TestClient) -> None:
    payload = parse(get_range(api_client, f"{YEAR}-01", f"{YEAR}-03"))
    headcount = payload["headcount"]

    assert [item["period"] for item in headcount["periods"]] == [
        f"{YEAR}-01",
        f"{YEAR}-02",
        f"{YEAR}-03",
    ]
    assert headcount["average_periods"] == [f"{YEAR}-01", f"{YEAR}-02", f"{YEAR}-03"]


def test_range_without_fact_returns_nulls_not_zero(api_client: TestClient) -> None:
    payload = parse(get_range(api_client, f"{YEAR}-06", f"{YEAR}-08"))
    finance = payload["finance_summary"]

    assert all(group["fact"] is None for group in finance["groups"])
    assert finance["totals"]["expenses"]["fact"] is None
    assert payload["top_expenses"]["items"] == []
    assert payload["cashflow"]["periods"] == []


@pytest.mark.parametrize(
    "params",
    [
        # Только одна граница.
        {"period_from": "2025-04"},
        {"period_to": "2025-07"},
        # Конец раньше начала.
        {"period_from": "2025-07", "period_to": "2025-04"},
        # Через границу года — в v1 не поддерживается.
        {"period_from": "2025-12", "period_to": "2026-01"},
        {"period_from": "2024-12", "period_to": "2025-03"},
        # Вместе с месяцем или кварталом.
        {"period_from": "2025-04", "period_to": "2025-06", "month": 4},
        {"period_from": "2025-04", "period_to": "2025-06", "quarter": 2},
        # Неверный формат.
        {"period_from": "2025-13", "period_to": "2025-14"},
        {"period_from": "04.2025", "period_to": "07.2025"},
    ],
)
def test_invalid_range_returns_422(api_client: TestClient, params: dict[str, Any]) -> None:
    response = api_client.get(URL, params={"year": YEAR, **params})

    assert response.status_code == 422, response.text
    assert isinstance(response.json()["detail"], list)


def test_range_rejects_explicit_comparison(api_client: TestClient) -> None:
    response = get_range(api_client, f"{YEAR}-02", f"{YEAR}-03", compare_year=YEAR, compare_month=1)

    assert response.status_code == 422, response.text


def test_range_stays_within_query_budget(api_client: TestClient, engine: Engine) -> None:
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", listener)
    try:
        response = get_range(api_client, f"{YEAR}-01", f"{YEAR}-12")
    finally:
        event.remove(engine, "before_cursor_execute", listener)

    assert response.status_code == 200, response.text
    # Диапазон на весь год не превращается в запрос на месяц: бюджет тот же, что у месяца.
    assert len(statements) <= MAX_DASHBOARD_QUERIES, statements


def test_actualization_block_follows_its_own_contract(api_client: TestClient) -> None:
    """Блок актуализации: свой словарь состояний и согласованные поля (D153)."""
    actualization = get_dashboard(api_client, None)["meta"]["actualization"]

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
