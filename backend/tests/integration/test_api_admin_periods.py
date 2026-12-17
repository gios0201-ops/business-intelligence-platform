# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `/api/v1/admin/periods` (фаза 2.1A): статусы периодов и их явная смена.

Данные синтетические, год 2027 из календаря seed. Переходы, журнал статусов и аудит — те же,
что у CLI (`ImportService.change_period_status`); тесты проверяют, что API их не обходит и не
повторяет, а итог с начала года в Dashboard следует правилу D46 без перезапуска чего-либо.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, event, text

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.services.imports.application import periods
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    auth_settings,
    create_session,
    create_user,
    email,
)
from tests.integration.imports_admin_helpers import YEAR, Workflow, fact_rows
from tests.integration.imports_helpers import (
    PERSONNEL_WORKERS,
    headcount_row,
    period_status,
    set_period_status,
)

PERIODS = "/api/v1/admin/periods"
DASHBOARD = "/api/v1/dashboard"
COOKIE = "nova_bi_session"
JAN, FEB, MAR = 202701, 202702, 202703
STATE_KEYS = [
    "dataset_type",
    "status",
    "changed_at",
    "changed_by",
    "reason",
    "can_close",
    "close_block_reason",
    "can_reopen",
    "reopen_block_reason",
    "close_effect",
    "reopen_effect",
]
EFFECT_KEYS = [
    "ytd_through_before",
    "ytd_through_after",
    "enters_ytd",
    "blocking_period",
    "leaves_ytd",
]


@dataclass
class PeriodsHttp:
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

    def list(self, **params: Any) -> dict[str, Any]:
        response = self.admin("GET", PERIODS, params={"year": YEAR, **params})
        assert response.status_code == 200, response.text
        return response.json()

    def act(
        self, action: str, period: str, dataset: str = "FIN_FACT", reason: str = "сверено"
    ) -> Response:
        return self.admin("POST", f"{PERIODS}/{dataset}/{period}/{action}", json={"reason": reason})

    def dashboard(self, **params: Any) -> dict[str, Any]:
        response = self.admin("GET", DASHBOARD, params={"year": YEAR, **params})
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def http(workflow: Workflow, storage_dir: Path) -> Iterator[PeriodsHttp]:
    settings = auth_settings(import_storage_dir=storage_dir)
    user_id = create_user(workflow.engine, email("periods-reader"), roles=("USER",))
    app.dependency_overrides[get_engine] = lambda: workflow.engine
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield PeriodsHttp(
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


def row(body: dict[str, Any], period: str) -> dict[str, Any]:
    return next(item for item in body["items"] if item["period"] == period)


def status_log(engine: Engine, dataset_type: str, period_id: int) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            tuple(item)
            for item in connection.execute(
                text(
                    "SELECT from_status, to_status, reason, changed_by FROM period_status_log "
                    "WHERE dataset_type = :dataset_type AND period_id = :period_id ORDER BY id"
                ),
                {"dataset_type": dataset_type, "period_id": period_id},
            )
        ]


#: События смены статуса периода. Дату актуализации того же периода пишет применение
#: загрузки (D153) в ту же сущность — к статусам она отношения не имеет.
STATUS_ACTIONS = ("PERIOD_CLOSED", "PERIOD_REOPENED")


def period_audit(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            (item.action, item.entity_id, item.user_id, item.payload)
            for item in connection.execute(
                text(
                    "SELECT action, entity_id, user_id, payload FROM audit_log "
                    "WHERE entity = 'period_data_status' AND action = ANY(:actions) ORDER BY id"
                ),
                {"actions": list(STATUS_ACTIONS)},
            )
        ]


def period_audit_dates(engine: Engine) -> list[Any]:
    """Payload событий о дате актуализации периода в порядке записи."""
    with engine.connect() as connection:
        return [
            row.payload
            for row in connection.execute(
                text(
                    "SELECT payload FROM audit_log "
                    "WHERE action = 'PERIOD_ACTUALIZATION_DATE_CHANGED' ORDER BY id"
                )
            )
        ]


def open_fact_months(http: PeriodsHttp, *months: int) -> None:
    """Применённый факт делает месяцы OPEN (`NO_DATA → OPEN`), как в эксплуатации.

    Без даты актуализации: эти тесты про статусы периода, а дату ставит отдельное действие.
    """
    http.workflow.applied_without_date("FIN_FACT", fact_rows(*months))


def open_headcount_months(http: PeriodsHttp, *months: int) -> None:
    http.workflow.applied_without_date(
        "HEADCOUNT_FACT",
        [
            headcount_row(date(YEAR, month, 1), PERSONNEL_WORKERS, value=10 + month)
            for month in months
        ],
    )


# --- доступ ---------------------------------------------------------------------------------------


def test_only_admin_can_list_and_change_statuses(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)

    error(http.call("GET", PERIODS), 401, "AUTH_REQUIRED")
    error(http.call("GET", PERIODS, http.user_token), 403, "FORBIDDEN")
    for action in ("close", "reopen"):
        path = f"{PERIODS}/FIN_FACT/2027-01/{action}"
        error(http.call("POST", path, json={"reason": "нет"}), 401, "AUTH_REQUIRED")
        error(http.call("POST", path, http.user_token, json={"reason": "нет"}), 403, "FORBIDDEN")

    assert period_status(http.engine, "FIN_FACT", JAN) == "OPEN"
    assert period_audit(http.engine) == []
    assert http.admin("GET", PERIODS).status_code == 200


def test_change_requires_csrf_header(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)
    http.client.cookies.set(COOKIE, http.admin_token)
    try:
        response = http.client.post(f"{PERIODS}/FIN_FACT/2027-01/close", json={"reason": "сверено"})
    finally:
        http.client.cookies.clear()

    error(response, 403, "CSRF_FAILED")
    assert period_status(http.engine, "FIN_FACT", JAN) == "OPEN"


# --- список ---------------------------------------------------------------------------------------


def test_list_contract_default_year_and_three_queries(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2)
    open_headcount_months(http, 1)
    with http.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", JAN, "CLOSED")
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        response = http.admin("GET", PERIODS)
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    # Проверка сессии + годы календаря + статусы месяцев года.
    assert len(statements) == 3, statements
    body = response.json()
    assert list(body) == [
        "year",
        "years",
        "fin_fact_ytd_through",
        "headcount_fact_ytd_through",
        "items",
    ]
    assert body["year"] == YEAR  # последний год с открытым или закрытым месяцем
    assert {2025, 2026, 2027} <= set(body["years"])
    assert body["fin_fact_ytd_through"] == "2027-01"
    assert body["headcount_fact_ytd_through"] is None
    assert [item["period"] for item in body["items"]] == [f"2027-{m:02d}" for m in range(1, 13)]

    jan = row(body, "2027-01")
    # Дата актуализации — свойство месяца, а не набора данных (D155).
    assert list(jan) == [
        "period",
        "year",
        "month",
        "actualization_date",
        "fin_fact",
        "headcount_fact",
    ]
    assert jan["actualization_date"] is None
    assert (jan["year"], jan["month"]) == (YEAR, 1)
    assert list(jan["fin_fact"]) == STATE_KEYS
    assert jan["fin_fact"]["status"] == "CLOSED"
    assert jan["fin_fact"]["can_close"] is False
    assert jan["fin_fact"]["close_block_reason"] == "ALREADY_CLOSED"
    assert jan["fin_fact"]["can_reopen"] is True
    assert jan["fin_fact"]["close_effect"] is None
    assert list(jan["fin_fact"]["reopen_effect"]) == EFFECT_KEYS
    assert jan["headcount_fact"]["status"] == "OPEN"
    assert jan["headcount_fact"]["can_close"] is True
    assert jan["headcount_fact"]["changed_by"] == http.workflow.actor.email

    feb = row(body, "2027-02")["fin_fact"]
    assert (feb["status"], feb["can_close"], feb["can_reopen"]) == ("OPEN", True, False)
    assert feb["reopen_block_reason"] == "ALREADY_OPEN"
    assert feb["reason"] == "Применена загрузка данных"

    mar = row(body, "2027-03")
    for state in (mar["fin_fact"], mar["headcount_fact"]):
        assert state["status"] == "NO_DATA"
        assert (state["close_block_reason"], state["reopen_block_reason"]) == ("NO_DATA", "NO_DATA")
        assert (state["changed_at"], state["close_effect"], state["reopen_effect"]) == (
            None,
            None,
            None,
        )


def test_list_year_outside_calendar_is_404(http: PeriodsHttp) -> None:
    error(http.admin("GET", PERIODS, params={"year": 2028}), 404, "YEAR_NOT_AVAILABLE")
    assert http.admin("GET", PERIODS, params={"year": 1999}).status_code == 422


# --- закрытие и переоткрытие ----------------------------------------------------------------------


def test_close_open_period_writes_status_log_and_audit(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)

    response = http.act("close", "2027-01", reason="  Январь сверен с бухгалтерией  ")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "dataset_type": "FIN_FACT",
        "period": "2027-01",
        "from_status": "OPEN",
        "to_status": "CLOSED",
        "changed": True,
    }
    assert period_status(http.engine, "FIN_FACT", JAN) == "CLOSED"
    admin_id = http.workflow.admin_id
    assert status_log(http.engine, "FIN_FACT", JAN)[-1] == (
        "OPEN",
        "CLOSED",
        "Январь сверен с бухгалтерией",
        admin_id,
    )
    assert period_audit(http.engine) == [
        (
            "PERIOD_CLOSED",
            "FIN_FACT:202701",
            admin_id,
            {
                "dataset_type": "FIN_FACT",
                "period_id": JAN,
                "reason": "Январь сверен с бухгалтерией",
            },
        )
    ]
    closed = row(http.list(), "2027-01")["fin_fact"]
    assert closed["reason"] == "Январь сверен с бухгалтерией"
    assert closed["changed_by"] == http.workflow.actor.email


def test_reopen_closed_period_writes_status_log_and_audit(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)
    assert http.act("close", "2027-01").status_code == 200

    response = http.act("reopen", "2027-01", reason="Нашли ошибку в данных")

    assert response.status_code == 200, response.text
    assert response.json()["from_status"] == "CLOSED"
    assert response.json()["to_status"] == "OPEN"
    assert period_status(http.engine, "FIN_FACT", JAN) == "OPEN"
    assert [entry[:3] for entry in status_log(http.engine, "FIN_FACT", JAN)] == [
        ("NO_DATA", "OPEN", "Применена загрузка данных"),
        ("OPEN", "CLOSED", "сверено"),
        ("CLOSED", "OPEN", "Нашли ошибку в данных"),
    ]
    assert [(action, entity) for action, entity, _, _ in period_audit(http.engine)] == [
        ("PERIOD_CLOSED", "FIN_FACT:202701"),
        ("PERIOD_REOPENED", "FIN_FACT:202701"),
    ]


def test_repeated_action_is_idempotent_without_log_or_audit(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)
    assert http.act("close", "2027-01").status_code == 200
    log_before = status_log(http.engine, "FIN_FACT", JAN)

    again = http.act("close", "2027-01")
    open_again = http.act("reopen", "2027-02")

    assert again.status_code == 200
    assert again.json()["changed"] is False
    assert (again.json()["from_status"], again.json()["to_status"]) == ("CLOSED", "CLOSED")
    error(open_again, 409, "PERIOD_STATUS_CONFLICT")  # февраль без данных
    assert status_log(http.engine, "FIN_FACT", JAN) == log_before
    assert len(period_audit(http.engine)) == 1


@pytest.mark.parametrize(
    "body",
    [{"reason": ""}, {"reason": "   "}, {"reason": "x" * 501}, {}, {"reason": "ok", "extra": 1}],
)
def test_reason_is_required_and_limited(http: PeriodsHttp, body: dict[str, Any]) -> None:
    open_fact_months(http, 1)

    response = http.admin("POST", f"{PERIODS}/FIN_FACT/2027-01/close", json=body)

    assert response.status_code == 422
    assert period_status(http.engine, "FIN_FACT", JAN) == "OPEN"
    assert period_audit(http.engine) == []


def test_reason_of_500_characters_is_accepted(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)

    assert http.act("close", "2027-01", reason="я" * 500).status_code == 200


@pytest.mark.parametrize("action", ["close", "reopen"])
def test_period_without_data_cannot_be_closed_or_reopened(http: PeriodsHttp, action: str) -> None:
    body = error(http.act(action, "2027-03"), 409, "PERIOD_STATUS_CONFLICT")

    assert body["message"] == "Period status does not allow this operation"
    assert period_status(http.engine, "FIN_FACT", MAR) == "NO_DATA"
    assert status_log(http.engine, "FIN_FACT", MAR) == []
    assert period_audit(http.engine) == []


def test_reopen_of_no_data_is_rejected_by_the_service_itself(http: PeriodsHttp) -> None:
    """Правило живёт в сервисе, общем с CLI, а не в API."""
    with pytest.raises(periods.PeriodTransitionError):
        http.workflow.imports.reopen_period("FIN_FACT", MAR, reason="по ошибке")

    assert period_status(http.engine, "FIN_FACT", MAR) == "NO_DATA"


def test_invalid_path_values(http: PeriodsHttp) -> None:
    for path in (
        f"{PERIODS}/FIN_PLAN/2027-01/close",
        f"{PERIODS}/LIMITS_INPUT/2027-01/close",
        f"{PERIODS}/FIN_FACT/2027-13/close",
        f"{PERIODS}/FIN_FACT/202701/close",
    ):
        assert http.admin("POST", path, json={"reason": "нет"}).status_code == 422, path

    error(http.act("close", "2028-01"), 404, "PERIOD_NOT_FOUND")
    assert period_audit(http.engine) == []


def test_fin_fact_and_headcount_fact_are_independent(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)
    open_headcount_months(http, 1)

    assert http.act("close", "2027-01", dataset="FIN_FACT").status_code == 200

    assert period_status(http.engine, "FIN_FACT", JAN) == "CLOSED"
    assert period_status(http.engine, "HEADCOUNT_FACT", JAN) == "OPEN"
    jan = row(http.list(), "2027-01")
    assert (jan["fin_fact"]["status"], jan["headcount_fact"]["status"]) == ("CLOSED", "OPEN")

    assert http.act("close", "2027-01", dataset="HEADCOUNT_FACT").status_code == 200
    assert http.act("reopen", "2027-01", dataset="FIN_FACT").status_code == 200
    assert period_status(http.engine, "FIN_FACT", JAN) == "OPEN"
    assert period_status(http.engine, "HEADCOUNT_FACT", JAN) == "CLOSED"


# --- итог с начала года (D46) ---------------------------------------------------------------------


def test_close_and_reopen_move_ytd_in_dashboard(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2)
    before = http.dashboard()
    assert before["meta"]["last_closed_period"] is None

    assert http.act("close", "2027-01").status_code == 200
    assert http.act("close", "2027-02").status_code == 200

    closed = http.dashboard()
    assert closed["meta"]["last_closed_period"] == "2027-02"
    assert closed["meta"]["fact_through_period"] == "2027-02"
    assert http.dashboard(month=2)["ytd"]["periods"] == ["2027-01", "2027-02"]
    assert http.list()["fin_fact_ytd_through"] == "2027-02"

    # Переоткрытый январь обрывает цепочку: закрытый февраль в итог больше не входит.
    assert http.act("reopen", "2027-01").status_code == 200

    reopened = http.dashboard()
    assert reopened["meta"]["last_closed_period"] is None
    assert http.dashboard(month=2)["ytd"]["periods"] == []
    assert period_status(http.engine, "FIN_FACT", FEB) == "CLOSED"
    assert http.list()["fin_fact_ytd_through"] is None


def test_effects_describe_the_d46_chain_before_the_action(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2, 3)
    assert http.act("close", "2027-01").status_code == 200
    assert http.act("close", "2027-02").status_code == 200

    body = http.list()
    feb_reopen = row(body, "2027-02")["fin_fact"]["reopen_effect"]
    jan_reopen = row(body, "2027-01")["fin_fact"]["reopen_effect"]
    mar_close = row(body, "2027-03")["fin_fact"]["close_effect"]

    assert mar_close == {
        "ytd_through_before": "2027-02",
        "ytd_through_after": "2027-03",
        "enters_ytd": True,
        "blocking_period": None,
        "leaves_ytd": [],
    }
    assert feb_reopen["ytd_through_after"] == "2027-01"
    assert feb_reopen["leaves_ytd"] == ["2027-02"]
    assert jan_reopen["ytd_through_after"] is None
    assert jan_reopen["leaves_ytd"] == ["2027-01", "2027-02"]


def test_closing_after_an_open_month_is_allowed_but_does_not_enter_ytd(http: PeriodsHttp) -> None:
    """Бизнес-правила порядка закрытия нет: сервис разрешает, экран предупреждает."""
    open_fact_months(http, 1, 2)
    effect = row(http.list(), "2027-02")["fin_fact"]["close_effect"]
    assert effect["enters_ytd"] is False
    assert effect["blocking_period"] == "2027-01"
    assert effect["ytd_through_after"] is None

    assert http.act("close", "2027-02").status_code == 200

    assert period_status(http.engine, "FIN_FACT", FEB) == "CLOSED"
    assert http.dashboard()["meta"]["last_closed_period"] is None
    assert row(http.list(), "2027-01")["fin_fact"]["close_effect"]["ytd_through_after"] == "2027-02"


def test_headcount_close_and_reopen_move_average_periods(http: PeriodsHttp) -> None:
    open_headcount_months(http, 1, 2)
    assert http.dashboard()["headcount"]["average_periods"] == []

    assert http.act("close", "2027-01", dataset="HEADCOUNT_FACT").status_code == 200
    assert http.dashboard()["headcount"]["average_periods"] == ["2027-01"]
    assert http.list()["headcount_fact_ytd_through"] == "2027-01"

    assert http.act("reopen", "2027-01", dataset="HEADCOUNT_FACT").status_code == 200
    assert http.dashboard()["headcount"]["average_periods"] == []


# --- ручная простановка даты актуализации (D154) ------------------------------------------------

ACTUALIZATION = f"{PERIODS}/actualization-date"
ON_29 = "2027-09-29"
ON_30 = "2027-09-30"


def set_date(
    http: PeriodsHttp,
    periods_selected: list[str],
    value: str = ON_29,
    token: str | None = None,
) -> Response:
    return http.call(
        "POST",
        ACTUALIZATION,
        token if token is not None else http.admin_token,
        json={"periods": periods_selected, "actualization_date": value},
    )


def stored_dates(engine: Engine) -> dict[int, Any]:
    with engine.connect() as connection:
        return {
            row.period_id: row.actualization_date
            for row in connection.execute(
                text("SELECT period_id, actualization_date FROM period_actualization")
            )
        }


def business_snapshot(engine: Engine) -> dict[str, Any]:
    """Всё, что действие не должно трогать: строки, версии, журнал, статусы."""
    with engine.connect() as connection:
        return {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in (
                "fact_finance",
                "fact_headcount",
                "import_batch",
                "dataset_version_active",
                "dataset_version_log",
            )
        } | {
            "statuses": sorted(
                (row.dataset_type, row.period_id, row.status)
                for row in connection.execute(
                    text("SELECT dataset_type, period_id, status FROM period_data_status")
                )
            ),
            "versions": sorted(
                (row.batch_id, row.version_no)
                for row in connection.execute(text("SELECT batch_id, version_no FROM import_batch"))
            ),
        }


def test_one_month_gets_the_date_and_nothing_else_changes(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2)
    before = business_snapshot(http.engine)

    response = set_date(http, [f"{YEAR}-01"])

    assert response.status_code == 200, response.text
    assert response.json() == {
        "selected_periods": [f"{YEAR}-01"],
        "previous_dates": {f"{YEAR}-01": None},
        "new_date": ON_29,
        "changed": True,
    }
    assert stored_dates(http.engine)[JAN] == date(YEAR, 9, 29)
    # Февраль не выбирали: его дата не появилась.
    assert stored_dates(http.engine).get(FEB) is None
    assert business_snapshot(http.engine) == before


def test_several_months_are_updated_together(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2, 3)

    response = set_date(http, [f"{YEAR}-01", f"{YEAR}-02", f"{YEAR}-03"])

    assert response.status_code == 200, response.text
    stored = stored_dates(http.engine)
    assert [stored[JAN], stored[FEB], stored[MAR]] == [date(YEAR, 9, 29)] * 3


def test_closed_period_is_allowed_and_stays_closed(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2)
    assert http.act("close", f"{YEAR}-01").status_code == 200
    assert period_status(http.engine, "FIN_FACT", JAN) == "CLOSED"

    response = set_date(http, [f"{YEAR}-01", f"{YEAR}-02"])

    assert response.status_code == 200, response.text
    assert stored_dates(http.engine)[JAN] == date(YEAR, 9, 29)
    # Отметка — не изменение данных: закрытый месяц остаётся закрытым.
    assert period_status(http.engine, "FIN_FACT", JAN) == "CLOSED"
    assert period_status(http.engine, "FIN_FACT", FEB) == "OPEN"


def test_repeated_date_changes_nothing_and_writes_no_audit(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)
    assert set_date(http, [f"{YEAR}-01"]).status_code == 200
    audit_before = period_audit_dates(http.engine)

    repeat = set_date(http, [f"{YEAR}-01"])

    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["changed"] is False
    assert repeat.json()["previous_dates"] == {f"{YEAR}-01": ON_29}
    assert period_audit_dates(http.engine) == audit_before


def test_new_date_replaces_the_previous_one(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)
    set_date(http, [f"{YEAR}-01"])

    response = set_date(http, [f"{YEAR}-01"], value=ON_30)

    assert response.json()["previous_dates"] == {f"{YEAR}-01": ON_29}
    assert response.json()["changed"] is True
    assert stored_dates(http.engine)[JAN] == date(YEAR, 9, 30)


def test_audit_records_the_manual_source(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2)

    set_date(http, [f"{YEAR}-01", f"{YEAR}-02"])

    payload = period_audit_dates(http.engine)[-1]
    assert payload["source"] == "MANUAL_ADMIN"
    # Набор данных в событии не нужен: дата относится к месяцу целиком (D155).
    assert "dataset_type" not in payload
    assert sorted(payload["periods"]) == [JAN, FEB]
    assert payload["new_date"] == ON_29
    assert payload["previous_dates"] == {str(JAN): None, str(FEB): None}


def test_month_without_data_rejects_the_whole_request(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)

    # Март данных не видел: актуализировать в нём нечего.
    response = set_date(http, [f"{YEAR}-01", f"{YEAR}-03"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PERIOD_STATUS_CONFLICT"
    # Частичного успеха нет: январь тоже не изменился.
    assert stored_dates(http.engine).get(JAN) is None


def test_unknown_month_and_bad_body_are_rejected(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)

    assert set_date(http, [f"{YEAR}-01", "2099-01"]).status_code == 404
    assert set_date(http, [f"{YEAR}-01"], value="не дата").status_code == 422
    assert set_date(http, []).status_code == 422
    # Набор данных больше не выбирается: лишнее поле — ошибка контракта.
    assert (
        http.admin(
            "POST",
            ACTUALIZATION,
            json={
                "dataset_type": "FIN_FACT",
                "periods": [f"{YEAR}-01"],
                "actualization_date": ON_29,
            },
        ).status_code
        == 422
    )
    assert stored_dates(http.engine).get(JAN) is None


def test_one_date_covers_both_fact_datasets(http: PeriodsHttp) -> None:
    """У месяца одна дата на весь BI: численность отдельной даты не имеет (D155)."""
    open_fact_months(http, 1)
    open_headcount_months(http, 1)

    assert set_date(http, [f"{YEAR}-01"], value=ON_30).status_code == 200

    assert stored_dates(http.engine)[JAN] == date(YEAR, 9, 30)
    assert http.dashboard(month=1)["meta"]["actualization"] == {
        "status": "COMPLETE",
        "effective_date": ON_30,
        "missing_periods": [],
    }


def test_date_is_visible_in_the_period_list(http: PeriodsHttp) -> None:
    open_fact_months(http, 1, 2)
    set_date(http, [f"{YEAR}-01"])

    items = {item["period"]: item for item in http.list()["items"]}

    assert items[f"{YEAR}-01"]["actualization_date"] == ON_29
    assert items[f"{YEAR}-02"]["actualization_date"] is None


def test_only_admin_can_set_the_date(http: PeriodsHttp) -> None:
    open_fact_months(http, 1)

    assert set_date(http, [f"{YEAR}-01"], token=http.user_token).status_code == 403
    assert http.call("POST", ACTUALIZATION, None, json={}).status_code == 401
    assert stored_dates(http.engine).get(JAN) is None
