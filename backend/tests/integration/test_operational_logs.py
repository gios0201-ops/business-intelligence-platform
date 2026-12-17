# Modified for the Nova BI demo edition. See NOTICE.
"""Журнал сервера и метрики не содержат секретов и содержимого файлов (сквозной сценарий).

Один сценарий проходит по всем путям, где секрет мог бы попасть в журнал: код входа (успешная
и неудачная доставка SMTP), cookie сессии, заголовок Authorization, пароль SMTP, пароль БД,
значения ячеек загруженного файла, непредвиденная ошибка сервера. Журнал снимается в формате
production (JSON) в момент записи; проверяются и журнал, и `/metrics`, и ответ 500.
"""

import smtplib
from collections.abc import Iterator
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine

from app.core.config import get_settings
from app.core.database import build_engine, get_engine
from app.main import app
from app.services.auth import senders
from app.services.imports.application import versioning
from tests.integration.auth_helpers import CSRF_HEADERS, auth_settings, create_user, email
from tests.integration.conftest import reset_imports_and_users
from tests.integration.environment import require_integration_database_url
from tests.integration.imports_admin_helpers import YEAR, fact_rows
from tests.integration.imports_helpers import build_workbook, fact_row, references_of
from tests.observability_helpers import JsonLogCapture, sample

COOKIE = "nova_bi_session"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ADMIN = email("log-hygiene-admin")
UNLUCKY = email("log-hygiene-unlucky")
SMTP_PASSWORD = "smtp-password-marker-51c3"
DB_PASSWORD = "db-password-marker-7e20"
AUTHORIZATION = "Bearer authorization-marker-a9f4"
CELL_VALUE = "cell-value-marker-2b86"
FILE_NAME = "file-name-marker-0d17.xlsx"
SERVER_REPLY = "server-reply-marker-6f35"
LEAK = "exception-text-marker-38aa"


class RecordingSmtp:
    """SMTP без сети: запоминает коды; для одного адреса сервер отклоняет получателя."""

    codes: dict[str, str] = {}

    def __init__(self, host: str, port: int, timeout: float) -> None:
        pass

    def __enter__(self) -> "RecordingSmtp":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def starttls(self, *, context: object = None) -> None:
        pass

    def login(self, username: str, password: str) -> None:
        pass

    def send_message(self, message: EmailMessage) -> None:
        recipient = str(message["To"])
        RecordingSmtp.codes[recipient] = message.get_content().split(": ", 1)[1][:6]
        if recipient == UNLUCKY:
            reply = f"5.1.1 <{recipient}> {SERVER_REPLY}".encode()
            raise smtplib.SMTPRecipientsRefused({recipient: (550, reply)})


class Client:
    def __init__(self, client: TestClient) -> None:
        self.client = client

    def call(self, method: str, path: str, *, token: str | None = None, **kwargs: Any) -> Response:
        self.client.cookies.clear()
        if token is not None:
            self.client.cookies.set(COOKIE, token)
        if method != "GET":
            kwargs["headers"] = {**CSRF_HEADERS, **kwargs.get("headers", {})}
        try:
            return self.client.request(method, path, **kwargs)
        finally:
            self.client.cookies.clear()


@pytest.fixture
def client(migrated: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Client]:
    reset_imports_and_users(migrated)
    create_user(migrated, ADMIN, roles=("ADMIN",))
    create_user(migrated, UNLUCKY, roles=("USER",))
    settings = auth_settings(
        auth_mail_provider="smtp",
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_from="nova-bi@example.test",
        smtp_username="mailer",
        smtp_password=SMTP_PASSWORD,
        import_storage_dir=tmp_path / "uploads",
    )
    (tmp_path / "uploads").mkdir()
    RecordingSmtp.codes = {}
    monkeypatch.setattr(senders.smtplib, "SMTP", RecordingSmtp)
    app.dependency_overrides[get_engine] = lambda: migrated
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield Client(test_client)
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        reset_imports_and_users(migrated)


def other_code(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_operational_logs_and_metrics_contain_no_secrets(
    client: Client,
    migrated: Engine,
    monkeypatch: pytest.MonkeyPatch,
    json_log: JsonLogCapture,
) -> None:
    before = {
        "issued": sample("nova_bi_auth_otp_requests_total", outcome="issued"),
        "ignored": sample("nova_bi_auth_otp_requests_total", outcome="ignored"),
        "verified": sample("nova_bi_auth_otp_verifications_total", outcome="success"),
        "rejected": sample("nova_bi_auth_otp_verifications_total", outcome="failure"),
        "delivered": sample("nova_bi_smtp_deliveries_total", outcome="success"),
        "undelivered": sample("nova_bi_smtp_deliveries_total", outcome="failure"),
    }

    # Вход: код доставлен, неверная попытка, верная попытка, недоставленный код, чужой адрес.
    request_code = "/api/v1/auth/request-code"
    verify_code = "/api/v1/auth/verify-code"
    assert client.call("POST", request_code, json={"email": ADMIN}).status_code == 202
    code = RecordingSmtp.codes[ADMIN]
    wrong = client.call("POST", verify_code, json={"email": ADMIN, "code": other_code(code)})
    assert wrong.status_code == 401
    login = client.call("POST", verify_code, json={"email": ADMIN, "code": code})
    assert login.status_code == 200, login.text
    token = login.cookies[COOKIE]
    assert client.call("POST", request_code, json={"email": UNLUCKY}).status_code == 202
    unknown = email("log-hygiene-nobody")
    assert client.call("POST", request_code, json={"email": unknown}).status_code == 202

    # Запрос с cookie и заголовком Authorization.
    me = client.call(
        "GET", "/api/v1/auth/me", token=token, headers={"Authorization": AUTHORIZATION}
    )
    assert me.status_code == 200

    # Загрузка с ошибкой в ячейке: значение уходит в ответ API, но не в журнал.
    references = references_of(migrated)
    rows = [*fact_rows(2), fact_row(date(YEAR, 2, 3), CELL_VALUE)]
    upload = client.call(
        "POST",
        "/api/v1/admin/imports",
        token=token,
        data={"dataset_type": "FIN_FACT"},
        files={"file": (FILE_NAME, build_workbook("FIN_FACT", references, rows), XLSX)},
    )
    assert upload.status_code == 201, upload.text
    assert CELL_VALUE in upload.text

    # Непредвиденная ошибка сервера.
    valid = client.call(
        "POST",
        "/api/v1/admin/imports",
        token=token,
        data={"dataset_type": "FIN_FACT"},
        files={"file": ("valid.xlsx", build_workbook("FIN_FACT", references, fact_rows(4)), XLSX)},
    )
    assert valid.status_code == 201, valid.text

    def failing(*args: Any, **kwargs: Any) -> Any:
        # Текст исключения попадает в трассировку оператора по замыслу; секретов в нём нет.
        raise RuntimeError(LEAK)

    monkeypatch.setattr(versioning, "activate", failing)
    crashed = client.call(
        "POST",
        f"/api/v1/admin/imports/{valid.json()['batch_id']}/apply",
        token=token,
    )
    assert crashed.status_code == 500
    monkeypatch.undo()

    # Недоступная БД с паролем в адресе подключения.
    url = require_integration_database_url(get_settings()).set(
        host="127.0.0.1", port=1, password=DB_PASSWORD
    )
    unreachable = build_engine(url)
    app.dependency_overrides[get_engine] = lambda: unreachable
    try:
        assert client.call("GET", "/api/health/ready").status_code == 503
    finally:
        app.dependency_overrides[get_engine] = lambda: migrated
        unreachable.dispose()

    exposition = client.call("GET", "/metrics").text

    # Сценарий действительно прошёл через все пути журнала.
    for event in (
        "smtp_delivery_success",
        "smtp_delivery_failure",
        "import_operation",
        "unhandled_exception",
        "readiness_check_failed",
    ):
        assert json_log.events(event), event
    assert all(line.get("request_id") for line in json_log.events("http_request"))

    journal = json_log.text
    secrets = {
        "OTP code": code,
        "session token": token,
        "Authorization": AUTHORIZATION,
        "SMTP password": SMTP_PASSWORD,
        "DB password": DB_PASSWORD,
        "cell value": CELL_VALUE,
        "file name": FILE_NAME,
        "SMTP server reply": SERVER_REPLY,
        "email": ADMIN,
        "undelivered email": UNLUCKY,
        "unknown email": unknown,
    }
    for name, value in secrets.items():
        assert value not in journal, f"{name} leaked into the operational log"
        assert value not in exposition, f"{name} leaked into metrics"
    # Трассировка есть у оператора, но не у клиента.
    assert LEAK in journal
    for fragment in (LEAK, "Traceback", "RuntimeError"):
        assert fragment not in crashed.text

    assert sample("nova_bi_auth_otp_requests_total", outcome="issued") == before["issued"] + 2
    assert sample("nova_bi_auth_otp_requests_total", outcome="ignored") == before["ignored"] + 1
    assert (
        sample("nova_bi_auth_otp_verifications_total", outcome="success") == before["verified"] + 1
    )
    assert (
        sample("nova_bi_auth_otp_verifications_total", outcome="failure") == before["rejected"] + 1
    )
    assert sample("nova_bi_smtp_deliveries_total", outcome="success") == before["delivered"] + 1
    assert sample("nova_bi_smtp_deliveries_total", outcome="failure") == before["undelivered"] + 1
