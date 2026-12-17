"""Идентификатор запроса в ответах и журнале backend (этап 13B, D100).

Через production Nginx заголовок ставит сам Nginx; здесь проверяется поведение backend:
входящий корректный идентификатор используется, посторонний — заменяется, а ответ всегда
содержит `X-Request-ID` — в том числе на ошибках.
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core.logging import JsonFormatter
from app.main import app

client = TestClient(app)
NGINX_STYLE_ID = "0123456789abcdef0123456789abcdef"


def test_response_contains_generated_request_id() -> None:
    response = client.get("/api/health")

    request_id = response.headers["x-request-id"]
    assert len(request_id) == 32
    assert request_id != client.get("/api/health").headers["x-request-id"]


def test_incoming_identifier_is_used() -> None:
    response = client.get("/api/health", headers={"X-Request-ID": NGINX_STYLE_ID})

    assert response.headers["x-request-id"] == NGINX_STYLE_ID


@pytest.mark.parametrize("value", ["attacker value", "x" * 200, "id\r\ninjected: 1"])
def test_unsafe_incoming_identifier_is_replaced(value: str) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": value})

    assert response.headers["x-request-id"] != value
    assert len(response.headers["x-request-id"]) == 32


def test_error_responses_also_carry_request_id() -> None:
    not_found = client.get("/api/v1/nothing-here")
    unauthorized = client.get("/api/v1/auth/me")
    csrf_failed = client.post("/api/v1/auth/request-code", json={"email": "user@example.test"})

    assert not_found.status_code == 404
    assert unauthorized.status_code == 401
    assert csrf_failed.status_code == 403
    for response in (not_found, unauthorized, csrf_failed):
        assert len(response.headers["x-request-id"]) == 32


def test_request_log_line_has_request_id_and_no_query(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="app.request"):
        response = client.get(
            "/api/health", params={"secret": "value"}, headers={"X-Request-ID": NGINX_STYLE_ID}
        )

    record = next(record for record in caplog.records if record.name == "app.request")
    payload = json.loads(JsonFormatter().format(record))

    assert response.status_code == 200
    assert payload["request_id"] == NGINX_STYLE_ID
    assert payload["event"] == "http_request"
    assert payload["method"] == "GET"
    assert payload["path"] == "/api/health"
    assert payload["status"] == 200
    assert isinstance(payload["duration_ms"], float)
    assert "secret" not in json.dumps(payload)
