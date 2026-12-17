# Modified for the Nova BI demo edition. See NOTICE.
"""CSRF-защита изменяющих запросов API v1 (D71, D72)."""

import logging
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine

from app.api.v1.security import get_auth_service, get_otp_sender
from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.services.auth.service import AuthService
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    TEST_ORIGIN,
    TEST_OTP_SECRET,
    FakeClock,
    RecordingSender,
    auth_settings,
    create_session,
    create_user,
    email,
)

CSRF_FAILED = {"error": {"code": "CSRF_FAILED", "message": "Request origin validation failed"}}
REQUEST_CODE = "/api/v1/auth/request-code"
ADMIN_USERS = "/api/v1/admin/users"
ADMIN_IMPORTS = "/api/v1/admin/imports"
ADMIN_PLANS = "/api/v1/admin/plan-versions"
UNTRUSTED = "http://evil.example.test"
SECOND_TRUSTED = "http://127.0.0.1:8080"


@pytest.fixture
def client(auth_db: Engine, clock: FakeClock) -> Iterator[TestClient]:
    settings = auth_settings(app_trusted_origins=f"{TEST_ORIGIN},{SECOND_TRUSTED}")
    service = AuthService(auth_db, settings, clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode())
    overrides: dict[Any, Any] = {
        get_engine: lambda: auth_db,
        get_settings: lambda: settings,
        get_auth_service: lambda: service,
        get_otp_sender: lambda: RecordingSender(),
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


def post_code(client: TestClient, headers: dict[str, str]) -> Response:
    return client.post(REQUEST_CODE, json={"email": email("nobody")}, headers=headers)


def assert_csrf_failed(response: Response) -> None:
    assert response.status_code == 403
    assert response.json() == CSRF_FAILED
    assert response.headers["cache-control"] == "no-store"
    for origin in (TEST_ORIGIN, SECOND_TRUSTED, "testserver", "127.0.0.1"):
        assert origin not in response.text
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no-origin-no-header"),
        pytest.param({"X-CSRF-Protection": "1"}, id="no-origin"),
        pytest.param({"Origin": UNTRUSTED, "X-CSRF-Protection": "1"}, id="wrong-origin"),
        pytest.param({"Origin": "null", "X-CSRF-Protection": "1"}, id="null-origin"),
        pytest.param(
            {"Origin": f"{TEST_ORIGIN}/", "X-CSRF-Protection": "1"}, id="origin-with-path"
        ),
        pytest.param(
            {"Origin": "http://testserver.evil.test", "X-CSRF-Protection": "1"}, id="suffix"
        ),
        pytest.param({"Origin": "https://testserver", "X-CSRF-Protection": "1"}, id="other-scheme"),
        pytest.param(
            {"Origin": "http://testserver:8080", "X-CSRF-Protection": "1"}, id="other-port"
        ),
        pytest.param({"Origin": TEST_ORIGIN}, id="no-custom-header"),
        pytest.param({"Origin": TEST_ORIGIN, "X-CSRF-Protection": "true"}, id="wrong-header-value"),
        pytest.param(
            {**CSRF_HEADERS, "Sec-Fetch-Site": "cross-site"}, id="cross-site-fetch-metadata"
        ),
        pytest.param(
            {"Origin": UNTRUSTED, "X-CSRF-Protection": "1", "Sec-Fetch-Site": "same-origin"},
            id="same-origin-claim-with-wrong-origin",
        ),
    ],
)
def test_unsafe_request_without_trusted_origin_and_header_is_rejected(
    client: TestClient, headers: dict[str, str]
) -> None:
    assert_csrf_failed(post_code(client, headers))


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param(CSRF_HEADERS, id="trusted-origin"),
        pytest.param({"Origin": "HTTP://TESTSERVER:80", "X-CSRF-Protection": "1"}, id="normalized"),
        pytest.param({"Origin": SECOND_TRUSTED, "X-CSRF-Protection": "1"}, id="second-origin"),
        pytest.param({**CSRF_HEADERS, "Sec-Fetch-Site": "same-origin"}, id="same-origin"),
        pytest.param({**CSRF_HEADERS, "Sec-Fetch-Site": "same-site"}, id="same-site"),
    ],
)
def test_trusted_origin_with_header_reaches_the_endpoint(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = post_code(client, headers)

    assert response.status_code == 202
    assert response.json() == {"status": "accepted"}


def test_csrf_is_checked_before_body_validation_and_authentication(client: TestClient) -> None:
    # Без CSRF — 403, а не 422 за неверное тело и не 401 за отсутствие сессии.
    assert_csrf_failed(client.post(REQUEST_CODE, json={"email": "not-an-email"}))
    assert_csrf_failed(client.post(ADMIN_USERS, json={}))
    # С CSRF проверки идут дальше обычным порядком.
    assert client.post(REQUEST_CODE, json={"email": "x"}, headers=CSRF_HEADERS).status_code == 422
    assert client.post(ADMIN_USERS, json={}, headers=CSRF_HEADERS).status_code == 401


def test_every_state_changing_operation_requires_csrf(client: TestClient, auth_db: Engine) -> None:
    """Все изменяющие операции из OpenAPI, включая вход, выход и Admin API."""
    admin = create_user(auth_db, email("csrf-admin"), roles=("ADMIN",))
    client.cookies.set("nova_bi_session", create_session(auth_db, admin))
    schema = client.get("/api/openapi.json").json()
    operations = [
        (
            method.upper(),
            path.replace("{user_id}", str(admin))
            .replace("{batch_id}", "1")
            .replace("{plan_version_id}", "1"),
        )
        for path, items in schema["paths"].items()
        for method in items
        if method in {"post", "put", "patch", "delete"}
    ]

    assert {path for _, path in operations} >= {
        "/api/v1/auth/request-code",
        "/api/v1/auth/verify-code",
        "/api/v1/auth/logout",
        ADMIN_USERS,
        f"{ADMIN_USERS}/{admin}",
        ADMIN_IMPORTS,
        f"{ADMIN_IMPORTS}/1/apply",
        f"{ADMIN_IMPORTS}/1/rollback",
        f"{ADMIN_PLANS}/1/activate",
    }
    for method, path in operations:
        response = client.request(method, path, json={"full_name": "x"})
        assert_csrf_failed(response)
        response = client.request(
            method, path, json={}, headers={"Origin": UNTRUSTED, "X-CSRF-Protection": "1"}
        )
        assert_csrf_failed(response)


def test_logout_without_csrf_does_not_revoke_session(client: TestClient, auth_db: Engine) -> None:
    user = create_user(auth_db, email("csrf-user"))
    token = create_session(auth_db, user)
    client.cookies.set("nova_bi_session", token)

    assert_csrf_failed(client.post("/api/v1/auth/logout", headers={"Origin": UNTRUSTED}))
    assert client.get("/api/v1/auth/me").status_code == 200

    assert client.post("/api/v1/auth/logout", headers=CSRF_HEADERS).status_code == 204
    client.cookies.set("nova_bi_session", token)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_safe_methods_do_not_require_csrf(client: TestClient, auth_db: Engine) -> None:
    admin = create_user(auth_db, email("reader-admin"), roles=("ADMIN",))
    client.cookies.set("nova_bi_session", create_session(auth_db, admin))

    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.get(ADMIN_USERS, headers={"Origin": UNTRUSTED}).status_code == 200
    assert client.head("/api/health").status_code in {200, 405}


def test_cross_origin_preflight_is_not_allowed(client: TestClient) -> None:
    response = client.options(
        ADMIN_USERS,
        headers={
            "Origin": UNTRUSTED,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-protection",
        },
    )

    assert response.status_code in {400, 403, 405}
    assert not [name for name in response.headers if name.lower().startswith("access-control-")]


def test_failure_reason_is_logged_without_trusted_list(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="app.api.v1.csrf")

    post_code(client, {"Origin": UNTRUSTED, "X-CSRF-Protection": "1"})
    post_code(client, {"Origin": TEST_ORIGIN})

    messages = [record.getMessage() for record in caplog.records]
    assert any("untrusted Origin" in message for message in messages)
    assert any("missing X-CSRF-Protection header" in message for message in messages)
    assert not any(SECOND_TRUSTED in message for message in messages)


INTERNAL_ORIGIN = "http://192.0.2.236"


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        (INTERNAL_ORIGIN, 202),
        (f"{INTERNAL_ORIGIN}:80", 202),
        (f"{INTERNAL_ORIGIN}:8080", 403),
        ("https://192.0.2.236", 403),
        ("http://192.0.2.237", 403),
        ("http://127.0.0.1", 403),
    ],
)
def test_direct_http_topology_trusts_exact_internal_origin(
    auth_db: Engine, clock: FakeClock, origin: str, status: int
) -> None:
    """Внутренний HTTP-режим (D109): доверен ровно `http://192.0.2.236`."""
    settings = auth_settings(
        app_env="production",
        deployment_topology="direct-http",
        auth_cookie_secure=False,
        auth_mail_provider="smtp",
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_from="nova-bi@example.test",
        app_trusted_origins=INTERNAL_ORIGIN,
    )
    service = AuthService(auth_db, settings, clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode())
    overrides: dict[Any, Any] = {
        get_engine: lambda: auth_db,
        get_settings: lambda: settings,
        get_auth_service: lambda: service,
        get_otp_sender: lambda: RecordingSender(),
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            response = post_code(test_client, {"Origin": origin, "X-CSRF-Protection": "1"})
            without_header = post_code(test_client, {"Origin": INTERNAL_ORIGIN})
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)

    assert response.status_code == status
    assert without_header.status_code == 403


def test_empty_trusted_origins_reject_every_unsafe_request(auth_db: Engine) -> None:
    settings = auth_settings(app_trusted_origins="")
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            assert_csrf_failed(post_code(test_client, CSRF_HEADERS))
    finally:
        app.dependency_overrides.pop(get_settings, None)


# --- внешняя точка входа перед direct-http (D164) -------------------------------------------

EXTERNAL_ORIGIN = "https://bi.nova.test"


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        # 202: запрос кода принят — это и значит «дошло до auth flow».
        pytest.param(EXTERNAL_ORIGIN, 202, id="external-https"),
        pytest.param(INTERNAL_ORIGIN, 202, id="internal-http"),
        pytest.param("https://bi.nova.test.evil.test", 403, id="suffix-lookalike"),
        pytest.param("https://evil.test", 403, id="unknown"),
        pytest.param("http://bi.nova.test", 403, id="same-host-other-scheme"),
    ],
)
def test_external_https_origin_reaches_the_auth_flow(
    auth_db: Engine, clock: FakeClock, origin: str, status: int
) -> None:
    """Внешний домен доверен наравне с внутренним адресом, чужой — нет (D164).

    Запрос кода уходил в 403 на проверке CSRF и до отправки письма не доходил: внешнего
    origin не было в списке доверенных.
    """
    settings = auth_settings(
        app_env="production",
        deployment_topology="direct-http",
        auth_cookie_secure=False,
        auth_mail_provider="smtp",
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_from="nova-bi@example.test",
        app_trusted_origins=f"{INTERNAL_ORIGIN},{EXTERNAL_ORIGIN}",
    )
    service = AuthService(auth_db, settings, clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode())
    overrides: dict[Any, Any] = {
        get_engine: lambda: auth_db,
        get_settings: lambda: settings,
        get_auth_service: lambda: service,
        get_otp_sender: lambda: RecordingSender(),
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            response = post_code(test_client, {"Origin": origin, "X-CSRF-Protection": "1"})
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)

    assert response.status_code == status
    # 202 — запрос кода принят: проверка CSRF пройдена и дальше работает обычный поток
    # входа. Письма здесь нет намеренно: адрес неизвестен, и система не выдаёт, есть ли
    # такой пользователь. 403 — отказ именно на CSRF.
    if status == 403:
        assert response.json() == CSRF_FAILED
    else:
        assert response.json() != CSRF_FAILED


def test_external_origin_still_needs_the_csrf_header(auth_db: Engine, clock: FakeClock) -> None:
    """Доверие к домену не отменяет второй половины проверки (D30)."""
    settings = auth_settings(
        app_env="production",
        deployment_topology="direct-http",
        auth_cookie_secure=False,
        auth_mail_provider="smtp",
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_from="nova-bi@example.test",
        app_trusted_origins=f"{INTERNAL_ORIGIN},{EXTERNAL_ORIGIN}",
    )
    service = AuthService(auth_db, settings, clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode())
    overrides: dict[Any, Any] = {
        get_engine: lambda: auth_db,
        get_settings: lambda: settings,
        get_auth_service: lambda: service,
        get_otp_sender: lambda: RecordingSender(),
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            response = post_code(test_client, {"Origin": EXTERNAL_ORIGIN})
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)

    assert response.status_code == 403
