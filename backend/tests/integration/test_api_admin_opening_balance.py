# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `/api/v1/admin/opening-balance` (фаза 2.2A): активный начальный остаток и его
подтверждение.

Данные синтетические, год 2027 из календаря seed; остаток загружается штатным шаблоном
`OPENING_BALANCE` (млн ₽). Проверяется, что подтверждение меняет только `is_confirmed` активной
загрузки, пишет один аудит, не переживает новую загрузку и снимает пометку в Dashboard.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, event, text

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    auth_settings,
    create_session,
    create_user,
    email,
)
from tests.integration.imports_admin_helpers import YEAR, Workflow, fact_rows
from tests.integration.imports_helpers import SITE_CENTER

URL = "/api/v1/admin/opening-balance"
CONFIRM = f"{URL}/confirm"
DASHBOARD = "/api/v1/dashboard"
COOKIE = "nova_bi_session"
BALANCE_KEYS = [
    "year",
    "balance_date",
    "amount",
    "is_confirmed",
    "source_ref",
    "batch_id",
    "version_no",
    "original_filename",
    "applied_at",
    "applied_by",
    "items",
    "confirmation",
    "can_confirm",
    "confirm_block_reason",
]


@dataclass
class BalanceHttp:
    client: TestClient
    workflow: Workflow
    admin_token: str
    user_token: str

    @property
    def engine(self) -> Engine:
        return self.workflow.engine

    def call(self, method: str, path: str, token: str | None = None, **kwargs: Any) -> Response:
        self.client.cookies.clear()
        if token is not None:
            self.client.cookies.set(COOKIE, token)
        if method != "GET":
            kwargs["headers"] = {**CSRF_HEADERS, **kwargs.get("headers", {})}
        try:
            return self.client.request(method, path, **kwargs)
        finally:
            self.client.cookies.clear()

    def read(self) -> dict[str, Any]:
        response = self.call("GET", URL, self.admin_token, params={"year": YEAR})
        assert response.status_code == 200, response.text
        return response.json()

    def confirm(self, batch_id: int, reason: str = "Сверено с файлом экономистов") -> Response:
        return self.call(
            "POST", CONFIRM, self.admin_token, json={"batch_id": batch_id, "reason": reason}
        )

    def dashboard(self) -> dict[str, Any]:
        response = self.call("GET", DASHBOARD, self.admin_token, params={"year": YEAR})
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def http(workflow: Workflow, storage_dir: Path) -> Iterator[BalanceHttp]:
    settings = auth_settings(import_storage_dir=storage_dir)
    user_id = create_user(workflow.engine, email("balance-reader"), roles=("USER",))
    app.dependency_overrides[get_engine] = lambda: workflow.engine
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield BalanceHttp(
                client=client,
                workflow=workflow,
                admin_token=create_session(workflow.engine, workflow.admin_id),
                user_token=create_session(workflow.engine, user_id),
            )
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)


def apply_balance(http: BalanceHttp, amount: str) -> int:
    """Применённая загрузка остатка на 01.01 года по Центре (сумма в млн ₽)."""
    return http.workflow.applied(
        "OPENING_BALANCE", [{"year": YEAR, "site": SITE_CENTER, "amount": amount}]
    )


def error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert response.headers["cache-control"] == "no-store"


def balance_rows(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT import_batch_id, year, site_id, balance_date, amount_rub, "
                    "is_confirmed, source_ref FROM fact_opening_balance ORDER BY id"
                )
            )
        ]


def active_balance_batch(engine: Engine) -> int | None:
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT batch_id FROM dataset_version_active "
                "WHERE dataset_type = 'OPENING_BALANCE' AND period_id = :january"
            ),
            {"january": YEAR * 100 + 1},
        ).scalar_one_or_none()


def confirmations(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            (row.entity, row.entity_id, row.user_id, row.payload)
            for row in connection.execute(
                text(
                    "SELECT entity, entity_id, user_id, payload FROM audit_log "
                    "WHERE action = 'OPENING_BALANCE_CONFIRMED' ORDER BY id"
                )
            )
        ]


# --- доступ ---------------------------------------------------------------------------------------


def test_only_admin_can_read_and_confirm(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")
    body = {"batch_id": batch_id, "reason": "нет"}

    error(http.call("GET", URL), 401, "AUTH_REQUIRED")
    error(http.call("GET", URL, http.user_token), 403, "FORBIDDEN")
    error(http.call("POST", CONFIRM, json=body), 401, "AUTH_REQUIRED")
    error(http.call("POST", CONFIRM, http.user_token, json=body), 403, "FORBIDDEN")

    assert all(row[5] is False for row in balance_rows(http.engine))
    assert confirmations(http.engine) == []


def test_confirm_requires_csrf_header(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")
    http.client.cookies.set(COOKIE, http.admin_token)
    try:
        response = http.client.post(CONFIRM, json={"batch_id": batch_id, "reason": "сверено"})
    finally:
        http.client.cookies.clear()

    error(response, 403, "CSRF_FAILED")
    assert confirmations(http.engine) == []


# --- чтение ---------------------------------------------------------------------------------------


def test_read_without_balance_returns_null(http: BalanceHttp) -> None:
    body = http.read()

    assert (body["year"], body["balance"]) == (YEAR, None)
    assert {2025, 2026, 2027} <= set(body["years"])


def test_read_contract_default_year_and_three_queries(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        response = http.call("GET", URL, http.admin_token)
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    # Проверка сессии + годы календаря + строки активной загрузки с последним подтверждением.
    assert len(statements) == 3, statements
    body = response.json()
    assert body["year"] == YEAR  # последний год с остатком
    balance = body["balance"]
    assert list(balance) == BALANCE_KEYS
    assert balance["balance_date"] == f"{YEAR}-01-01"
    assert balance["amount"] == "1500000.00"
    assert (balance["is_confirmed"], balance["can_confirm"], balance["confirm_block_reason"]) == (
        False,
        True,
        None,
    )
    assert (balance["batch_id"], balance["version_no"]) == (batch_id, 1)
    assert balance["applied_by"] == http.workflow.actor.email
    assert balance["source_ref"] is None
    assert balance["items"] == [{"site_code": "CTR", "site_name": "Центр", "amount": "1500000.00"}]
    assert balance["confirmation"] is None


def test_read_year_outside_calendar_is_404(http: BalanceHttp) -> None:
    error(http.call("GET", URL, http.admin_token, params={"year": 2028}), 404, "YEAR_NOT_AVAILABLE")


# --- подтверждение --------------------------------------------------------------------------------


def test_confirm_changes_only_the_flag_and_writes_one_audit(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")
    before = balance_rows(http.engine)

    response = http.confirm(batch_id, reason="  Сверено с файлом экономистов  ")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["changed"] is True
    balance = body["balance"]
    assert (balance["is_confirmed"], balance["can_confirm"], balance["confirm_block_reason"]) == (
        True,
        False,
        "ALREADY_CONFIRMED",
    )
    assert balance["confirmation"]["confirmed_by"] == http.workflow.actor.email
    assert balance["confirmation"]["reason"] == "Сверено с файлом экономистов"
    # Сумма, дата, площадка и активная загрузка не изменились — только признак.
    after = balance_rows(http.engine)
    assert [row[:5] + row[6:] for row in after] == [row[:5] + row[6:] for row in before]
    assert [row[5] for row in after] == [True]
    assert active_balance_batch(http.engine) == batch_id
    assert confirmations(http.engine) == [
        (
            "import_batch",
            str(batch_id),
            http.workflow.admin_id,
            {
                "dataset_type": "OPENING_BALANCE",
                "batch_id": batch_id,
                "version_no": 1,
                "year": YEAR,
                "balance_date": f"{YEAR}-01-01",
                "amount_rub": "1500000.00",
                "source_ref": None,
                "reason": "Сверено с файлом экономистов",
            },
        )
    ]


def test_repeated_confirm_is_idempotent(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")
    assert http.confirm(batch_id).status_code == 200

    again = http.confirm(batch_id, reason="ещё раз")

    assert again.status_code == 200
    assert again.json()["changed"] is False
    assert again.json()["balance"]["confirmation"]["reason"] == "Сверено с файлом экономистов"
    assert len(confirmations(http.engine)) == 1


BATCH = "<batch>"


@pytest.mark.parametrize(
    "body",
    [
        {"batch_id": BATCH, "reason": ""},
        {"batch_id": BATCH, "reason": "   "},
        {"batch_id": BATCH, "reason": "x" * 501},
        {"batch_id": BATCH},
        {"batch_id": BATCH, "reason": "ок", "extra": 1},
        {"batch_id": 0, "reason": "ок"},
        {"reason": "ок"},
    ],
)
def test_request_is_validated(http: BalanceHttp, body: dict[str, Any]) -> None:
    batch_id = apply_balance(http, "1,5")
    payload = {key: batch_id if value == BATCH else value for key, value in body.items()}

    response = http.call("POST", CONFIRM, http.admin_token, json=payload)

    assert response.status_code == 422, response.text
    assert confirmations(http.engine) == []
    assert all(row[5] is False for row in balance_rows(http.engine))


def test_reason_of_500_characters_is_accepted(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")

    assert http.confirm(batch_id, reason="я" * 500).status_code == 200


def test_unknown_or_foreign_batch_is_404(http: BalanceHttp) -> None:
    fact_batch = http.workflow.applied("FIN_FACT", fact_rows(1))

    error(http.confirm(999_999), 404, "OPENING_BALANCE_NOT_FOUND")
    error(http.confirm(fact_batch), 404, "OPENING_BALANCE_NOT_FOUND")
    assert confirmations(http.engine) == []


# --- новая загрузка и откат -----------------------------------------------------------------------


def test_new_import_needs_confirmation_again_and_old_one_cannot_be_confirmed(
    http: BalanceHttp,
) -> None:
    first = apply_balance(http, "1,5")
    second = apply_balance(http, "1,75")
    # Прежняя загрузка вытеснена: подтвердить её по ошибке нельзя.
    error(http.confirm(first), 409, "OPENING_BALANCE_NOT_ACTIVE")
    assert http.confirm(second).status_code == 200

    third = apply_balance(http, "2")

    balance = http.read()["balance"]
    assert (balance["batch_id"], balance["amount"]) == (third, "2000000.00")
    assert (balance["is_confirmed"], balance["can_confirm"], balance["confirmation"]) == (
        False,
        True,
        None,
    )
    flags = {row[0]: row[5] for row in balance_rows(http.engine)}
    assert flags == {first: False, second: True, third: False}


def test_rollback_returns_the_previous_version_with_its_own_confirmation(
    http: BalanceHttp,
) -> None:
    confirmed = apply_balance(http, "1,5")
    assert http.confirm(confirmed).status_code == 200
    newer = apply_balance(http, "1,75")
    assert http.read()["balance"]["is_confirmed"] is False

    http.workflow.service.rollback(http.workflow.actor, newer, reason="загружен не тот файл")

    balance = http.read()["balance"]
    assert (balance["batch_id"], balance["is_confirmed"]) == (confirmed, True)
    assert balance["confirmation"]["reason"] == "Сверено с файлом экономистов"


# --- Dashboard ------------------------------------------------------------------------------------


def test_confirmation_removes_the_unconfirmed_mark_in_dashboard(http: BalanceHttp) -> None:
    batch_id = apply_balance(http, "1,5")
    before = http.dashboard()
    assert before["meta"]["opening_balance_confirmed"] is False
    assert before["data_quality"]["opening_balance_confirmed"] is False
    assert "OPENING_BALANCE_UNCONFIRMED" in {alert["code"] for alert in before["alerts"]}

    assert http.confirm(batch_id).status_code == 200

    after = http.dashboard()
    assert after["meta"]["opening_balance_confirmed"] is True
    assert after["data_quality"]["opening_balance_confirmed"] is True
    assert "OPENING_BALANCE_UNCONFIRMED" not in {alert["code"] for alert in after["alerts"]}
    assert after["cashflow"]["opening_balance"] == before["cashflow"]["opening_balance"]
