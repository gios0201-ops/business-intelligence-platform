import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from app.api import health as health_module
from app.core.config import Settings
from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_db_returns_503_when_database_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_check() -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(health_module, "check_database", failing_check)

    response = client.get("/api/health/db")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


def test_dev_login_is_forbidden_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="production", dev_login_enabled=True)
