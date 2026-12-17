# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт аналитики Modern BI: новые параметры, новые блоки, детализация и выгрузка.

Проверяется ровно то, что обещано контракту:

* старый запрос (`year` + `month`) отвечает как раньше — блоки и значения не изменились;
* новые блоки существуют, но их недоступность — состояние с причиной, а не ошибка;
* отсутствие данных остаётся `null`, открытый период помечается предварительным;
* фильтр по несуществующему коду — 404 с машинным кодом, а не пустая выдача;
* месяц и квартал вместе — 422, а не молчаливый приоритет одного из них;
* расчёт по-прежнему укладывается в бюджет запросов и один снимок данных.
"""

import json
import re
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from openpyxl import load_workbook
from sqlalchemy import Engine, event

from tests.integration import synthetic_year_oracle as oracle
from tests.integration.synthetic_year import SyntheticYear

URL = "/api/v1/dashboard"
EXPORT_URL = "/api/v1/dashboard/export"
DETAILS_URL = "/api/v1/finance/details"
YEAR = oracle.YEAR
TWO_DECIMALS = re.compile(r"^-?\d+\.\d{2}$")
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Аналитика считается из уже прочитанных агрегатов: новых запросов быть не должно.
CALCULATION_QUERIES = 12
MAX_DASHBOARD_QUERIES = 14

pytestmark = pytest.mark.usefixtures("committed_synthetic_year")


def reject_float(value: str) -> None:
    raise AssertionError(f"в JSON появилось дробное число: {value}")


def parse(response: Response) -> Any:
    return json.loads(response.content.decode("utf-8"), parse_float=reject_float)


def get(client: TestClient, **params: Any) -> Any:
    response = client.get(URL, params={"year": YEAR, **params})
    assert response.status_code == 200, response.text
    return parse(response)


# --- обратная совместимость ---------------------------------------------------------------


def test_old_request_keeps_its_blocks_and_values(api_client: TestClient) -> None:
    payload = get(api_client, month=2)

    assert payload["meta"]["mode"] == "MONTH"
    assert payload["meta"]["requested_period"] == "2025-02"
    assert payload["meta"]["quarter"] is None
    # Старые блоки не изменились.
    groups = {group["code"]: group for group in payload["finance_summary"]["groups"]}
    assert groups["PERSONNEL"]["fact"] == oracle.FEBRUARY_PERSONNEL[0]
    assert groups["PERSONNEL"]["plan"] == oracle.FEBRUARY_PERSONNEL[1]
    assert payload["limits"]["available"] is False
    # Новые блоки добавлены полями и не мешают старому клиенту.
    assert payload["filters"] == {"group": None, "category": None}


def test_new_blocks_are_present_and_typed(api_client: TestClient) -> None:
    payload = get(api_client, month=2)

    assert payload["selected_period"]["mode"] == "MONTH"
    assert payload["comparison"]["available"] is True
    assert payload["drivers"]["variance"]["available"] is True
    assert isinstance(payload["rankings"]["variance"], list)
    assert payload["data_quality"]["plan_version_code"] == oracle.PLAN_VERSION_CODE
    assert isinstance(payload["insights"], list) and payload["insights"]
    assert all({"code", "severity", "values"} == set(item) for item in payload["insights"])
    assert all(item["severity"] in ("INFO", "ATTENTION") for item in payload["alerts"])


def test_comparison_values_follow_the_money_contract(api_client: TestClient) -> None:
    comparison = get(api_client, month=2)["comparison"]

    totals = {item["key"]: item for item in comparison["totals"]}
    assert totals["expenses"]["previous"] == "650.00"
    assert totals["expenses"]["current"] == "520.00"
    assert totals["expenses"]["delta"] == "-130.00"
    assert totals["expenses"]["delta_pct"] == "-20.00"
    assert totals["expenses"]["direction"] == "DOWN"
    assert all(
        value is None or TWO_DECIMALS.fullmatch(value)
        for item in comparison["totals"]
        for value in (item["current"], item["previous"], item["delta"], item["delta_pct"])
    )


def test_comparison_is_unavailable_with_a_reason_for_ytd(api_client: TestClient) -> None:
    comparison = get(api_client)["comparison"]

    assert comparison["available"] is False
    assert comparison["reason"] == "NOT_APPLICABLE_FOR_YTD"
    assert comparison["previous"] is None
    assert comparison["totals"] == []


def test_month_without_fact_keeps_nulls_in_analytics(api_client: TestClient) -> None:
    payload = get(api_client, month=5)

    assert payload["meta"]["requested_period_status"] == "NO_DATA"
    assert payload["comparison"]["available"] is False
    assert payload["drivers"]["variance"]["available"] is False
    assert payload["rankings"]["variance"] == []
    assert [item["code"] for item in payload["insights"]][0] == "PERIOD_NO_FACT"
    # План месяца по-прежнему показывается, факт остаётся null и нулём не становится.
    income = {group["code"]: group for group in payload["finance_summary"]["groups"]}["INCOME"]
    assert (income["fact"], income["plan"]) == (oracle.MAY_INCOME[0], oracle.MAY_INCOME[1])


def test_open_month_is_marked_preliminary_in_new_blocks(api_client: TestClient) -> None:
    payload = get(api_client, month=4)

    assert payload["selected_period"]["preliminary"] is True
    assert payload["comparison"]["current"]["preliminary"] is True
    assert payload["comparison"]["previous"]["preliminary"] is False
    assert "PERIOD_PRELIMINARY" in [item["code"] for item in payload["insights"]]


# --- квартал и фильтры ----------------------------------------------------------------------


def test_quarter_mode_returns_its_three_periods(api_client: TestClient) -> None:
    payload = get(api_client, quarter=1)

    assert payload["meta"]["mode"] == "QUARTER"
    assert payload["meta"]["quarter"] == 1
    assert payload["meta"]["requested_periods"] == ["2025-01", "2025-02", "2025-03"]
    assert payload["meta"]["requested_period"] is None
    assert payload["finance_summary"]["totals"]["expenses"]["fact"] == "1900.00"


def test_month_and_quarter_together_are_rejected(api_client: TestClient) -> None:
    response = api_client.get(URL, params={"year": YEAR, "month": 1, "quarter": 1})

    assert response.status_code == 422


def test_filter_narrows_the_payload(api_client: TestClient) -> None:
    payload = get(api_client, group="PAYROLL")

    assert payload["filters"] == {"group": "PAYROLL", "category": None}
    assert [group["code"] for group in payload["finance_summary"]["groups"]] == ["PAYROLL"]
    assert payload["finance_summary"]["totals"]["income"]["fact"] is None
    totals = payload["finance_summary"]["totals"]
    assert totals["expenses"]["fact"] == oracle.YTD_GROUPS["PAYROLL"][0]


def test_unknown_filter_value_is_a_404_with_machine_code(api_client: TestClient) -> None:
    response = api_client.get(URL, params={"year": YEAR, "group": "NO_SUCH_GROUP"})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DIMENSION_NOT_AVAILABLE"


# --- детализация ------------------------------------------------------------------------------


def test_details_returns_rows_of_the_selected_period(api_client: TestClient) -> None:
    response = api_client.get(
        DETAILS_URL, params={"year": YEAR, "month": 2, "category": "SALARY", "limit": 100}
    )

    assert response.status_code == 200, response.text
    payload = parse(response)
    assert payload["selected_period"]["period"] == "2025-02"
    assert payload["filters"] == {"group": "PAYROLL", "category": "SALARY"}
    assert payload["total_rows"] == len(payload["rows"])
    assert payload["rows"], "в феврале есть строки факта"
    row = payload["rows"][0]
    assert row["category_code"] == "SALARY"
    assert TWO_DECIMALS.fullmatch(row["amount"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["operation_date"])
    assert response.headers["cache-control"] == "no-store"


def test_details_are_empty_for_a_period_without_fact(api_client: TestClient) -> None:
    response = api_client.get(DETAILS_URL, params={"year": YEAR, "month": 5})

    assert response.status_code == 200
    payload = parse(response)
    assert (payload["total_rows"], payload["rows"]) == (0, [])
    assert payload["selected_period"]["has_fact"] is False


def test_details_paginate(api_client: TestClient) -> None:
    first = parse(api_client.get(DETAILS_URL, params={"year": YEAR, "limit": 1, "offset": 0}))
    second = parse(api_client.get(DETAILS_URL, params={"year": YEAR, "limit": 1, "offset": 1}))

    assert first["total_rows"] == second["total_rows"] >= 2
    assert first["rows"] != second["rows"]


def test_details_reject_impossible_page_size(api_client: TestClient) -> None:
    response = api_client.get(DETAILS_URL, params={"year": YEAR, "limit": 1000})

    assert response.status_code == 422


# --- выгрузка ----------------------------------------------------------------------------------


def test_export_returns_xlsx_with_the_expected_sheets(api_client: TestClient) -> None:
    response = api_client.get(EXPORT_URL, params={"year": YEAR, "month": 2})

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == XLSX_MEDIA_TYPE
    assert 'filename="nova-bi-analytics-2025-02.xlsx"' in response.headers["content-disposition"]
    book = load_workbook(BytesIO(response.content))
    assert book.sheetnames == [
        "Сводка",
        "План-факт",
        "Сравнение периодов",
        "Драйверы",
        "Детализация",
    ]


def test_export_reflects_the_filter_and_period(api_client: TestClient) -> None:
    response = api_client.get(EXPORT_URL, params={"year": YEAR, "quarter": 1, "group": "PAYROLL"})

    assert response.status_code == 200
    assert (
        'filename="nova-bi-analytics-2025-Q1-payroll.xlsx"'
        in (response.headers["content-disposition"])
    )
    summary = load_workbook(BytesIO(response.content))["Сводка"]
    values = {row[0]: row[1] for row in summary.iter_rows(min_row=3, max_col=2, values_only=True)}
    assert values["Период"] == "2025-Q1"
    assert values["Фильтр: группа"] == "PAYROLL"
    assert values["Режим"] == "QUARTER"


def test_export_of_a_period_without_fact_has_no_invented_zeros(api_client: TestClient) -> None:
    response = api_client.get(EXPORT_URL, params={"year": YEAR, "month": 5})

    book = load_workbook(BytesIO(response.content))
    summary = book["Сводка"]
    header_row = next(
        row
        for row in summary.iter_rows(min_row=1, max_col=1, values_only=True)
        if row[0] == "Показатель"
    )
    assert header_row is not None
    rows = [row for row in summary.iter_rows(values_only=True) if row[0] == "Доходы"]
    # Факта нет: ячейка пустая, а не ноль. План за месяц существует.
    assert rows[0][1] is None
    assert rows[0][2] is not None
    assert book["Детализация"].cell(row=1, column=1).value == "Строк факта за выбранный период нет"


# --- бюджет запросов -----------------------------------------------------------------------------


def test_analytics_does_not_add_queries(api_client: TestClient, migrated: Engine) -> None:
    statements: list[str] = []
    transactions: set[int] = set()

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)
        if "user_session" in statement:
            return
        transactions.add(id(connection.get_transaction()))

    event.listen(migrated, "before_cursor_execute", listener)
    try:
        get(api_client, month=2, group="PAYROLL")
    finally:
        event.remove(migrated, "before_cursor_execute", listener)

    calculation = [item for item in statements if "user_session" not in item]
    assert len(calculation) == CALCULATION_QUERIES
    assert len(statements) <= MAX_DASHBOARD_QUERIES
    assert len(transactions) == 1, "весь расчёт — одна транзакция"


def test_details_reads_in_one_snapshot(api_client: TestClient, migrated: Engine) -> None:
    transactions: set[int] = set()
    options: set[tuple[Any, Any]] = set()

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        if "user_session" in statement:
            return
        transactions.add(id(connection.get_transaction()))
        execution = connection.get_execution_options()
        options.add((execution.get("isolation_level"), execution.get("postgresql_readonly")))

    event.listen(migrated, "before_cursor_execute", listener)
    try:
        api_client.get(DETAILS_URL, params={"year": YEAR, "month": 2})
    finally:
        event.remove(migrated, "before_cursor_execute", listener)

    assert len(transactions) == 1
    assert options == {("REPEATABLE READ", True)}


def test_synthetic_year_fixture_is_used(committed_synthetic_year: SyntheticYear) -> None:
    assert committed_synthetic_year.active_plan_version_id > 0


# --- накопленный итог года -------------------------------------------------------------------


def test_month_response_carries_ytd_separately_from_the_period(api_client: TestClient) -> None:
    payload = get(api_client, month=4)

    ytd = payload["ytd"]
    assert ytd["periods"] == ["2025-01", "2025-02", "2025-03"]
    assert (ytd["period_from"], ytd["period_to"]) == ("2025-01", "2025-03")
    assert ytd["totals"]["expenses"]["fact"] == oracle.YTD_TOTALS["expenses"][0]
    assert ytd["totals"]["expenses"]["variance_pct"] == oracle.YTD_TOTALS["expenses"][3]
    # Выбранный открытый апрель — отдельно и предварительно.
    assert payload["finance_summary"]["totals"]["expenses"]["fact"] == "310.00"
    assert payload["selected_period"]["preliminary"] is True


def test_quarter_response_carries_ytd(api_client: TestClient) -> None:
    ytd = get(api_client, quarter=2)["ytd"]

    assert ytd["period_to"] == "2025-03"
    assert ytd["totals"]["income"]["fact"] == oracle.YTD_TOTALS["income"][0]
    assert all(
        value is None or TWO_DECIMALS.fullmatch(value)
        for block in ytd["totals"].values()
        for value in block.values()
    )


# --- сравнение с выбранным периодом (Phase 1.1) ------------------------------------------------

PERIODS_URL = "/api/v1/periods"
# Период другого года читается контекстом того года в том же снимке: календарь, активные
# версии, версия плана, справочники, остаток и факт — только при сравнении между годами.
CROSS_YEAR_EXTRA_QUERIES = 7


def count_queries(migrated: Engine, action: Any) -> tuple[int, int]:
    """Сколько запросов расчёта (без проверки сессии) и сколько транзакций у действия."""
    statements: list[str] = []
    transactions: set[int] = set()

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        if "user_session" in statement:
            return
        statements.append(statement)
        transactions.add(id(connection.get_transaction()))

    event.listen(migrated, "before_cursor_execute", listener)
    try:
        action()
    finally:
        event.remove(migrated, "before_cursor_execute", listener)
    return len(statements), len(transactions)


def test_old_link_still_compares_with_the_previous_period(api_client: TestClient) -> None:
    comparison = get(api_client, month=3)["comparison"]

    assert (comparison["basis"], comparison["adjacent"]) == ("PREVIOUS", True)
    assert comparison["previous"]["period"] == "2025-02"


def test_selected_month_changes_the_base_of_every_comparison_block(api_client: TestClient) -> None:
    payload = get(api_client, month=3, compare_month=1)

    comparison = payload["comparison"]
    assert (comparison["basis"], comparison["adjacent"]) == ("SELECTED", False)
    assert (comparison["current"]["period"], comparison["previous"]["period"]) == (
        "2025-03",
        "2025-01",
    )
    expenses = next(item for item in comparison["totals"] if item["key"] == "expenses")
    values = tuple(expenses[key] for key in ("current", "previous", "delta", "delta_pct"))
    assert values == ("730.00", "650.00", "80.00", "12.31")
    assert payload["drivers"]["comparison"]["total"] == "-420.00"
    change = next(item for item in payload["insights"] if item["code"] == "COMPARISON_CHANGE")
    assert (change["values"]["basis"], change["values"]["previous_period"]) == (
        "SELECTED",
        "2025-01",
    )


def test_selected_period_of_another_year(api_client: TestClient) -> None:
    payload = get(api_client, year=YEAR + 1, month=1, compare_year=YEAR, compare_month=1)

    comparison = payload["comparison"]
    assert comparison["available"] is True
    assert comparison["previous"]["period"] == "2025-01"
    income = next(item for item in comparison["totals"] if item["key"] == "income")
    assert (income["delta"], income["delta_pct"]) == ("-223.00", "-22.30")


def test_selected_quarter(api_client: TestClient) -> None:
    comparison = get(api_client, quarter=2, compare_quarter=1)["comparison"]

    assert (comparison["basis"], comparison["adjacent"], comparison["available"]) == (
        "SELECTED",
        True,
        True,
    )
    assert comparison["previous"]["quarter"] == 1


def test_selected_base_without_fact_is_a_reason_not_zero(api_client: TestClient) -> None:
    comparison = get(api_client, month=3, compare_month=6)["comparison"]

    assert (comparison["available"], comparison["reason"]) == (False, "COMPARISON_PERIOD_NO_FACT")
    assert comparison["totals"] == []
    assert comparison["previous"]["status"] == "NO_DATA"


@pytest.mark.parametrize(
    "params",
    [
        {"month": 3, "compare_quarter": 1},
        {"quarter": 2, "compare_month": 1},
        {"compare_month": 1},
        {"month": 3, "compare_month": 3},
        {"month": 3, "compare_month": 1, "compare_quarter": 1},
        {"month": 3, "compare_year": YEAR},
        {"month": 3, "compare_month": 13},
    ],
)
def test_contradictory_comparison_is_422(api_client: TestClient, params: dict[str, int]) -> None:
    for url in (URL, EXPORT_URL):
        response = api_client.get(url, params={"year": YEAR, **params})
        assert response.status_code == 422, (url, params, response.text)


def test_export_names_both_compared_periods(api_client: TestClient) -> None:
    response = api_client.get(EXPORT_URL, params={"year": YEAR, "month": 3, "compare_month": 1})
    assert response.status_code == 200, response.text

    sheet = load_workbook(BytesIO(response.content))["Сравнение периодов"]
    head = {row[0]: row[1] for row in sheet.iter_rows(max_row=3, max_col=2, values_only=True)}
    assert head == {
        "Период A": "2025-03",
        "Период B": "2025-01",
        "База сравнения": "выбран пользователем",
    }
    header = [cell for cell in next(sheet.iter_rows(min_row=5, max_row=5, values_only=True))]
    assert header[:4] == ["Показатель", "A (2025-03)", "B (2025-01)", "Изменение A − B, ₽"]
    rows = {row[0]: row for row in sheet.iter_rows(min_row=6, values_only=True)}
    assert rows["Расходы"][1:5] == (730, 650, 80, pytest.approx(12.31))
    drivers = load_workbook(BytesIO(response.content))["Драйверы"]
    titles = [row[0] for row in drivers.iter_rows(values_only=True) if row[0]]
    assert "Изменение к периоду B (2025-01)" in titles


def test_export_marks_d59_percentages_as_not_meaningful(api_client: TestClient) -> None:
    """D59: процент, который не считается, — «н/з», а не пустая ячейка и не число."""
    january = load_workbook(
        BytesIO(api_client.get(EXPORT_URL, params={"year": YEAR, "month": 1}).content)
    )
    summary = january["Сводка"]
    legend = {row[0]: row[1] for row in summary.iter_rows(min_row=3, max_col=2, values_only=True)}
    other = next(row for row in summary.iter_rows(values_only=True) if row[0] == "Прочие расходы")
    # Январь, прочие: факт 50, план 0 → отклонение +50 ₽, проценты «н/з».
    assert other[1:6] == (50, 0, 50, "н/з", "н/з")
    assert "D59" in legend["Проценты «н/з»"]

    march = load_workbook(
        BytesIO(
            api_client.get(
                EXPORT_URL, params={"year": YEAR, "month": 3, "compare_month": 1}
            ).content
        )
    )
    rows = {
        row[0]: row for row in march["Сравнение периодов"].iter_rows(min_row=6, values_only=True)
    }
    # Денежный результат: −230 против 350 → −580 ₽; разные знаки — «н/з» вместо −165,71 %.
    assert rows["Денежный результат"][1:5] == (-230, 350, -580, "н/з")
    assert rows["Расходы"][4] == pytest.approx(12.31)


def test_export_of_default_comparison_names_the_previous_period(api_client: TestClient) -> None:
    response = api_client.get(EXPORT_URL, params={"year": YEAR, "quarter": 2})
    sheet = load_workbook(BytesIO(response.content))["Сравнение периодов"]
    head = {row[0]: row[1] for row in sheet.iter_rows(max_row=3, max_col=2, values_only=True)}
    # Квартал раньше выгружался прочерком — теперь назван явно.
    assert head == {
        "Период A": "2025-Q2",
        "Период B": "2025-Q1",
        "База сравнения": "предыдущий период (по умолчанию)",
    }


def test_same_year_selection_does_not_add_queries(api_client: TestClient, migrated: Engine) -> None:
    queries, transactions = count_queries(
        migrated, lambda: get(api_client, month=3, compare_month=1)
    )

    assert queries == CALCULATION_QUERIES
    assert transactions == 1


def test_other_year_is_read_in_the_same_snapshot(api_client: TestClient, migrated: Engine) -> None:
    alone, _ = count_queries(migrated, lambda: get(api_client, year=YEAR + 1, month=1))
    queries, transactions = count_queries(
        migrated,
        lambda: get(api_client, year=YEAR + 1, month=1, compare_year=YEAR, compare_month=1),
    )

    assert (alone, queries - alone) == (alone, CROSS_YEAR_EXTRA_QUERIES)
    assert transactions == 1, "оба года читаются одной транзакцией"


# --- календарь периодов --------------------------------------------------------------------


def test_periods_catalog_lists_the_calendar_with_fact_state(
    api_client: TestClient, migrated: Engine
) -> None:
    captured: dict[str, Any] = {}

    def load() -> None:
        response = api_client.get(PERIODS_URL)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        captured["payload"] = parse(response)

    queries, _ = count_queries(migrated, load)
    payload = captured["payload"]

    assert queries == 1
    assert payload["dataset_type"] == "FIN_FACT"
    years = {item["year"]: item for item in payload["years"]}
    assert list(years) == sorted(years)
    months = {item["period"]: item for item in years[YEAR]["months"]}
    assert len(months) == 12
    assert [months[f"2025-0{month}"]["status"] for month in range(1, 6)] == [
        "CLOSED",
        "CLOSED",
        "CLOSED",
        "OPEN",
        "NO_DATA",
    ]
    assert (months["2025-04"]["has_fact"], months["2025-05"]["has_fact"]) == (True, False)
    assert (months["2025-08"]["month"], months["2025-08"]["quarter"]) == (8, 3)
    assert years[YEAR]["has_fact"] is True
    assert years[YEAR + 1]["months"][0]["status"] == "CLOSED"
    assert all(not item["has_fact"] for item in years[YEAR + 2]["months"])
    # Годы фильтра Dashboard — годы с фактом: на синтетике это 2025 и 2026, пустой 2027 — нет.
    assert [item["year"] for item in payload["years"] if item["has_fact"]] == [YEAR, YEAR + 1]
    assert years[YEAR + 2]["has_fact"] is False


def test_periods_catalog_requires_a_session(api_client: TestClient) -> None:
    api_client.cookies.clear()
    assert api_client.get(PERIODS_URL).status_code == 401
