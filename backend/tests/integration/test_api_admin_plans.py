# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `/api/v1/admin/plan-versions` (этап 12, D85–D90)."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, event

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
from tests.integration.imports_admin_helpers import YEAR, Workflow
from tests.integration.imports_helpers import GROUP_INCOME, plan_row
from tests.integration.plans_helpers import import_plan, plan_audit, statuses, version_id

PLANS = "/api/v1/admin/plan-versions"
DASHBOARD = "/api/v1/dashboard"
IMPORTS = "/api/v1/admin/imports"
COOKIE = "nova_bi_session"
ITEM_KEYS = [
    "id",
    "year",
    "code",
    "name",
    "status",
    "is_active",
    "activated_at",
    "activated_by",
    "coverage",
    "has_applied_data",
    "can_activate",
    "activation_block_reason",
]


@dataclass
class PlansHttp:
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

    def admin(self, method: str, path: str, **kwargs: Any) -> Response:
        return self.call(method, path, self.admin_token, **kwargs)

    def activate(self, plan_version_id: int) -> Response:
        return self.admin("POST", f"{PLANS}/{plan_version_id}/activate")

    def dashboard(self) -> dict[str, Any]:
        response = self.admin("GET", DASHBOARD, params={"year": YEAR})
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def http(workflow: Workflow, storage_dir: Path) -> Iterator[PlansHttp]:
    settings = auth_settings(import_storage_dir=storage_dir)
    user_id = create_user(workflow.engine, email("plans-reader"), roles=("USER",))
    app.dependency_overrides[get_engine] = lambda: workflow.engine
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield PlansHttp(
                client=client,
                workflow=workflow,
                admin_token=create_session(workflow.engine, workflow.admin_id),
                user_token=create_session(workflow.engine, user_id),
            )
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)


def error(response: Response, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert body["code"] == code
    assert response.headers["cache-control"] == "no-store"
    return body


def income_plan(payload: dict[str, Any]) -> str | None:
    items = payload["finance_summary"]["full_year_plan"]
    return next(item["plan"] for item in items if item["code"] == "INCOME")


# --- доступ ---------------------------------------------------------------------------------------


def test_only_admin_can_list_and_activate(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_V1", 1)
    v1 = version_id(http.engine, "SYNTH_2027_V1")

    error(http.call("GET", PLANS), 401, "AUTH_REQUIRED")
    error(http.call("POST", f"{PLANS}/{v1}/activate"), 401, "AUTH_REQUIRED")
    error(http.call("GET", PLANS, http.user_token), 403, "FORBIDDEN")
    error(http.call("POST", f"{PLANS}/{v1}/activate", http.user_token), 403, "FORBIDDEN")
    assert http.admin("GET", PLANS).status_code == 200
    assert statuses(http.engine) == {"SYNTH_2027_V1": "DRAFT"}


def test_activation_requires_csrf(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_V1", 1)
    v1 = version_id(http.engine, "SYNTH_2027_V1")

    http.client.cookies.set(COOKIE, http.admin_token)
    try:
        missing = http.client.post(f"{PLANS}/{v1}/activate")
        foreign = http.client.post(
            f"{PLANS}/{v1}/activate",
            headers={"Origin": "http://evil.example.test", "X-CSRF-Protection": "1"},
        )
    finally:
        http.client.cookies.clear()

    error(missing, 403, "CSRF_FAILED")
    error(foreign, 403, "CSRF_FAILED")
    assert statuses(http.engine) == {"SYNTH_2027_V1": "DRAFT"}
    assert plan_audit(http.engine) == []


# --- список ---------------------------------------------------------------------------------------


def test_list_contract_coverage_and_three_queries(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_V1", 1)
    import_plan(http.workflow, "SYNTH_2027_Q1", 2, months=(1, 2, 3))
    import_plan(http.workflow, "SYNTH_2027_EMPTY", 1, apply=False)
    import_plan(http.workflow, "SYNTH_2026_V1", 1, year=2026)
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        response = http.admin("GET", PLANS, params={"year": YEAR})
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    # Проверка сессии + версии с покрытием + годы календаря.
    assert len(statements) == 3, statements
    assert {2026, 2027} <= set(body["years"])
    items = {item["code"]: item for item in body["items"]}
    assert list(items) == ["SYNTH_2027_EMPTY", "SYNTH_2027_Q1", "SYNTH_2027_V1"]
    assert list(items["SYNTH_2027_V1"]) == ITEM_KEYS
    assert items["SYNTH_2027_V1"]["coverage"] == {
        "first_period": "2027-01",
        "last_period": "2027-12",
        "covered_months": 12,
        "covered_periods": [f"2027-{month:02d}" for month in range(1, 13)],
        "is_complete": True,
        "plan_rows": 12,
    }
    quarter = items["SYNTH_2027_Q1"]
    assert (quarter["coverage"]["covered_months"], quarter["coverage"]["is_complete"]) == (3, False)
    assert (quarter["can_activate"], quarter["activation_block_reason"]) == (True, None)
    empty = items["SYNTH_2027_EMPTY"]
    assert (empty["has_applied_data"], empty["can_activate"], empty["activation_block_reason"]) == (
        False,
        False,
        "NO_APPLIED_DATA",
    )
    assert empty["coverage"]["first_period"] is None and empty["coverage"]["plan_rows"] == 0
    for fragment in ("batch", "stored", "sha256", "amount", "original.xlsx"):
        assert fragment not in response.text
    everything = http.admin("GET", PLANS).json()
    assert [item["year"] for item in everything["items"]] == [2027, 2027, 2027, 2026]
    for params in ({"year": 1999}, {"year": "abc"}):
        assert http.admin("GET", PLANS, params=params).status_code == 422


# --- активация ------------------------------------------------------------------------------------


def test_activation_switches_dashboard_and_reactivation_restores_it(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_V1", 1)
    import_plan(http.workflow, "SYNTH_2027_V2", 2)
    v1, v2 = version_id(http.engine, "SYNTH_2027_V1"), version_id(http.engine, "SYNTH_2027_V2")

    first = http.activate(v1)
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "no-store"
    assert list(first.json()) == ITEM_KEYS
    assert (first.json()["status"], first.json()["is_active"]) == ("ACTIVE", True)
    assert first.json()["activated_by"] == http.workflow.actor.email
    dashboard = http.dashboard()
    assert (dashboard["meta"]["plan_version_code"], income_plan(dashboard)) == (
        "SYNTH_2027_V1",
        "12000000.00",
    )

    second = http.activate(v2)
    listed = {
        item["code"]: item
        for item in http.admin("GET", PLANS, params={"year": YEAR}).json()["items"]
    }
    assert second.json()["is_active"]
    assert (listed["SYNTH_2027_V1"]["status"], listed["SYNTH_2027_V1"]["can_activate"]) == (
        "ARCHIVED",
        True,
    )
    dashboard = http.dashboard()
    assert (dashboard["meta"]["plan_version_code"], income_plan(dashboard)) == (
        "SYNTH_2027_V2",
        "24000000.00",
    )

    assert http.activate(v1).status_code == 200
    dashboard = http.dashboard()
    assert (dashboard["meta"]["plan_version_code"], income_plan(dashboard)) == (
        "SYNTH_2027_V1",
        "12000000.00",
    )
    assert statuses(http.engine) == {"SYNTH_2027_V1": "ACTIVE", "SYNTH_2027_V2": "ARCHIVED"}
    assert [
        (entry[1], entry[2]["previous_plan_version_code"]) for entry in plan_audit(http.engine)
    ] == [
        (http.workflow.admin_id, None),
        (http.workflow.admin_id, "SYNTH_2027_V1"),
        (http.workflow.admin_id, "SYNTH_2027_V2"),
    ]


def test_repeated_activation_is_200_without_new_audit(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_V1", 1)
    v1 = version_id(http.engine, "SYNTH_2027_V1")

    first = http.activate(v1)
    again = http.activate(v1)

    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    assert again.json()["activation_block_reason"] == "ALREADY_ACTIVE"
    assert len(plan_audit(http.engine)) == 1


def test_activation_errors(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_EMPTY", 1, apply=False)
    empty = version_id(http.engine, "SYNTH_2027_EMPTY")

    not_ready = error(http.activate(empty), 409, "PLAN_VERSION_NOT_READY")
    not_found = error(http.activate(999_999), 404, "PLAN_VERSION_NOT_FOUND")

    assert not_ready == {
        "code": "PLAN_VERSION_NOT_READY",
        "message": "Plan version has no applied plan data",
    }
    assert not_found == {"code": "PLAN_VERSION_NOT_FOUND", "message": "Plan version not found"}
    assert http.admin("POST", f"{PLANS}/0/activate").status_code == 422
    assert http.admin("POST", f"{PLANS}/abc/activate").status_code == 422
    assert statuses(http.engine) == {"SYNTH_2027_EMPTY": "DRAFT"}
    assert plan_audit(http.engine) == []


def test_dashboard_plan_reads_stay_constant_with_active_plan(http: PlansHttp) -> None:
    import_plan(http.workflow, "SYNTH_2027_V1", 1)
    http.activate(version_id(http.engine, "SYNTH_2027_V1"))
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        payload = http.dashboard()
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    assert payload["meta"]["plan_version_code"] == "SYNTH_2027_V1"
    # Полный Dashboard — 13 запросов (1 сессия + 12 расчётов); здесь нет факта и численности,
    # и ленивые агрегаты этих наборов в БД не ходят. Версия плана — одно чтение, строки
    # плана — два агрегата на весь ответ, без запроса на каждый блок.
    assert len(statements) <= 13, statements
    assert len([s for s in statements if "FROM plan_version" in s]) == 1
    assert len([s for s in statements if "fact_plan_finance" in s]) == 2


def test_plan_import_through_admin_api_is_not_activated_until_explicit_action(
    http: PlansHttp,
) -> None:
    payload = http.workflow.workbook(
        "FIN_PLAN", [plan_row(date(YEAR, month, 1), GROUP_INCOME, 3) for month in range(1, 13)]
    )
    uploaded = http.call(
        "POST",
        IMPORTS,
        http.admin_token,
        data={
            "dataset_type": "FIN_PLAN",
            "plan_version_code": "SYNTH_2027_UI",
            "plan_version_name": "Синтетический план интерфейса",
        },
        files={"file": ("plan.xlsx", payload, "application/octet-stream")},
    ).json()

    applied = http.admin("POST", f"{IMPORTS}/{uploaded['batch_id']}/apply").json()

    assert applied["status"] == "APPLIED"
    assert (applied["plan_version"]["code"], applied["plan_version"]["status"]) == (
        "SYNTH_2027_UI",
        "DRAFT",
    )
    assert http.dashboard()["meta"]["plan_version_code"] is None
    activated = http.activate(version_id(http.engine, "SYNTH_2027_UI"))
    assert activated.status_code == 200
    details = http.admin("GET", f"{IMPORTS}/{uploaded['batch_id']}").json()
    assert details["plan_version"]["status"] == "ACTIVE"
    assert http.dashboard()["meta"]["plan_version_code"] == "SYNTH_2027_UI"


def test_openapi_documents_plan_versions_without_destructive_operations(http: PlansHttp) -> None:
    schema = http.call("GET", "/api/openapi.json").json()
    paths = schema["paths"]

    assert set(paths[PLANS]) == {"get"}
    assert set(paths[f"{PLANS}/{{plan_version_id}}/activate"]) == {"post"}
    assert not [
        path
        for path in paths
        if path.startswith(PLANS)
        and path
        not in {
            PLANS,
            f"{PLANS}/{{plan_version_id}}/activate",
        }
    ]
    assert set(paths[f"{PLANS}/{{plan_version_id}}/activate"]["post"]["responses"]) >= {
        "200",
        "401",
        "403",
        "404",
        "409",
        "422",
    }
    codes = set(schema["components"]["schemas"]["ErrorDetail"]["properties"]["code"]["enum"])
    assert {"PLAN_VERSION_NOT_FOUND", "PLAN_VERSION_NOT_READY"} <= codes
    assert list(schema["components"]["schemas"]["AdminPlanVersion"]["properties"]) == ITEM_KEYS
