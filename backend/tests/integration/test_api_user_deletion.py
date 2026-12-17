# Modified for the Nova BI demo edition. See NOTICE.
"""Полное удаление пользователя через Admin API (D148).

Проверяется главное обещание операции: учётной записи больше нет и войти под ней нельзя, а
история и аудит остались читаемыми — автор виден по снимку, а не превращается в «CLI».
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    auth_settings,
    create_session,
    create_user,
    email,
)
from tests.integration.conftest import truncate_business_tables

USERS = "/api/v1/admin/users"
COOKIE = "nova_bi_session"


@pytest.fixture
def http(auth_db: Engine) -> Iterator[TestClient]:
    # Тест заводит собственные загрузки: они не должны пересекаться с чужими строками.
    truncate_business_tables(auth_db)
    settings = auth_settings()
    app.dependency_overrides[get_engine] = lambda: auth_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        truncate_business_tables(auth_db)


def call(client: TestClient, method: str, path: str, token: str | None, **kwargs: Any) -> Response:
    client.cookies.clear()
    if token is not None:
        client.cookies.set(COOKIE, token)
    if method != "GET":
        kwargs["headers"] = {**CSRF_HEADERS, **kwargs.get("headers", {})}
    try:
        return client.request(method, path, **kwargs)
    finally:
        client.cookies.clear()


def scalar(engine: Engine, sql: str, **params: Any) -> Any:
    with engine.connect() as connection:
        return connection.execute(text(sql), params).scalar_one()


def test_delete_removes_the_account_and_keeps_history(http: TestClient, auth_db: Engine) -> None:
    admin_id = create_user(auth_db, email("delete-admin"), roles=("ADMIN",))
    token = create_session(auth_db, admin_id)
    victim_address = email("delete-victim")
    victim_id = create_user(auth_db, victim_address, roles=("USER",), full_name="Уходящий")
    victim_token = create_session(auth_db, victim_id)
    with auth_db.begin() as connection:
        batch_id = connection.execute(
            text(
                "INSERT INTO import_batch "
                "(dataset_type, year, version_no, period_from, period_to, file_name, "
                " file_sha256, uploaded_by, applied_by) "
                "VALUES ('FIN_FACT', 2026, 1, 202601, 202601, 'факт.xlsx', :sha, :user, :user) "
                "RETURNING batch_id"
            ),
            {"sha": "a" * 64, "user": victim_id},
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO audit_log (user_id, action, entity, entity_id) "
                "VALUES (:user, 'IMPORT_APPLIED', 'import_batch', :entity)"
            ),
            {"user": victim_id, "entity": str(batch_id)},
        )

    response = call(
        http, "DELETE", f"{USERS}/{victim_id}", token, json={"confirmation": victim_address}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["user_id"], body["email"], body["full_name"]) == (
        victim_id,
        victim_address,
        "Уходящий",
    )
    assert body["revoked_sessions"] == 1 and body["removed_roles"] == 1
    # Учётной записи нет: ни строки, ни ролей, ни сессий.
    assert scalar(auth_db, "SELECT count(*) FROM app_user WHERE user_id = :id", id=victim_id) == 0
    assert scalar(auth_db, "SELECT count(*) FROM user_role WHERE user_id = :id", id=victim_id) == 0
    assert (
        scalar(auth_db, "SELECT count(*) FROM user_session WHERE user_id = :id", id=victim_id) == 0
    )
    # Войти по прежней cookie невозможно.
    assert call(http, "GET", "/api/v1/auth/me", victim_token).status_code == 401
    # История загрузки осталась, и автор читается по снимку, а не выглядит как CLI.
    listed = call(http, "GET", "/api/v1/admin/imports?limit=50&offset=0", token).json()["items"]
    row = next(item for item in listed if item["batch_id"] == batch_id)
    assert row["created_by"] == victim_address
    details = call(http, "GET", f"/api/v1/admin/imports/{batch_id}", token).json()
    assert details["applied_by"] == victim_address
    # Аудит пережил удаление: и событие пользователя, и его прежние события.
    with auth_db.connect() as connection:
        events = {
            (row.action, row.user_email)
            for row in connection.execute(
                text("SELECT action, user_email, user_id FROM audit_log ORDER BY id")
            )
        }
    assert ("IMPORT_APPLIED", victim_address) in events
    assert any(action == "USER_DELETED" for action, _ in events)
    payload = scalar(
        auth_db,
        "SELECT payload FROM audit_log WHERE action = 'USER_DELETED' ORDER BY id DESC LIMIT 1",
    )
    assert payload["email"] == victim_address and payload["full_name"] == "Уходящий"


def test_repeated_delete_reports_missing_user(http: TestClient, auth_db: Engine) -> None:
    admin_id = create_user(auth_db, email("delete-admin-2"), roles=("ADMIN",))
    token = create_session(auth_db, admin_id)
    address = email("delete-twice")
    victim_id = create_user(auth_db, address)

    first = call(http, "DELETE", f"{USERS}/{victim_id}", token, json={"confirmation": address})
    second = call(http, "DELETE", f"{USERS}/{victim_id}", token, json={"confirmation": address})

    assert first.status_code == 200
    assert second.status_code == 404
    assert second.json()["error"]["code"] == "USER_NOT_FOUND"


def test_confirmation_must_match_the_email(http: TestClient, auth_db: Engine) -> None:
    admin_id = create_user(auth_db, email("delete-admin-3"), roles=("ADMIN",))
    token = create_session(auth_db, admin_id)
    victim_id = create_user(auth_db, email("delete-mismatch"))

    response = call(
        http, "DELETE", f"{USERS}/{victim_id}", token, json={"confirmation": "не тот адрес"}
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "DELETE_CONFIRMATION_MISMATCH"
    assert scalar(auth_db, "SELECT count(*) FROM app_user WHERE user_id = :id", id=victim_id) == 1


def test_admin_cannot_delete_self(http: TestClient, auth_db: Engine) -> None:
    address = email("delete-self")
    admin_id = create_user(auth_db, address, roles=("ADMIN",))
    token = create_session(auth_db, admin_id)

    response = call(http, "DELETE", f"{USERS}/{admin_id}", token, json={"confirmation": address})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CANNOT_DELETE_SELF"
    assert scalar(auth_db, "SELECT count(*) FROM app_user WHERE user_id = :id", id=admin_id) == 1


def test_last_active_admin_cannot_be_deleted(http: TestClient, auth_db: Engine) -> None:
    actor_id = create_user(auth_db, email("delete-actor"), roles=("ADMIN",))
    token = create_session(auth_db, actor_id)
    other_address = email("delete-other-admin")
    other_id = create_user(auth_db, other_address, roles=("ADMIN",))
    # Исполнитель перестаёт быть активным администратором: удаление второго оставило бы ноль.
    with auth_db.begin() as connection:
        connection.execute(
            text("UPDATE app_user SET is_active = false WHERE user_id = :id"), {"id": actor_id}
        )

    response = call(
        http, "DELETE", f"{USERS}/{other_id}", token, json={"confirmation": other_address}
    )

    assert response.status_code in (401, 403, 409), response.text
    assert scalar(auth_db, "SELECT count(*) FROM app_user WHERE user_id = :id", id=other_id) == 1


def test_only_admin_may_delete(http: TestClient, auth_db: Engine) -> None:
    user_id = create_user(auth_db, email("delete-plain-user"))
    user_token = create_session(auth_db, user_id)
    address = email("delete-target")
    target_id = create_user(auth_db, address)

    response = call(
        http, "DELETE", f"{USERS}/{target_id}", user_token, json={"confirmation": address}
    )

    assert response.status_code == 403
    assert scalar(auth_db, "SELECT count(*) FROM app_user WHERE user_id = :id", id=target_id) == 1
