# Modified for the Nova BI demo edition. See NOTICE.
"""Network ingress is separate from owner TLS/password and application sessions."""

import socket

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services import internal_diagnostics
from app.services.emergency_diagnostics import routes as owner_routes
from app.services.incident_core import CachedHealth, FallbackHistory


@pytest.fixture
def surface(monkeypatch):
    monkeypatch.setenv("BI_LAN_DIAGNOSTICS", "1")
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.90.0.3", 0))],
    )
    history = FallbackHistory()
    health = CachedHealth(lambda: {"API": "AVAILABLE", "Database": "UNAVAILABLE"})
    app = FastAPI()
    app.include_router(internal_diagnostics.routes(health, lambda: ([], False), lambda: {}))
    app.include_router(owner_routes(health, history))
    return app


def request(app, peer="10.90.0.3", headers=None):
    with TestClient(app, base_url="http://192.0.2.236", client=(peer, 43210)) as client:
        return client.get("/_internal/diagnostics", headers=headers)


MARKER = {internal_diagnostics.MARKER_HEADER: internal_diagnostics.MARKER_VALUE}


def test_trusted_proxy_marker_renders_without_app_auth_or_owner_file(surface, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_OWNER_FILE", "/missing-owner.json")
    response = request(surface, headers=MARKER)
    assert response.status_code == 200
    assert "Аварийная диагностика" in response.text
    assert "Хранилище истории недоступно" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("peer", ["192.0.2.89", "198.51.100.89", "203.0.113.8", "127.0.0.1"])
def test_marker_and_spoofed_forwarded_ips_never_authorize_other_peers(surface, peer):
    response = request(
        surface,
        peer,
        {
            **MARKER,
            "X-Forwarded-For": "10.90.0.3",
            "X-Real-IP": "192.0.2.89",
            "X-Forwarded-Proto": "https",
            "X-Internal": "1",
        },
    )
    assert response.status_code == 404
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-BI-Internal-Diagnostics": "wrong"},
        [
            ("X-BI-Internal-Diagnostics", "network-acl-v1"),
            ("X-BI-Internal-Diagnostics", "network-acl-v1"),
        ],
    ],
)
def test_trusted_peer_still_requires_exact_single_ingress_marker(surface, headers):
    assert request(surface, headers=headers).status_code == 404


@pytest.mark.parametrize("flag", ["0", "wrong", ""])
def test_opt_in_required(surface, monkeypatch, flag):
    monkeypatch.setenv("BI_LAN_DIAGNOSTICS", flag)
    assert request(surface, headers=MARKER).status_code == 404


def test_dns_failure_and_invalid_peer_fail_closed(surface, monkeypatch):
    def broken(*args, **kwargs):
        raise socket.gaierror()

    monkeypatch.setattr(socket, "getaddrinfo", broken)
    assert request(surface, headers=MARKER).status_code == 404
    assert request(surface, peer="invalid", headers=MARKER).status_code == 404


def test_owner_route_tls_policy_remains_intact(surface):
    with TestClient(surface, base_url="http://192.0.2.236", client=("10.90.0.3", 1)) as client:
        response = client.get("/diagnostics", headers=MARKER)
        assert response.status_code == 403
        assert "www-authenticate" not in response.headers
        assert client.get("/status").status_code == 200
