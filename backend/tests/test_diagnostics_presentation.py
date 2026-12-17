"""Standalone UI bootstrap is redacted, script-safe and retains the original CSP."""

import json
import re
import secrets

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.services.diagnostics_presentation import ASSET_DIR, assets
from app.services.emergency_diagnostics import diagnostic_page, page
from app.services.incident_core import CachedHealth, incident


@pytest.fixture
def secret_canary():
    return secrets.token_urlsafe(32)


@pytest.fixture
def client(secret_canary):
    app = FastAPI()
    row = incident("BI", "Mail", "MAIL", TimeoutError(), request_id="safe_request_42")
    row.update(password=secret_canary, traceback_safe=secret_canary)

    @app.get("/fixture")
    async def fixture(request: Request):
        return await diagnostic_page(
            CachedHealth(lambda: {"API": "AVAILABLE", "Mail": "UNKNOWN"}),
            lambda: ([row], True),
            request,
            title="Аварийная диагностика",
            details_reader=lambda: {"state": "AVAILABLE", "failure_count": 0},
        )

    return TestClient(app)


def payload(response):
    match = re.search(
        r'<script type="application/json" id="diagnostics-data">(.*?)</script>', response.text, re.S
    )
    assert match
    return json.loads(match[1])


def test_built_assets_packaged_outside_source_mount():
    assert (ASSET_DIR / "diagnostics.js").stat().st_size > 1000
    assert (ASSET_DIR / "diagnostics.css").stat().st_size > 100


def test_safe_bootstrap_has_existing_data_only(client, secret_canary):
    response = client.get("/fixture")
    data = payload(response)
    assert response.status_code == 200
    assert data["mail"]["failure_count"] == 0
    assert data["mail"]["last_failure"] is None
    assert data["incidents"][0]["request_id"] == "safe_request_42"
    assert data["incidents"][0]["traceback_safe"] is None
    assert secret_canary not in response.text
    assert "password" not in data["incidents"][0]


def test_query_cannot_break_out_of_bootstrap_script(client):
    attack = '</script><img src=x onerror="alert(1)">'
    response = client.get("/fixture", params={"q": attack})
    assert payload(response)["filters"]["q"] == attack
    assert attack not in response.text
    assert "\\u003c/script" in response.text


def test_original_filtering_still_controls_bootstrap(client):
    assert len(payload(client.get("/fixture", params={"q": "safe_request_42"}))["incidents"]) == 1
    for params in (
        {"q": "missing"},
        {"status": "RECOVERED"},
        {"severity": "INFO"},
        {"category": "HTTP"},
    ):
        assert payload(client.get("/fixture", params=params))["incidents"] == []


def test_security_policy_and_response_headers_unchanged(client):
    response = client.get("/fixture")
    original = page("Original", "")

    def normalize(value):
        return re.sub(r"nonce-[^']+", "nonce-TEST", value)

    assert normalize(response.headers["content-security-policy"]) == normalize(
        original.headers["content-security-policy"]
    )
    for name in (
        "cache-control",
        "pragma",
        "x-content-type-options",
        "referrer-policy",
        "x-frame-options",
    ):
        assert response.headers[name] == original.headers[name]
    assert "unsafe-inline" not in response.headers["content-security-policy"]
    assert "www-authenticate" not in response.headers


def test_asset_failure_keeps_existing_safe_html(client, monkeypatch):
    def missing_assets():
        raise FileNotFoundError("fixture-private-value")

    monkeypatch.setattr("app.services.diagnostics_presentation.assets", missing_assets)
    response = client.get("/fixture")
    assert response.status_code == 200
    assert "safe_request_42" in response.text
    assert "fixture-private-value" not in response.text
    assert "diagnostics-data" not in response.text
    assets.cache_clear()
