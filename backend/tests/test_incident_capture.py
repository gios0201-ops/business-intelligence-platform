"""Actual ASGI boundaries, independent of the UI and incident database."""

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.services.incident_runtime import STORE


def test_http_capture_safe_message_request_id_and_expected_4xx(monkeypatch):
    captured = []
    monkeypatch.setattr(STORE, "record", lambda *args, **kwargs: captured.append((args, kwargs)))
    app = FastAPI()
    try:
        from app.api.middleware import RequestContextMiddleware
    except ImportError:
        from app.services.incident_middleware import IncidentMiddleware

        app.add_middleware(IncidentMiddleware)
    else:
        app.add_middleware(
            RequestContextMiddleware,
            internal_error_response=lambda: JSONResponse(
                {"detail": "Не удалось выполнить операцию."},
                status_code=500,
            ),
        )

    @app.get("/failure")
    async def failure():
        raise RuntimeError("smtp-password=never-show-this")

    @app.get("/unavailable")
    async def unavailable():
        raise HTTPException(status_code=503, detail="Service unavailable")

    @app.get("/denied")
    async def denied():
        raise HTTPException(status_code=403, detail="Forbidden")

    @app.get("/expected/{code}")
    async def expected(code: int):
        raise HTTPException(status_code=code, detail="Expected response")

    @app.get("/admin/imports/{batch_id}")
    async def import_failure(batch_id: str):
        raise RuntimeError("internal imported content")

    client = TestClient(app)
    response = client.get("/failure?token=never-show-this")
    assert response.status_code == 500
    assert "never-show-this" not in response.text
    assert captured[-1][1]["request_id"] == response.headers["x-request-id"]
    assert captured[-1][1]["endpoint"] == "/failure"
    assert len(captured) == 1
    client.get("/unavailable")
    assert len(captured) == 2
    client.get("/denied")
    client.get("/missing")
    assert len(captured) == 2
    for code in (400, 401, 403, 404, 409, 422, 429):
        assert client.get(f"/expected/{code}").status_code == code
    assert len(captured) == 2
    client.get("/admin/imports/private-value?token=never-show-this")
    assert captured[-1][0][:2] == ("Import", "IMPORT")
    assert captured[-1][1]["endpoint"] == "/admin/imports/{batch_id}"
    assert "private-value" not in str(captured[-1][1])
