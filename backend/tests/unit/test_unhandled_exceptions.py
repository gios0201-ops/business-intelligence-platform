# Modified for the Nova BI demo edition. See NOTICE.
"""Необработанное исключение: запись журнала с request_id и ответ 500 без подробностей.

Приложение собирается здесь из тех же частей, что и основное (middleware, обработчики ошибок),
но с маршрутами, которые гарантированно падают.
"""

import logging

import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.testclient import TestClient

from app.api.middleware import RequestContextMiddleware
from app.api.v1.errors import internal_error_response, register_error_handlers
from tests.observability_helpers import events, json_lines, sample

NGINX_STYLE_ID = "0123456789abcdef0123456789abcdef"
LEAK = "LEAK-MARKER: SELECT password FROM app_user; postgresql://user:secret@db/bi"
INTERNAL_ERROR = {"error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}}


def _fail_in_background() -> None:
    raise RuntimeError(LEAK)


def build_app() -> FastAPI:
    application = FastAPI()
    application.add_middleware(
        RequestContextMiddleware, internal_error_response=internal_error_response
    )
    register_error_handlers(application)

    @application.get("/boom/{item_id}")
    def boom(item_id: int) -> None:
        raise RuntimeError(f"{LEAK} item={item_id}")

    @application.get("/after-response")
    def after_response(background_tasks: BackgroundTasks) -> dict[str, str]:
        background_tasks.add_task(_fail_in_background)
        return {"status": "accepted"}

    return application


@pytest.fixture
def client() -> TestClient:
    # raise_server_exceptions по умолчанию включён: исключение, ушедшее за middleware, упало бы
    # в тест. Ответ вместо исключения доказывает, что до Starlette и uvicorn оно не доходит.
    return TestClient(build_app())


def test_unhandled_exception_returns_500_with_request_id_and_no_details(
    client: TestClient,
) -> None:
    response = client.get("/boom/7", headers={"X-Request-ID": NGINX_STYLE_ID})

    assert response.status_code == 500
    assert response.json() == INTERNAL_ERROR
    assert response.headers["x-request-id"] == NGINX_STYLE_ID
    assert response.headers["cache-control"] == "no-store"
    for fragment in ("LEAK-MARKER", "SELECT", "secret", "Traceback", "RuntimeError"):
        assert fragment not in response.text


def test_unhandled_exception_is_logged_once_with_request_context(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    client.get("/boom/7", headers={"X-Request-ID": NGINX_STYLE_ID})

    [failure] = events(caplog.records, "unhandled_exception")
    assert failure["request_id"] == NGINX_STYLE_ID
    assert failure["level"] == "ERROR"
    assert (failure["method"], failure["path"]) == ("GET", "/boom/7")
    assert failure["error_type"] == "RuntimeError"
    assert "LEAK-MARKER" in failure["traceback"]
    [request] = events(caplog.records, "http_request")
    assert (request["request_id"], request["status"], request["level"]) == (
        NGINX_STYLE_ID,
        500,
        "ERROR",
    )
    # Трассировка ровно одна: повторной записи без идентификатора нет.
    assert sum("traceback" in line for line in json_lines(caplog.records)) == 1


def test_generated_request_id_links_response_and_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.ERROR)

    response = client.get("/boom/8")

    [failure] = events(caplog.records, "unhandled_exception")
    assert len(response.headers["x-request-id"]) == 32
    assert failure["request_id"] == response.headers["x-request-id"]


def test_failure_after_response_keeps_response_and_is_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    response = client.get("/after-response", headers={"X-Request-ID": NGINX_STYLE_ID})

    assert response.status_code == 200
    assert response.json() == {"status": "accepted"}
    [failure] = events(caplog.records, "unhandled_exception")
    assert failure["request_id"] == NGINX_STYLE_ID
    assert failure["path"] == "/after-response"
    [request] = events(caplog.records, "http_request")
    assert request["status"] == 200


def test_unhandled_exception_is_counted_as_server_error(client: TestClient) -> None:
    labels = {"method": "GET", "route": "/boom/{item_id}", "status_class": "5xx"}
    before = sample("nova_bi_http_requests_total", **labels)

    client.get("/boom/9")

    assert sample("nova_bi_http_requests_total", **labels) == before + 1
