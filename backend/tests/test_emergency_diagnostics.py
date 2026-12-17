"""Security boundaries for the independent emergency diagnostics surface."""

import base64
import hashlib
import json
import os
import secrets
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services.emergency_diagnostics import routes
from app.services.incident_core import (
    REDACTED,
    CachedHealth,
    FallbackHistory,
    copy_diagnostics,
    incident,
    safe_mail_details,
    safe_output,
    sanitize,
)


@pytest.fixture
def surface(tmp_path: Path):
    password = secrets.token_urlsafe(32)
    salt = bytes(range(32))
    record = {
        "username": "owner",
        "salt": salt.hex(),
        "password_hash": hashlib.scrypt(
            password.encode(),
            salt=salt,
            n=16384,
            r=8,
            p=1,
            dklen=64,
        ).hex(),
    }
    path = tmp_path / "owner.json"
    path.write_text(json.dumps(record))
    path.chmod(0o600)
    history = FallbackHistory()
    health = CachedHealth(
        lambda: {
            "API": "AVAILABLE",
            "Database": "UNAVAILABLE",
            "Redis": "UNAVAILABLE",
            "Mail": "UNAVAILABLE",
            "internal.example:5432": "UNAVAILABLE",
        }
    )
    app = FastAPI()
    app.include_router(routes(health, history, lambda: path))
    return app, path, history, password


def credentials(password: str) -> dict[str, str]:
    encoded = base64.b64encode(("owner:" + password).encode()).decode()
    return {"Authorization": "Basic " + encoded}


def test_public_status_is_safe_with_db_and_redis_down(surface):
    app, _, _, password = surface
    response = TestClient(app).get("/status")
    assert response.status_code == 200
    assert "Частичная деградация" in response.text
    assert "Почтовый сервис недоступен" in response.text
    assert response.headers["cache-control"] == "no-store"
    for forbidden in (password, "internal.example", "5432", "traceback", "OSError"):
        assert forbidden not in response.text


def test_owner_access_independent_of_app_cookies(surface):
    app, _, _, password = surface
    client = TestClient(app, base_url="https://testserver")
    for headers in (
        {},
        {"Cookie": "app_session=admin"},
        {"X-Role": "ADMIN"},
        credentials("wrong"),
        {"Authorization": "Basic invalid"},
    ):
        assert client.get("/diagnostics", headers=headers).status_code == 401
    allowed = client.get("/diagnostics", headers=credentials(password))
    assert allowed.status_code == 200
    assert "Хранилище истории недоступно" in allowed.text
    assert "Database" in allowed.text
    assert "Redis" in allowed.text
    assert password not in allowed.text
    assert "Authorization" not in allowed.text
    assert allowed.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in allowed.headers["content-security-policy"]


def test_cleartext_and_forwarded_spoof_are_denied(surface):
    app, _, _, password = surface
    client = TestClient(app)
    response = client.get(
        "/diagnostics",
        headers={**credentials(password), "X-Forwarded-Proto": "https"},
    )
    assert response.status_code == 403
    assert "www-authenticate" not in response.headers


def test_missing_world_readable_symlink_and_corrupt_owner_file_fail_closed(surface, tmp_path):
    app, path, _, password = surface
    client = TestClient(app, base_url="https://testserver")
    path.chmod(0o644)
    assert client.get("/diagnostics", headers=credentials(password)).status_code == 401
    path.chmod(0o600)
    path.write_text("invalid json")
    assert client.get("/diagnostics", headers=credentials(password)).status_code == 401
    path.unlink()
    assert client.get("/diagnostics", headers=credentials(password)).status_code == 401
    target = tmp_path / "other.json"
    target.write_text("{}")
    path.symlink_to(target)
    assert client.get("/diagnostics", headers=credentials(password)).status_code == 401


def test_secrets_never_enter_copy_or_html(surface):
    assert REDACTED == "***REDACTED***"
    app, _, history, password = surface
    failure = RuntimeError(
        "internal SMTP credentials hidden; OTP 123456; "
        "https://host/verify?token=magic-link user@example.com"
    )
    row = incident("DOCLING", "Mail", "MAIL", failure, request_id="req_123")
    history.record(row)
    copied = copy_diagnostics(row)
    response = TestClient(app, base_url="https://testserver").get(
        "/diagnostics",
        headers=credentials(password),
    )
    assert "Скопировать диагностику" in response.text
    assert "req_123" in copied
    for forbidden in ("hidden", "123456", "magic-link", "user@example.com", "https://host"):
        assert forbidden not in copied
        assert forbidden not in response.text
    assert sanitize(
        {
            "password": password,
            "headers": {"Authorization": "Bearer hidden"},
            "nested": [{"otp": "123456", "cookie": "hidden", "DSN": "secret"}],
        }
    ) == {
        "password": REDACTED,
        "headers": {"Authorization": REDACTED},
        "nested": [{"otp": REDACTED, "cookie": REDACTED, "DSN": REDACTED}],
    }


def test_nonregular_oversized_and_invalid_proof_files_fail_closed(surface):
    app, path, _, password = surface
    client = TestClient(app, base_url="https://testserver")
    original = json.loads(path.read_text())
    for proof in ([], None, "not-a-hash", "ff"):
        path.write_text(json.dumps({**original, "tls_proxy_proof_sha256": proof}))
        assert client.get("/diagnostics", headers=credentials(password)).status_code == 401
    path.write_text("x" * 2049)
    assert client.get("/diagnostics", headers=credentials(password)).status_code == 401
    path.unlink()
    os.mkfifo(path, 0o600)
    assert client.get("/diagnostics", headers=credentials(password)).status_code == 401


def test_broken_history_reader_does_not_break_owner_diagnostics(surface):
    _, path, _, password = surface

    def broken_history():
        raise RuntimeError("internal database connection details")

    app = FastAPI()
    app.include_router(
        routes(
            CachedHealth(lambda: {"API": "AVAILABLE", "Database": "UNAVAILABLE"}),
            FallbackHistory(),
            lambda: path,
            history_reader=broken_history,
        )
    )
    response = TestClient(app, base_url="https://testserver").get(
        "/diagnostics", headers=credentials(password)
    )
    assert response.status_code == 200
    assert "Хранилище истории недоступно" in response.text
    assert "internal database connection details" not in response.text


def test_mail_details_and_copy_reject_tampered_payloads(surface):
    _, _, _, password = surface
    raw = {
        "state": "UNAVAILABLE",
        "failure_count": password,
        "last_failure": 10**400,
        "probe_result": [password],
        "stage": password,
        "safe_reason": password,
        "smtp_password": password,
    }
    details = safe_mail_details(raw)
    assert details["state"] == "UNAVAILABLE"
    assert details["last_failure"] is None
    assert details["probe_result"] == "UNKNOWN"
    assert password not in str(details)
    row = incident("BI", "Mail", "MAIL")
    row.update(
        error_code=password,
        endpoint="https://host/path?token=" + password,
        last_seen=10**400,
        metadata_safe={"stage": password},
    )
    assert safe_output(row)["endpoint"] is None
    assert safe_output(row)["last_seen"] is None
    assert password not in copy_diagnostics(row)
    assert CachedHealth(lambda: {"Mail": [password]}).snapshot()["Mail"] == "UNKNOWN"


def test_fallback_dedup_limit_and_cached_health():
    history = FallbackHistory(limit=2)
    first = incident("BI", "Mail", "MAIL", ConnectionRefusedError(), request_id="a")
    history.record(first)
    history.record(first)
    assert history.latest()[0]["occurrence_count"] == 2
    history.record(incident("BI", "Database", "DATABASE", TimeoutError()))
    history.record(incident("BI", "API", "HTTP"))
    assert len(history.latest()) == 2
    calls = []

    def reader():
        calls.append(1)
        raise RuntimeError("dsn=not-public")

    cached = CachedHealth(reader)
    assert cached.snapshot()["Database"] == "UNKNOWN"
    cached.snapshot()
    assert len(calls) == 1


def test_tls_proxy_proof_requires_real_owner_credentials(surface):
    app, path, _, password = surface
    proof = secrets.token_urlsafe(48)
    record = json.loads(path.read_text())
    record["tls_proxy_proof_sha256"] = hashlib.sha256(proof.encode()).hexdigest()
    path.write_text(json.dumps(record))
    client = TestClient(app)
    assert (
        client.get(
            "/diagnostics",
            headers={
                **credentials(password),
                "X-Diagnostics-TLS-Proof": "wrong" * 10,
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/diagnostics",
            headers={
                "X-Diagnostics-TLS-Proof": proof,
            },
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/diagnostics",
            headers={
                **credentials(password),
                "X-Diagnostics-TLS-Proof": proof,
            },
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/diagnostics",
            headers={
                **credentials("wrong"),
                "X-Diagnostics-TLS-Proof": proof,
            },
        ).status_code
        == 401
    )
