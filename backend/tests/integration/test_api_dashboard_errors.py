# Modified for the Nova BI demo edition. See NOTICE.
"""`GET /api/v1/dashboard`: согласованный снимок и ошибки 409/500 (этап 6).

Тесты меняют закоммиченные данные, поэтому каждый получает свой синтетический год, а
бизнес-таблицы очищаются после теста.
"""

import logging
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from app.api.v1 import dashboard as dashboard_route
from app.services.calculations import queries
from app.services.calculations.errors import DataStateInconsistentError
from tests.integration.conftest import commit_synthetic_year, truncate_business_tables
from tests.integration.helpers import execute
from tests.integration.synthetic_year import SyntheticYear, switch_synthetic_year_versions
from tests.observability_helpers import JsonLogCapture, sample

URL = "/api/v1/dashboard"
YEAR = 2025
REQUEST_ID = "5ca1ab1e5ca1ab1e5ca1ab1e5ca1ab1e"


@pytest.fixture
def fresh_year(migrated: Engine) -> Iterator[SyntheticYear]:
    try:
        yield commit_synthetic_year(migrated)
    finally:
        truncate_business_tables(migrated)


def group(payload: dict[str, Any], code: str) -> dict[str, Any]:
    return next(item for item in payload["finance_summary"]["groups"] if item["code"] == code)


def workers_average(payload: dict[str, Any]) -> str | None:
    averages = payload["headcount"]["average_closed_actual"]
    return next(item["average"] for item in averages if item["code"] == "WORKERS")


# --- согласованный снимок ---------------------------------------------------------------------


def test_one_request_is_one_snapshot(
    api_client: TestClient,
    migrated: Engine,
    fresh_year: SyntheticYear,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Версии переключаются и коммитятся посреди запроса — ответ остаётся согласованным."""
    original = queries.fact_by_category
    observed: dict[str, str] = {}

    def switch_then_read(connection: Connection, active: Any) -> Any:
        # Контекст уже построен, агрегаты ещё не прочитаны. Другая транзакция коммитит новую
        # версию февраля, закрытие апреля и другую активную версию плана.
        with migrated.begin() as other:
            switch_synthetic_year_versions(other, fresh_year)
        observed["isolation"] = connection.execute(text("SHOW transaction_isolation")).scalar_one()
        observed["read_only"] = connection.execute(text("SHOW transaction_read_only")).scalar_one()
        return original(connection, active)

    monkeypatch.setattr(queries, "fact_by_category", switch_then_read)
    during = api_client.get(URL, params={"year": YEAR})
    monkeypatch.undo()
    after = api_client.get(URL, params={"year": YEAR})

    assert during.status_code == after.status_code == 200
    old, new = during.json(), after.json()
    assert observed == {"isolation": "repeatable read", "read_only": "on"}
    # Первый ответ целиком — состояние до переключения.
    assert (old["meta"]["plan_version_code"], old["meta"]["last_closed_period"]) == (
        "SYNTH_2025_V1",
        "2025-03",
    )
    assert (group(old, "INCOME")["fact"], group(old, "INCOME")["plan"]) == ("2500.00", "2700.00")
    assert old["dynamics"]["periods"][1]["income_fact"] == "1000.00"
    assert old["cashflow"]["closing_balance"] == "1600.00"
    assert workers_average(old) == "108.00"
    # Следующий запрос видит новое состояние: кеша между запросами нет.
    assert (new["meta"]["plan_version_code"], new["meta"]["last_closed_period"]) == (
        "SYNTH_2025_DRAFT",
        "2025-04",
    )
    assert (group(new, "INCOME")["fact"], group(new, "INCOME")["plan"]) == ("6600.00", "99999.00")
    assert workers_average(new) == "131.00"


# --- 409 ---------------------------------------------------------------------------------------


def assert_inconsistent(response: Any) -> None:
    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "DATA_STATE_INCONSISTENT",
            "message": "Dashboard data state is inconsistent",
        }
    }
    assert response.headers["cache-control"] == "no-store"


def test_pointer_to_rolled_back_batch_returns_409(
    api_client: TestClient,
    migrated: Engine,
    fresh_year: SyntheticYear,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with migrated.begin() as connection:
        execute(
            connection,
            "UPDATE import_batch SET status = 'ROLLED_BACK' WHERE batch_id = :batch_id",
            batch_id=fresh_year.fact_batch_april,
        )
    caplog.set_level(logging.ERROR, logger="app.api.v1.errors")

    response = api_client.get(URL, params={"year": YEAR})

    assert_inconsistent(response)
    for fragment in ("ROLLED_BACK", "import_batch", "батч", str(fresh_year.fact_batch_april)):
        assert fragment not in response.text
    # Техническое описание — в логе сервера.
    records = [record for record in caplog.records if record.name == "app.api.v1.errors"]
    assert records and records[0].exc_info is not None
    assert isinstance(records[0].exc_info[1], DataStateInconsistentError)
    assert "ROLLED_BACK" in str(records[0].exc_info[1])


def test_fractional_headcount_returns_409(
    api_client: TestClient, migrated: Engine, fresh_year: SyntheticYear
) -> None:
    with migrated.begin() as connection:
        execute(connection, "UPDATE fact_headcount SET value = 105.5 WHERE value = 105")

    assert_inconsistent(api_client.get(URL, params={"year": YEAR}))


# --- 500 -----------------------------------------------------------------------------------------


def test_unexpected_error_returns_500_without_details(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch, json_log: JsonLogCapture
) -> None:
    def failing(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("LEAK-MARKER: SELECT stored_path FROM import_batch; /var/lib/nova-bi")

    monkeypatch.setattr(dashboard_route, "dashboard_from_context", failing)
    failures = sample("nova_bi_dashboard_requests_total", mode="YTD", outcome="failure")

    response = api_client.get(URL, params={"year": YEAR}, headers={"X-Request-ID": REQUEST_ID})

    # Оператор находит трассировку по идентификатору из ответа.
    assert response.headers["x-request-id"] == REQUEST_ID
    [failure] = json_log.events("unhandled_exception")
    assert (failure["request_id"], failure["method"], failure["path"]) == (REQUEST_ID, "GET", URL)
    assert failure["error_type"] == "RuntimeError"
    assert "LEAK-MARKER" in failure["traceback"]
    assert sample("nova_bi_dashboard_requests_total", mode="YTD", outcome="failure") == failures + 1

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}
    }
    for fragment in (
        "LEAK-MARKER",
        "SELECT",
        "stored_path",
        "/var/lib",
        "Traceback",
        "RuntimeError",
    ):
        assert fragment not in response.text


# --- метрики -------------------------------------------------------------------------------------


def dashboard_count(mode: str, outcome: str) -> float:
    return sample("nova_bi_dashboard_requests_total", mode=mode, outcome=outcome)


def test_dashboard_outcomes_are_counted(
    api_client: TestClient, migrated: Engine, fresh_year: SyntheticYear
) -> None:
    before = {
        "ytd": dashboard_count("YTD", "success"),
        "month": dashboard_count("MONTH", "success"),
        "rejected": dashboard_count("YTD", "rejected"),
        "failure": dashboard_count("YTD", "failure"),
        "durations": sample("nova_bi_dashboard_duration_seconds_count", mode="YTD"),
    }

    assert api_client.get(URL, params={"year": YEAR}).status_code == 200
    assert api_client.get(URL, params={"year": YEAR, "month": 3}).status_code == 200
    assert api_client.get(URL, params={"year": 2099}).status_code == 404
    with migrated.begin() as connection:
        execute(connection, "UPDATE fact_headcount SET value = 105.5 WHERE value = 105")
    assert api_client.get(URL, params={"year": YEAR}).status_code == 409

    assert dashboard_count("YTD", "success") == before["ytd"] + 1
    assert dashboard_count("MONTH", "success") == before["month"] + 1
    # Неизвестный год — ожидаемый отказ; несогласованные данные — сбой для оператора.
    assert dashboard_count("YTD", "rejected") == before["rejected"] + 1
    assert dashboard_count("YTD", "failure") == before["failure"] + 1
    assert sample("nova_bi_dashboard_duration_seconds_count", mode="YTD") == before["durations"] + 3
