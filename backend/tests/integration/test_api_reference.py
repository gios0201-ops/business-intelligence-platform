# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `GET /api/v1/reference` — «Справка» (фаза 2.5E, D143, D144).

Справка считается на том же синтетическом году и тем же слоем расчётов, что Dashboard,
поэтому её числа сверяются с тем же независимым оракулом 5B: итоги — со структурой расходов
и доходов, доли статей — с долями Top-N от итога расходов. Разойтись они не могут по
построению, и тест это фиксирует.
"""

import json
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from openpyxl import load_workbook

from tests.integration import synthetic_year_oracle as oracle

URL = "/api/v1/reference"
EXPORT = f"{URL}/export"
YEAR = oracle.YEAR

pytestmark = pytest.mark.usefixtures("committed_synthetic_year")


def reject_float(value: str) -> None:
    raise AssertionError(f"в JSON появилось дробное число: {value}")


def parse(response: Response) -> Any:
    return json.loads(response.content.decode("utf-8"), parse_float=reject_float)


def get_reference(client: TestClient, **params: Any) -> Any:
    response = client.get(URL, params={"year": YEAR, **params})
    assert response.status_code == 200, response.text
    return parse(response)


def rows_of(section: dict[str, Any]) -> tuple[tuple[str, str | None, str | None], ...]:
    return tuple(
        (group["code"], group["amount"], group["share_pct"]) for group in section["groups"]
    )


def items_of(section: dict[str, Any], code: str) -> dict[str, tuple[str | None, str | None]]:
    group = next(item for item in section["groups"] if item["code"] == code)
    return {item["code"]: (item["amount"], item["share_pct"]) for item in group["items"]}


# --- состав и доли --------------------------------------------------------------------------


def test_ytd_totals_and_groups_match_the_dashboard_structure(api_client: TestClient) -> None:
    body = get_reference(api_client)

    expenses_total, expense_groups = oracle.STRUCTURE_EXPENSES
    income_total, _ = oracle.STRUCTURE_INCOME
    assert body["expenses"]["total"] == expenses_total
    assert body["income"]["total"] == income_total
    assert rows_of(body["expenses"]) == expense_groups
    # Доходная группа одна: её доля от итога доходов — вся сотня процентов.
    assert rows_of(body["income"]) == (("INCOME", income_total, "100.00"),)
    assert body["meta"]["mode"] == "YTD"
    assert body["meta"]["year"] == YEAR


def test_shares_are_taken_from_the_section_total(api_client: TestClient) -> None:
    """Доля статьи — от итога расходов, а не от итога её группы: как в Top-N."""
    body = get_reference(api_client)
    shares = {category: (amount, share) for _, _, category, amount, share in oracle.TOP_EXPENSES}

    payroll = items_of(body["expenses"], "PAYROLL")
    project = items_of(body["expenses"], "PROJECT")
    other = items_of(body["expenses"], "OTHER")
    assert payroll["SALARY"] == shares["SALARY"]
    assert payroll["SOCIAL_INS"] == shares["SOCIAL_INS"]
    assert project["MATERIALS"] == shares["MATERIALS"]
    assert project["FUEL"] == shares["FUEL"]
    # Отрицательная сумма остаётся отрицательной, и доля у неё тоже отрицательная.
    assert other["OTHER_EXPENSES"] == shares["OTHER_EXPENSES"]


def test_income_items_keep_their_own_denominator(api_client: TestClient) -> None:
    _, income_items = oracle.STRUCTURE_INCOME
    body = get_reference(api_client)

    items = items_of(body["income"], "INCOME")
    assert {code: items[code] for code, _, _ in income_items} == {
        code: (amount, share) for code, amount, share in income_items
    }


def test_full_composition_has_no_top_n_cut(api_client: TestClient) -> None:
    """Статей в Справке столько, сколько их в данных: ограничения «топ-N» здесь нет."""
    body = get_reference(api_client)

    total = sum(len(group["items"]) for group in body["expenses"]["groups"])
    assert total > len(oracle.TOP_EXPENSES)
    assert total == oracle.EXPENSE_CATEGORIES_TOTAL


# --- режимы периода -------------------------------------------------------------------------


def test_month_mode_uses_the_selected_month(api_client: TestClient) -> None:
    body = get_reference(api_client, month=3)

    assert body["meta"]["mode"] == "MONTH"
    assert body["meta"]["requested_period"] == f"{YEAR}-03"
    groups = {code: amount for code, amount, _ in rows_of(body["expenses"])}
    assert groups["PAYROLL"] == oracle.MONTHLY_FACT[f"{YEAR}-03"]["PAYROLL"]


def test_quarter_mode_sums_its_months(api_client: TestClient) -> None:
    body = get_reference(api_client, quarter=1)

    assert body["meta"]["mode"] == "QUARTER"
    assert body["meta"]["requested_periods"] == [f"{YEAR}-0{month}" for month in (1, 2, 3)]
    assert body["expenses"]["total"] == oracle.STRUCTURE_EXPENSES[0]


def test_range_mode_sums_exactly_the_chosen_months(api_client: TestClient) -> None:
    body = get_reference(api_client, period_from=f"{YEAR}-03", period_to=f"{YEAR}-04")

    assert body["meta"]["mode"] == "RANGE"
    assert (body["meta"]["period_from"], body["meta"]["period_to"]) == (
        f"{YEAR}-03",
        f"{YEAR}-04",
    )
    groups = {code: amount for code, amount, _ in rows_of(body["expenses"])}
    assert groups["PAYROLL"] == oracle.RANGE_MAR_APR_FACT["PAYROLL"]
    assert body["income"]["total"] == oracle.RANGE_MAR_APR_FACT["INCOME"]


def test_month_and_quarter_together_are_rejected(api_client: TestClient) -> None:
    response = api_client.get(URL, params={"year": YEAR, "month": 3, "quarter": 1})
    assert response.status_code == 422


def test_range_across_years_is_rejected(api_client: TestClient) -> None:
    response = api_client.get(
        URL, params={"year": YEAR, "period_from": f"{YEAR}-11", "period_to": f"{YEAR + 1}-01"}
    )
    assert response.status_code == 422


# --- выгрузка -------------------------------------------------------------------------------


def sheet_rows(response: Response) -> list[list[Any]]:
    book = load_workbook(BytesIO(response.content))
    return [list(row) for row in book["Справка"].iter_rows(values_only=True)]


def test_export_repeats_the_same_numbers(api_client: TestClient) -> None:
    body = get_reference(api_client)
    response = api_client.get(EXPORT, params={"year": YEAR})

    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == (
        f'attachment; filename="nova-bi-reference-{YEAR}-YTD.xlsx"'
    )
    rows = sheet_rows(response)
    money = {
        str(row[3]): row[4] for row in rows if row[1] in ("Итого", "Группа") and row[4] is not None
    }
    assert money["Расходы — итого"] == float(body["expenses"]["total"])
    assert money["ФОТ"] == float(
        next(g["amount"] for g in body["expenses"]["groups"] if g["code"] == "PAYROLL")
    )
    # Формул в файле нет: только значения.
    assert not any(isinstance(cell, str) and cell.startswith("=") for row in rows for cell in row)


def test_export_names_the_selected_period(api_client: TestClient) -> None:
    response = api_client.get(
        EXPORT, params={"year": YEAR, "period_from": f"{YEAR}-03", "period_to": f"{YEAR}-04"}
    )

    assert response.headers["content-disposition"] == (
        f'attachment; filename="nova-bi-reference-{YEAR}-03_{YEAR}-04.xlsx"'
    )
    header = {str(row[0]): row[1] for row in sheet_rows(response)[:8]}
    assert header["Период"] == f"{YEAR}-03_{YEAR}-04"
    assert header["Режим"] == "RANGE"
    assert header["Выгружено (UTC)"] is not None
