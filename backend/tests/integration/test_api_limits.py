# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP API лимитов и ГГЭ (фаза 2.3C, D118–D123): доступ, контракт, детализация, ошибки.

Данные 2027 года коммитятся в тестовую БД на время модуля и очищаются после него: запрос
читает их в собственной транзакции.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from openpyxl import load_workbook
from sqlalchemy import Engine

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from tests.integration.auth_helpers import (
    auth_settings,
    create_session,
    create_user,
    delete_auth_data,
    email,
)
from tests.integration.calc_fixtures import OPEN
from tests.integration.conftest import truncate_business_tables
from tests.integration.limits_fixtures import (
    ARTICLE_CODES,
    GGE_CODES,
    YEAR,
    add_fact,
    add_limits_input,
    all_articles,
    month,
)

URL = "/api/v1/limits"
MONEY = re.compile(r"^-?\d+\.\d{2}$")


@dataclass
class LimitsHttp:
    client: TestClient
    cookie: str
    user: str
    admin: str
    no_role: str

    def get(self, path: str, token: str | None, **params: Any) -> Response:
        self.client.cookies.clear()
        if token is not None:
            self.client.cookies.set(self.cookie, token)
        return self.client.get(path, params=params)


@pytest.fixture(scope="module")
def http(migrated: Engine) -> Iterator[LimitsHttp]:
    settings = auth_settings()
    # Сначала загрузки и аудит (ссылаются на пользователей), затем пользователи и сессии.
    truncate_business_tables(migrated)
    delete_auth_data(migrated)
    with migrated.begin() as connection:
        add_fact(
            connection,
            {
                month(1): [
                    ("SALARY", 100),
                    ("SOCIAL_INS", 30),
                    ("MATERIALS", 50),
                    ("SPECIAL_MACHINERY", 10),
                    ("FUEL", 5),
                    ("OFFICE_RENT", 2),
                    ("SCAFFOLD_RENT", 7),
                ],
                month(2): [("SALARY", 100), ("MATERIALS", 60)],
                month(3): [("MATERIALS", 40), ("SPARE_PARTS", 3)],
            },
            statuses={month(3): OPEN},
        )
        add_limits_input(
            connection,
            all_articles(budget=1000, historical=100, note=None),
            {
                **{code: {"limit": 500} for code in GGE_CODES},
                "MATERIALS": {
                    "limit": 500,
                    "adjustment": 30,
                    "note": "синтетическая корректировка",
                },
            },
        )
    tokens = {
        role: create_session(migrated, create_user(migrated, email(f"limits-{role}"), roles=roles))
        for role, roles in (("user", ("USER",)), ("admin", ("ADMIN",)), ("none", ()))
    }
    app.dependency_overrides[get_engine] = lambda: migrated
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield LimitsHttp(
                client=client,
                cookie=settings.auth_cookie_name,
                user=tokens["user"],
                admin=tokens["admin"],
                no_role=tokens["none"],
            )
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        truncate_business_tables(migrated)
        delete_auth_data(migrated)


def error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code


def by_code(items: list[dict[str, Any]], code: str) -> dict[str, Any]:
    return next(item for item in items if item["code"] == code)


# --- доступ -------------------------------------------------------------------------------------


PATHS = [URL, f"{URL}/articles/MATERIALS", f"{URL}/gge-groups/PIR", f"{URL}/export"]


@pytest.mark.parametrize("path", PATHS)
def test_user_and_admin_can_read(http: LimitsHttp, path: str) -> None:
    for token in (http.user, http.admin):
        response = http.get(path, token, year=YEAR)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", PATHS)
def test_session_and_role_are_required(http: LimitsHttp, path: str) -> None:
    error(http.get(path, None, year=YEAR), 401, "AUTH_REQUIRED")
    error(http.get(path, http.no_role, year=YEAR), 403, "FORBIDDEN")


def test_only_read_operations_are_published(http: LimitsHttp) -> None:
    schema = http.get("/api/openapi.json", None).json()
    limit_paths = {path: items for path, items in schema["paths"].items() if "/limits" in path}

    assert set(limit_paths) == {
        URL,
        f"{URL}/articles/{{code}}",
        f"{URL}/gge-groups/{{code}}",
        f"{URL}/export",
    }
    assert all(set(items) == {"get"} for items in limit_paths.values())


# --- сводка -------------------------------------------------------------------------------------


def test_summary_contract_and_values(http: LimitsHttp) -> None:
    body = http.get(URL, http.user, year=YEAR).json()

    meta = body["meta"]
    assert (meta["available"], meta["reason"], meta["year"]) == (True, None, YEAR)
    assert meta["limits_as_of_date"] == f"{YEAR}-09-21"
    assert meta["historical_actual_date"] == f"{YEAR}-01-01"
    assert (meta["official_actual_through"], meta["preliminary_actual_through"]) == (
        f"{YEAR}-02",
        f"{YEAR}-03",
    )
    assert [item["code"] for item in body["articles"]] == list(ARTICLE_CODES)
    assert [item["code"] for item in body["gge_groups"]] == list(GGE_CODES)
    assert "total" not in body and "totals" not in body

    materials = by_code(body["articles"], "MATERIALS")
    assert materials["official_current_actual_rub"] == "110.00"
    assert materials["preliminary_current_actual_rub"] == "150.00"
    assert materials["official_accumulated_rub"] == "210.00"
    assert materials["official_remaining_rub"] == "790.00"
    assert materials["official_utilization_pct"] == "21.00"
    assert (materials["official_status"], materials["official_exceedance_pct"]) == (
        "WITHIN_LIMIT",
        "0.00",
    )
    assert materials["official_warning"] is False
    assert materials["preliminary_through_period"] == f"{YEAR}-03"
    for item in body["articles"]:
        for key, value in item.items():
            if key.endswith(("_rub", "_pct")) and value is not None:
                assert MONEY.match(value), (key, value)


def test_gge_summary_uses_final_limit_and_shows_adjustment(http: LimitsHttp) -> None:
    groups = http.get(URL, http.user, year=YEAR).json()["gge_groups"]

    materials = by_code(groups, "MATERIALS")
    assert (materials["limit_rub"], materials["adjustment_rub"]) == ("500.00", "30.00")
    assert materials["adjustment_note"] == "синтетическая корректировка"
    # 210 от итогового лимита 500 — 42 %; корректировка не вычитается повторно.
    assert materials["official_utilization_pct"] == "42.00"
    assert "OFFICE_RENT" in by_code(groups, "OVERHEAD")["members"]
    labor = by_code(groups, "DIRECT_LABOR_NTH")
    # ЗП 100 + 200 и взносы 100 + 30: 430 из 500.
    assert (labor["official_accumulated_rub"], labor["official_status"]) == (
        "430.00",
        "WITHIN_LIMIT",
    )


def test_year_without_limits_input_is_not_an_error(http: LimitsHttp) -> None:
    response = http.get(URL, http.user, year=YEAR - 1)

    assert response.status_code == 200
    body = response.json()
    assert (body["meta"]["available"], body["meta"]["reason"]) == (False, "NO_LIMITS_INPUT")
    assert {item["official_status_reason"] for item in body["articles"]} == {"NO_LIMITS_INPUT"}


# --- детализация ---------------------------------------------------------------------------------


def test_article_detail_has_mapping_and_monthly_breakdown(http: LimitsHttp) -> None:
    body = http.get(f"{URL}/articles/TRANSPORT_SERVICES", http.user, year=YEAR).json()

    assert body["article"]["code"] == "TRANSPORT_SERVICES"
    assert [rule["category_code"] for rule in body["mapping"]] == [
        "SPECIAL_MACHINERY",
        "SPARE_PARTS",
        "FUEL",
    ]
    assert body["mapping"][0]["share"] == "1.000000"
    months = body["months"]
    assert [item["period"] for item in months] == [
        f"{YEAR}-{number:02d}" for number in range(1, 13)
    ]
    january, february, march, april = months[:4]
    assert (january["status"], january["in_official"], january["current_actual_rub"]) == (
        "CLOSED",
        True,
        "15.00",
    )
    assert [item["category_code"] for item in january["categories"]] == [
        "SPECIAL_MACHINERY",
        "FUEL",
    ]
    assert (february["current_actual_rub"], february["categories"]) == ("0.00", [])
    assert (march["status"], march["in_official"], march["in_preliminary"]) == (
        "OPEN",
        False,
        True,
    )
    assert march["current_actual_rub"] == "3.00"
    assert (april["status"], april["current_actual_rub"], april["in_preliminary"]) == (
        "NO_DATA",
        None,
        False,
    )


def test_gge_detail_lists_members_with_their_contribution(http: LimitsHttp) -> None:
    body = http.get(f"{URL}/gge-groups/DIRECT_LABOR_NTH", http.admin, year=YEAR).json()

    assert body["group"]["members"] == ["SALARY_NTH", "SOCIAL_INS_NTH"]
    assert [
        (item["code"], item["official_current_actual_rub"], item["official_accumulated_rub"])
        for item in body["members"]
    ] == [("SALARY_NTH", "200.00", "300.00"), ("SOCIAL_INS_NTH", "30.00", "130.00")]
    assert body["group"]["official_current_actual_rub"] == "230.00"


# --- ошибки ------------------------------------------------------------------------------------


def test_unknown_codes_and_year(http: LimitsHttp) -> None:
    error(http.get(f"{URL}/articles/NO_SUCH", http.user, year=YEAR), 404, "LIMIT_ARTICLE_NOT_FOUND")
    error(http.get(f"{URL}/gge-groups/NO_SUCH", http.user, year=YEAR), 404, "GGE_GROUP_NOT_FOUND")
    error(http.get(URL, http.user, year=2099), 404, "YEAR_NOT_AVAILABLE")


@pytest.mark.parametrize("params", [{}, {"year": "abc"}, {"year": 1999}])
def test_invalid_year_is_422(http: LimitsHttp, params: dict[str, Any]) -> None:
    http.client.cookies.clear()
    http.client.cookies.set(http.cookie, http.user)
    response = http.client.get(URL, params=params)

    assert response.status_code == 422


# --- выгрузка XLSX ---------------------------------------------------------------------------


def workbook_rows(response: Response) -> dict[str, list[tuple[Any, ...]]]:
    book = load_workbook(BytesIO(response.content))
    return {
        sheet.title: [tuple(row) for row in sheet.iter_rows(values_only=True)]
        for sheet in book.worksheets
    }


def test_export_returns_workbook_of_the_same_values(http: LimitsHttp) -> None:
    response = http.get(f"{URL}/export", http.user, year=YEAR)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert response.headers["content-disposition"] == (
        f'attachment; filename="nova-bi-limits-{YEAR}.xlsx"'
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    rows = workbook_rows(response)
    assert list(rows) == ["Лимиты по статьям", "Лимиты ГГЭ", "Метаданные"]
    header = rows["Лимиты по статьям"][3]
    articles = [dict(zip(header, row, strict=True)) for row in rows["Лимиты по статьям"][4:]]
    # 19 статей и ни одной итоговой строки.
    assert [row["Код"] for row in articles] == list(ARTICLE_CODES)
    materials = next(row for row in articles if row["Код"] == "MATERIALS")
    assert (materials["Накоплено (офиц.)"], materials["Накоплено (предв.)"]) == (210, 250)
    assert materials["Статус (офиц.)"] == "В лимите"
    gge_header = rows["Лимиты ГГЭ"][3]
    groups = [dict(zip(gge_header, row, strict=True)) for row in rows["Лимиты ГГЭ"][4:]]
    assert [row["Код"] for row in groups] == list(GGE_CODES)
    assert (
        next(row for row in groups if row["Код"] == "MATERIALS")["Корректировка (справочно)"] == 30
    )


def test_export_of_year_without_limits_input_has_no_invented_values(http: LimitsHttp) -> None:
    rows = workbook_rows(http.get(f"{URL}/export", http.user, year=YEAR - 1))
    meta = dict(rows["Метаданные"][1:])
    header = rows["Лимиты по статьям"][3]
    articles = [dict(zip(header, row, strict=True)) for row in rows["Лимиты по статьям"][4:]]

    assert (meta["Лимиты года загружены"], meta["Причина"]) == ("нет", "лимиты года не загружены")
    assert all(row["Бюджет"] is None and row["Накоплено (офиц.)"] is None for row in articles)
    assert {row["Статус (офиц.)"] for row in articles} == {"Нет данных"}


# --- дата актуальности BI (фаза 2.5E, D147) ------------------------------------------------


def test_without_bi_as_of_date_the_whole_year_is_shown(http: LimitsHttp) -> None:
    """Параметра нет — поведение прежнее: год целиком, и об ограничении не сообщается."""
    meta = http.get(URL, http.user, year=YEAR).json()["meta"]

    assert meta["as_of_period"] is None
    assert meta["official_actual_through"] == f"{YEAR}-02"


def test_bi_as_of_date_limits_fact_to_its_month(http: LimitsHttp) -> None:
    """Дата актуальности BI — параметр представления: факт считается по её месяц."""
    body = http.get(URL, http.user, year=YEAR, as_of=f"{YEAR}-01").json()

    meta = body["meta"]
    assert meta["as_of_period"] == f"{YEAR}-01"
    assert (meta["official_actual_through"], meta["preliminary_actual_through"]) == (
        f"{YEAR}-01",
        f"{YEAR}-01",
    )
    materials = by_code(body["articles"], "MATERIALS")
    # Февраль и март в срез не входят: 50 вместо 110 официального факта года.
    assert materials["official_current_actual_rub"] == "50.00"
    assert materials["official_accumulated_rub"] == "150.00"
    # Загруженные значения не меняются: бюджет и исторический факт те же.
    assert materials["budget_rub"] == "1000.00"
    assert meta["historical_actual_date"] == f"{YEAR}-01-01"


def test_bi_as_of_date_of_another_year_is_rejected(http: LimitsHttp) -> None:
    response = http.get(URL, http.user, year=YEAR, as_of=f"{YEAR - 1}-12")

    assert response.status_code == 422, response.text


def test_bi_as_of_date_is_written_into_the_export(http: LimitsHttp) -> None:
    rows = workbook_rows(http.get(f"{URL}/export", http.user, year=YEAR, as_of=f"{YEAR}-01"))
    meta = dict(rows["Метаданные"][1:])
    header = rows["Лимиты по статьям"][3]
    articles = [dict(zip(header, row, strict=True)) for row in rows["Лимиты по статьям"][4:]]

    assert meta["Дата актуальности BI"] == f"01.{YEAR}"
    materials = next(row for row in articles if row["Код"] == "MATERIALS")
    assert materials["Накоплено (офиц.)"] == 150
