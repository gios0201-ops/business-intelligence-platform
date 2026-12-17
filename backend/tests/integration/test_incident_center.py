"""Real PostgreSQL deduplication and existing cookie/session role authorization."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete

from app.api.v1 import admin_incidents
from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.models.incident import IncidentTable
from app.services.incident_core import CachedHealth
from app.services.incident_storage import IncidentStore
from tests.integration.auth_helpers import auth_settings, create_session, create_user, email


def test_shared_storage_and_admin_auth(migrated: Engine, monkeypatch, tmp_path):
    store = IncidentStore(lambda: migrated, "BI")
    with migrated.begin() as connection:
        connection.execute(delete(IncidentTable))
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(
            workers.map(
                lambda _: store.record("Mail", "MAIL", ConnectionRefusedError()),
                range(16),
            )
        )
    rows, available = store.latest()
    assert available and len(rows) == 1
    assert rows[0]["occurrence_count"] == 16
    monkeypatch.setattr(admin_incidents, "STORE", store)
    monkeypatch.setattr(admin_incidents, "HEALTH", CachedHealth(lambda: {"Mail": "UNAVAILABLE"}))
    monkeypatch.setenv("DIAGNOSTICS_OWNER_FILE", str(tmp_path / "not-provisioned.json"))
    settings = auth_settings()
    admin = create_user(migrated, email("incident-admin"), roles=("ADMIN",))
    user = create_user(migrated, email("incident-reader"))
    app.dependency_overrides[get_engine] = lambda: migrated
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, base_url="https://testserver") as client:
            assert client.get("/api/v1/admin/incidents").status_code == 401
            client.cookies.set(settings.auth_cookie_name, create_session(migrated, user))
            assert client.get("/api/v1/admin/incidents").status_code == 403
            client.cookies.set(settings.auth_cookie_name, create_session(migrated, admin))
            response = client.get("/api/v1/admin/incidents")
            assert response.status_code == 200
            assert response.json()["items"][0]["occurrence_count"] == 16
            assert client.get("/diagnostics").status_code == 401
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        with migrated.begin() as connection:
            connection.execute(delete(IncidentTable))
