# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `/api/v1/auth/*` и защита Dashboard (этап 8).

Сервис входа настоящий, с управляемым временем; письма перехватывает `RecordingSender`.
Адреса — только в тестовых доменах.
"""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from app.api.v1.security import get_auth_service, get_mail_circuit, get_otp_sender
from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.main import app
from app.services.auth.mail_health import MailCircuit
from app.services.auth.service import AuthService
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    FORBIDDEN_DOMAIN,
    TEST_OTP_SECRET,
    FakeClock,
    RecordingSender,
    auth_settings,
    create_session,
    create_user,
    email,
    set_user_active,
)
from tests.integration.synthetic_year import SyntheticYear

REQUEST_CODE = "/api/v1/auth/request-code"
VERIFY_CODE = "/api/v1/auth/verify-code"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
DASHBOARD = "/api/v1/dashboard"
ALICE = email("alice")
COOKIE = "nova_bi_session"

AUTH_REQUIRED = {"error": {"code": "AUTH_REQUIRED", "message": "Authentication required"}}
FORBIDDEN = {"error": {"code": "FORBIDDEN", "message": "Access denied"}}
INVALID_CODE = {
    "error": {
        "code": "INVALID_OR_EXPIRED_CODE",
        "message": "Invalid or expired verification code",
    }
}


@dataclass
class AuthHttp:
    client: TestClient
    clock: FakeClock
    sender: RecordingSender
    engine: Engine

    def use_settings(self, settings: Settings) -> None:
        app.dependency_overrides[get_settings] = lambda: settings

    def call(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        cookie: str = COOKIE,
        **kwargs: Any,
    ) -> Response:
        """Запрос ровно с той cookie, что передана: ответные cookie клиент не накапливает.

        Изменяющие запросы идут, как из браузера приложения: с доверенным Origin и заголовком
        CSRF (D71). Проверки самой защиты — в test_api_csrf.py.
        """
        self.client.cookies.clear()
        if token is not None:
            self.client.cookies.set(cookie, token)
        if method != "GET":
            kwargs["headers"] = {**CSRF_HEADERS, **kwargs.get("headers", {})}
        try:
            return self.client.request(method, path, **kwargs)
        finally:
            self.client.cookies.clear()

    def get(self, path: str, token: str | None = None, **kwargs: Any) -> Response:
        return self.call("GET", path, token=token, **kwargs)

    def post(self, path: str, token: str | None = None, **kwargs: Any) -> Response:
        return self.call("POST", path, token=token, **kwargs)

    def request_code(self, address: str) -> Response:
        return self.post(REQUEST_CODE, json={"email": address})

    def verify(self, address: str, code: object) -> Response:
        return self.post(VERIFY_CODE, json={"email": address, "code": code})

    def login(self, address: str = ALICE) -> Response:
        assert self.request_code(address).status_code == 202
        response = self.verify(address, self.sender.last_code)
        assert response.status_code == 200, response.text
        return response


@pytest.fixture
def http(auth_db: Engine, clock: FakeClock) -> Iterator[AuthHttp]:
    settings = auth_settings()
    sender = RecordingSender()
    service = AuthService(auth_db, settings, clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode())
    overrides: dict[Any, Any] = {
        get_engine: lambda: auth_db,
        get_settings: lambda: settings,
        get_auth_service: lambda: service,
        get_otp_sender: lambda: sender,
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield AuthHttp(client=client, clock=clock, sender=sender, engine=auth_db)
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


@pytest.fixture
def alice(auth_db: Engine) -> int:
    return create_user(auth_db, ALICE, roles=("USER",), full_name="Alice Example")


def set_cookie_header(response: Response) -> str:
    [header] = response.headers.get_list("set-cookie")
    return header


def cookie_attributes(header: str) -> tuple[str, dict[str, str]]:
    first, *rest = header.split("; ")
    attributes: dict[str, str] = {}
    for item in rest:
        name, _, value = item.partition("=")
        attributes[name.lower()] = value
    return first, attributes


def token_from(response: Response) -> str:
    first, _ = cookie_attributes(set_cookie_header(response))
    name, _, value = first.partition("=")
    assert name == COOKIE
    return value


def assert_error(response: Response, status: int, body: dict[str, Any]) -> None:
    assert response.status_code == status
    assert response.json() == body
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


# --- request-code ------------------------------------------------------------------------


def test_request_code_accepts_and_sends_code_after_response(http: AuthHttp, alice: int) -> None:
    response = http.request_code(ALICE)

    assert response.status_code == 202
    assert response.content == b'{"status":"accepted"}'
    assert response.headers["cache-control"] == "no-store"
    [(address, code, expires_in)] = http.sender.sent
    assert (address, expires_in) == (ALICE, timedelta(minutes=10))
    assert code.isdigit() and len(code) == 6
    assert code not in response.text


def test_global_outage_does_not_create_otp_or_use_cooldown(
    http: AuthHttp, alice: int, tmp_path: Path
) -> None:
    create_user(http.engine, email("inactive"), active=False)
    create_user(http.engine, email("outsider", FORBIDDEN_DOMAIN))
    circuit = MailCircuit(tmp_path / "state.json")
    circuit.failure()
    app.dependency_overrides[get_mail_circuit] = lambda: circuit
    try:
        for address in [
            ALICE,
            email("unknown"),
            email("inactive"),
            email("outsider", FORBIDDEN_DOMAIN),
        ]:
            response = http.request_code(address)
            assert_error(
                response,
                503,
                {
                    "error": {
                        "code": "MAIL_UNAVAILABLE",
                        "message": "Mail service temporarily unavailable",
                    }
                },
            )
        with http.engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM auth_otp")).scalar_one() == 0
            assert (
                connection.execute(
                    text("SELECT count(*) FROM audit_log WHERE action = 'OTP_REQUESTED'")
                ).scalar_one()
                == 0
            )
        assert http.sender.sent == []
        circuit.recover(lambda: None, circuit.generation())
        # Same clock, immediately after recovery: no outage request consumed a limit.
        assert http.request_code(ALICE).status_code == 202
        assert len(http.sender.sent) == 1
    finally:
        app.dependency_overrides.pop(get_mail_circuit, None)


def test_request_code_responses_do_not_reveal_account_state(http: AuthHttp, alice: int) -> None:
    create_user(http.engine, email("inactive"), active=False)
    create_user(http.engine, email("outsider", FORBIDDEN_DOMAIN))
    create_user(http.engine, email("busy"))
    for _ in range(5):
        assert http.request_code(email("busy")).status_code == 202
        http.clock.advance(seconds=61)

    reference = http.request_code(ALICE)
    sent_before = len(http.sender.sent)
    responses = {
        "unknown": http.request_code(email("nobody")),
        "inactive": http.request_code(email("inactive")),
        "forbidden_domain": http.request_code(email("outsider", FORBIDDEN_DOMAIN)),
        "cooldown": http.request_code(ALICE),
        "hourly_limit": http.request_code(email("busy")),
    }

    # X-Request-ID у каждого ответа свой по построению (этап 13B) и о состоянии учётной записи
    # ничего не сообщает: сравниваются остальные заголовки.
    def comparable(headers: Any) -> dict[str, str]:
        return {name: value for name, value in dict(headers).items() if name != "x-request-id"}

    assert reference.status_code == 202
    for case, response in responses.items():
        assert response.status_code == reference.status_code, case
        assert response.content == reference.content, case
        assert comparable(response.headers) == comparable(reference.headers), case
        assert len(response.headers["x-request-id"]) == 32, case
        assert "retry-after" not in response.headers, case
    assert len(http.sender.sent) == sent_before, "ни одного письма в этих случаях"


def test_request_code_normalizes_email(http: AuthHttp, alice: int) -> None:
    response = http.request_code("  ALICE@Example.TEST ")

    assert response.status_code == 202
    assert http.sender.sent[0][0] == ALICE


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"email": ""},
        {"email": "not-an-email"},
        {"email": 42},
        {"email": ALICE, "role": "ADMIN"},
        {"email": "a" * 400 + "@example.test"},
    ],
)
def test_request_code_validation_is_standard_422(
    http: AuthHttp, alice: int, payload: dict[str, Any]
) -> None:
    response = http.post(REQUEST_CODE, json=payload)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    assert http.sender.sent == []


def test_delivery_failure_does_not_change_response(http: AuthHttp, alice: int) -> None:
    class BrokenSender:
        def send_code(self, *args: Any) -> None:
            raise ConnectionError("smtp down")

    app.dependency_overrides[get_otp_sender] = lambda: BrokenSender()

    response = http.request_code(ALICE)

    assert response.status_code == 202
    assert response.json() == {"status": "accepted"}


# --- verify-code ---------------------------------------------------------------------------


def test_verify_code_opens_session_in_http_only_cookie(http: AuthHttp, alice: int) -> None:
    http.request_code(ALICE)
    code = http.sender.last_code

    response = http.verify(" Alice@Example.Test", code)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    expires_at = http.clock.now + timedelta(days=3)
    assert response.json() == {
        "user": {"email": ALICE, "full_name": "Alice Example", "roles": ["USER"]},
        "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
    }
    first, attributes = cookie_attributes(set_cookie_header(response))
    token = first.removeprefix(f"{COOKIE}=")
    assert len(token) == 43
    assert attributes.keys() == {"expires", "httponly", "max-age", "path", "samesite"}
    assert (attributes["max-age"], attributes["path"], attributes["samesite"]) == (
        "259200",
        "/",
        "lax",
    )
    assert "domain" not in attributes and "secure" not in attributes
    assert token not in response.text
    with http.engine.connect() as connection:
        stored = connection.execute(text("SELECT token_hash FROM user_session")).scalar_one()
    assert stored == hashlib.sha256(token.encode()).hexdigest()


def test_cookie_is_secure_when_configured(http: AuthHttp, alice: int) -> None:
    http.use_settings(auth_settings(auth_cookie_secure=True))

    login = http.login()
    logout = http.post(LOGOUT, token_from(login))

    assert "secure" in cookie_attributes(set_cookie_header(login))[1]
    assert "secure" in cookie_attributes(set_cookie_header(logout))[1]


def test_cookie_is_not_secure_in_explicit_direct_http_topology(http: AuthHttp, alice: int) -> None:
    """Внутренний HTTP-режим (D109): cookie без Secure, остальные атрибуты прежние."""
    http.use_settings(
        auth_settings(
            app_env="production",
            deployment_topology="direct-http",
            auth_cookie_secure=False,
            auth_mail_provider="smtp",
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_from="nova-bi@example.test",
            app_trusted_origins="http://testserver",
        )
    )

    login = http.login()
    _, attributes = cookie_attributes(set_cookie_header(login))

    assert "secure" not in attributes
    assert "httponly" in attributes
    assert attributes["samesite"] == "lax"


def test_verify_code_failures_share_one_response(http: AuthHttp, alice: int) -> None:
    create_user(http.engine, email("outsider", FORBIDDEN_DOMAIN))
    http.request_code(ALICE)
    code = http.sender.last_code
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"

    cases = {
        "wrong_code": {"email": ALICE, "code": wrong},
        "unknown_email": {"email": email("nobody"), "code": code},
        "forbidden_domain": {"email": email("outsider", FORBIDDEN_DOMAIN), "code": code},
    }
    for case, payload in cases.items():
        response = http.post(VERIFY_CODE, json=payload)
        assert_error(response, 401, INVALID_CODE)
        assert code not in response.text, case

    http.clock.advance(seconds=600)
    assert_error(http.verify(ALICE, code), 401, INVALID_CODE)


def test_used_code_is_rejected_over_http(http: AuthHttp, alice: int) -> None:
    http.login()

    response = http.verify(ALICE, http.sender.last_code)

    assert_error(response, 401, INVALID_CODE)


def test_attempt_limit_over_http(http: AuthHttp, alice: int) -> None:
    http.request_code(ALICE)
    code = http.sender.last_code
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    for _ in range(5):
        assert_error(http.verify(ALICE, wrong), 401, INVALID_CODE)

    response = http.verify(ALICE, code)

    assert_error(response, 401, INVALID_CODE)


@pytest.mark.parametrize("code", ["12345", "1234567", "abcdef", "12 345", 123456, None, ""])
def test_verify_code_format_is_validated(http: AuthHttp, alice: int, code: Any) -> None:
    response = http.verify(ALICE, code)

    assert response.status_code == 422
    assert "set-cookie" not in response.headers


def test_code_with_surrounding_spaces_is_accepted(http: AuthHttp, alice: int) -> None:
    http.request_code(ALICE)

    response = http.verify(ALICE, f" {http.sender.last_code} ")

    assert response.status_code == 200


# --- me ------------------------------------------------------------------------------------------


def test_me_returns_current_user_without_writes(http: AuthHttp, alice: int) -> None:
    login = http.login()
    token = token_from(login)
    with http.engine.connect() as connection:
        audit_before = connection.execute(text("SELECT count(*) FROM audit_log")).scalar_one()

    response = http.get(ME, token)

    assert response.status_code == 200
    assert response.json() == login.json()
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    with http.engine.connect() as connection:
        assert (
            connection.execute(text("SELECT last_seen_at FROM user_session")).scalar_one() is None
        )
        assert (
            connection.execute(text("SELECT count(*) FROM audit_log")).scalar_one() == audit_before
        )


def test_me_requires_valid_session(http: AuthHttp, alice: int) -> None:
    token = token_from(http.login())

    assert http.get(ME, token).status_code == 200
    assert_error(http.get(ME), 401, AUTH_REQUIRED)
    assert_error(http.get(ME, "garbage"), 401, AUTH_REQUIRED)
    assert_error(http.get(ME, "x" * 43), 401, AUTH_REQUIRED)
    assert_error(http.call("GET", ME, token=token, cookie="other_cookie"), 401, AUTH_REQUIRED)

    http.clock.advance(days=3)
    assert_error(http.get(ME, token), 401, AUTH_REQUIRED)


def test_me_rejects_inactive_user(http: AuthHttp, alice: int) -> None:
    token = token_from(http.login())
    set_user_active(http.engine, alice, False)

    assert_error(http.get(ME, token), 401, AUTH_REQUIRED)


# --- logout --------------------------------------------------------------------------------


def test_logout_revokes_session_and_clears_cookie(http: AuthHttp, alice: int) -> None:
    token = token_from(http.login())

    response = http.post(LOGOUT, token)

    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    first, attributes = cookie_attributes(set_cookie_header(response))
    assert first in (f"{COOKIE}=", f'{COOKIE}=""')
    assert (attributes["max-age"], attributes["path"], attributes["samesite"]) == ("0", "/", "lax")
    assert "httponly" in attributes and "domain" not in attributes
    with http.engine.connect() as connection:
        assert connection.execute(text("SELECT revoked_at FROM user_session")).scalar_one() == (
            http.clock.now
        )
    assert_error(http.get(ME, token), 401, AUTH_REQUIRED)


@pytest.mark.parametrize("other", [None, "garbage"])
def test_logout_is_idempotent(http: AuthHttp, alice: int, other: str | None) -> None:
    token = token_from(http.login())
    assert http.post(LOGOUT, token).status_code == 204

    for request_token in (other, token):
        response = http.post(LOGOUT, request_token)
        assert response.status_code == 204
        assert "Max-Age=0" in set_cookie_header(response)


# --- Dashboard ------------------------------------------------------------------------------


def test_dashboard_requires_session(http: AuthHttp) -> None:
    assert_error(http.get(DASHBOARD, params={"year": 2025}), 401, AUTH_REQUIRED)
    # Анонимный запрос с неверными параметрами тоже 401: параметры не проверяются без входа.
    assert_error(http.get(DASHBOARD, params={"year": "abc"}), 401, AUTH_REQUIRED)
    assert_error(http.get(DASHBOARD, "garbage", params={"year": 2025}), 401, AUTH_REQUIRED)


def test_dashboard_forbids_user_without_role(http: AuthHttp) -> None:
    user_id = create_user(http.engine, email("norole"), roles=())
    token = create_session(http.engine, user_id, created_at=http.clock.now)

    response = http.get(DASHBOARD, token, params={"year": 2025})

    assert_error(response, 403, FORBIDDEN)
    # /me доступен и без ролей: frontend покажет «нет доступа», а не форму входа.
    me = http.get(ME, token)
    assert me.status_code == 200 and me.json()["user"]["roles"] == []


@pytest.mark.parametrize("state", ["expired", "revoked", "inactive"])
def test_dashboard_rejects_invalid_sessions(http: AuthHttp, state: str) -> None:
    user_id = create_user(http.engine, email("reader"), roles=("USER",))
    created_at = http.clock.now - (timedelta(days=4) if state == "expired" else timedelta(0))
    token = create_session(http.engine, user_id, created_at=created_at, revoked=state == "revoked")
    if state == "inactive":
        set_user_active(http.engine, user_id, False)

    response = http.get(DASHBOARD, token, params={"year": 2025})

    assert_error(response, 401, AUTH_REQUIRED)


@pytest.mark.parametrize("roles", [("USER",), ("ADMIN",), ("ADMIN", "USER")])
def test_dashboard_allows_user_and_admin(
    http: AuthHttp, committed_synthetic_year: SyntheticYear, roles: tuple[str, ...]
) -> None:
    user_id = create_user(http.engine, email("reader"), roles=roles)
    token = create_session(http.engine, user_id, created_at=http.clock.now)

    response = http.get(DASHBOARD, token, params={"year": 2025})

    assert response.status_code == 200, response.text
    assert response.json()["meta"]["year"] == 2025


def test_full_login_flow_protects_dashboard(
    http: AuthHttp, alice: int, committed_synthetic_year: SyntheticYear
) -> None:
    params = {"year": 2025, "month": 3}
    assert_error(http.get(DASHBOARD, params=params), 401, AUTH_REQUIRED)

    token = token_from(http.login())
    assert http.get(ME, token).status_code == 200
    dashboard = http.get(DASHBOARD, token, params=params)
    assert dashboard.status_code == 200
    assert dashboard.json()["meta"]["requested_period"] == "2025-03"

    assert http.post(LOGOUT, token).status_code == 204
    assert_error(http.get(DASHBOARD, token, params=params), 401, AUTH_REQUIRED)


# --- безопасность ответов ------------------------------------------------------------------


def test_auth_responses_do_not_expose_secrets(http: AuthHttp, alice: int) -> None:
    responses: list[Response] = [http.request_code(ALICE)]
    code = http.sender.last_code
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    responses.append(http.verify(ALICE, wrong))
    login = http.verify(ALICE, code)
    token = token_from(login)
    responses += [
        login,
        http.get(ME, token),
        http.get(ME),
        http.get(DASHBOARD, params={"year": 2025}),
        http.post(LOGOUT, token),
    ]
    with http.engine.connect() as connection:
        code_hash = connection.execute(text("SELECT code_hash FROM auth_otp")).scalar_one()

    for response in responses:
        headers = {k: v for k, v in response.headers.items() if k != "set-cookie"}
        exposed = (response.text + " " + str(headers)).lower()
        for secret in (
            code,
            wrong,
            token.lower(),
            hashlib.sha256(token.encode()).hexdigest(),
            code_hash,
            TEST_OTP_SECRET,
            "user_id",
            "session_id",
            "otp_id",
            "token",
            "hash",
            "select ",
            "traceback",
            "sqlalchemy",
            "psycopg",
        ):
            assert secret.lower() not in exposed, (response.request.url.path, secret)


# --- OpenAPI -----------------------------------------------------------------------------------


def test_openapi_documents_auth_endpoints(http: AuthHttp) -> None:
    schema = http.get("/api/openapi.json").json()
    paths = schema["paths"]
    components = schema["components"]["schemas"]

    auth_paths = {path: set(ops) for path, ops in paths.items() if path.startswith("/api/v1/auth")}
    assert auth_paths == {
        REQUEST_CODE: {"post"},
        VERIFY_CODE: {"post"},
        ME: {"get"},
        LOGOUT: {"post"},
    }
    assert not [path for path in paths if "regist" in path or "signup" in path]
    assert set(paths[REQUEST_CODE]["post"]["responses"]) == {"202", "403", "422", "503"}
    assert paths[REQUEST_CODE]["post"]["responses"]["503"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/ErrorResponse")
    assert set(paths[VERIFY_CODE]["post"]["responses"]) == {"200", "401", "403", "422"}
    assert set(paths[ME]["get"]["responses"]) == {"200", "401"}
    assert set(paths[LOGOUT]["post"]["responses"]) == {"204", "403"}
    dashboard = paths[DASHBOARD]["get"]["responses"]
    for status in ("401", "403"):
        assert dashboard[status]["content"]["application/json"]["schema"]["$ref"].endswith(
            "/ErrorResponse"
        )
    assert set(components["ErrorDetail"]["properties"]["code"]["enum"]) >= {
        "AUTH_REQUIRED",
        "FORBIDDEN",
        "INVALID_OR_EXPIRED_CODE",
        "MAIL_UNAVAILABLE",
    }
    assert list(components["SessionResponse"]["properties"]) == ["user", "expires_at"]
    assert list(components["AuthUser"]["properties"]) == ["email", "full_name", "roles"]
    assert list(components["AcceptedResponse"]["properties"]) == ["status"]
