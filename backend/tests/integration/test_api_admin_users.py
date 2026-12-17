# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `/api/v1/admin/users` (этап 10, D73–D76)."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, event, text

from app.api.v1.admin_users import get_user_service
from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.services.users.errors import LastActiveAdminRequiredError
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    FORBIDDEN_DOMAIN,
    auth_settings,
    create_session,
    create_user,
    email,
)

USERS = "/api/v1/admin/users"
COOKIE = "nova_bi_session"
ITEM_KEYS = ["id", "email", "full_name", "is_active", "roles", "created_at", "last_login_at"]


@dataclass
class AdminHttp:
    client: TestClient
    engine: Engine
    admin_id: int
    admin_token: str

    def call(self, method: str, path: str, token: str | None = None, **kwargs: Any) -> Response:
        self.client.cookies.clear()
        if token is not None:
            self.client.cookies.set(COOKIE, token)
        if method != "GET":
            kwargs["headers"] = {**CSRF_HEADERS, **kwargs.get("headers", {})}
        try:
            return self.client.request(method, path, **kwargs)
        finally:
            self.client.cookies.clear()

    def admin(self, method: str, path: str, **kwargs: Any) -> Response:
        return self.call(method, path, self.admin_token, **kwargs)


@pytest.fixture
def http(auth_db: Engine) -> Iterator[AdminHttp]:
    settings = auth_settings()
    admin_id = create_user(auth_db, email("admin"), roles=("ADMIN",), full_name="Администратор")
    token = create_session(auth_db, admin_id)
    app.dependency_overrides[get_engine] = lambda: auth_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield AdminHttp(client=client, engine=auth_db, admin_id=admin_id, admin_token=token)
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        app.dependency_overrides.pop(get_user_service, None)


def error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert response.headers["cache-control"] == "no-store"


def audit_rows(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT action, entity_id, user_id, payload FROM audit_log "
                    "WHERE entity = 'app_user' ORDER BY id"
                )
            )
        ]


# --- доступ --------------------------------------------------------------------------------


def test_only_admin_can_use_user_management(http: AdminHttp) -> None:
    user = create_user(http.engine, email("reader"), roles=("USER",))
    user_token = create_session(http.engine, user)
    body = {"email": email("x"), "roles": ["USER"]}

    error(http.call("GET", USERS), 401, "AUTH_REQUIRED")
    error(http.call("POST", USERS, json=body), 401, "AUTH_REQUIRED")
    error(http.call("PATCH", f"{USERS}/{user}", json={"full_name": "x"}), 401, "AUTH_REQUIRED")
    error(http.call("GET", USERS, user_token), 403, "FORBIDDEN")
    error(http.call("POST", USERS, user_token, json=body), 403, "FORBIDDEN")
    error(
        http.call("PATCH", f"{USERS}/{user}", user_token, json={"full_name": "x"}), 403, "FORBIDDEN"
    )
    assert http.admin("GET", USERS).status_code == 200


# --- список --------------------------------------------------------------------------------


def test_list_contract_pagination_and_filters(http: AdminHttp) -> None:
    create_user(http.engine, email("anna"), roles=("USER",), full_name="Анна")
    create_user(http.engine, email("boris"), roles=(), active=False)

    response = http.admin("GET", USERS, params={"limit": 2, "offset": 0})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    payload = response.json()
    assert (payload["total"], payload["limit"], payload["offset"]) == (3, 2, 0)
    assert [item["email"] for item in payload["items"]] == [email("admin"), email("anna")]
    assert list(payload["items"][1]) == ITEM_KEYS
    assert payload["items"][1]["roles"] == ["USER"]
    inactive = http.admin("GET", USERS, params={"active": "false"}).json()
    assert [(item["email"], item["is_active"], item["roles"]) for item in inactive["items"]] == [
        (email("boris"), False, [])
    ]
    assert http.admin("GET", USERS, params={"q": "АННА"}).json()["total"] == 1


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"active": "maybe"}, {"q": "x" * 201}],
)
def test_list_parameters_are_validated(http: AdminHttp, params: dict[str, Any]) -> None:
    assert http.admin("GET", USERS, params=params).status_code == 422


def test_list_is_three_queries_without_n_plus_one(http: AdminHttp) -> None:
    for index in range(60):
        create_user(http.engine, email(f"bulk{index:02d}"), roles=("USER", "ADMIN"))
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        response = http.admin("GET", USERS)
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    assert response.status_code == 200 and len(response.json()["items"]) == 50
    # Проверка сессии + число пользователей + страница с ролями.
    assert len(statements) == 3


# --- заведение -------------------------------------------------------------------------------


def test_create_user_normalizes_email_and_records_actor(http: AdminHttp) -> None:
    response = http.admin(
        "POST",
        USERS,
        json={
            "email": "  New.User@Example.TEST ",
            "full_name": "  Новый Пользователь ",
            "roles": ["USER"],
        },
    )

    assert response.status_code == 201
    created = response.json()
    assert list(created) == ITEM_KEYS
    assert (created["email"], created["full_name"], created["is_active"], created["roles"]) == (
        "new.user@example.test",
        "Новый Пользователь",
        True,
        ["USER"],
    )
    assert audit_rows(http.engine) == [
        ("USER_CREATED", str(created["id"]), http.admin_id, None),
        ("ROLE_GRANTED", str(created["id"]), http.admin_id, {"role": "USER"}),
    ]


def test_create_admin_and_roleless_user(http: AdminHttp) -> None:
    admin = http.admin("POST", USERS, json={"email": email("second"), "roles": ["ADMIN"]})
    roleless = http.admin(
        "POST", USERS, json={"email": email("empty"), "full_name": " ", "roles": []}
    )

    assert (admin.status_code, admin.json()["roles"]) == (201, ["ADMIN"])
    assert (roleless.status_code, roleless.json()["roles"], roleless.json()["full_name"]) == (
        201,
        [],
        None,
    )


def test_create_errors(http: AdminHttp) -> None:
    create_user(http.engine, email("taken"))

    error(
        http.admin("POST", USERS, json={"email": email("taken"), "roles": ["USER"]}),
        409,
        "USER_ALREADY_EXISTS",
    )
    error(
        http.admin("POST", USERS, json={"email": "TAKEN@example.test", "roles": ["ADMIN"]}),
        409,
        "USER_ALREADY_EXISTS",
    )
    error(
        http.admin(
            "POST", USERS, json={"email": email("out", FORBIDDEN_DOMAIN), "roles": ["USER"]}
        ),
        400,
        "EMAIL_DOMAIN_NOT_ALLOWED",
    )
    for body in (
        {"email": email("role"), "roles": ["OWNER"]},
        {"email": email("role"), "roles": "USER"},
        {"email": email("role")},
        {"email": "not-an-email", "roles": ["USER"]},
        {"email": email("role"), "roles": ["USER"], "is_active": False},
        {"email": email("role"), "roles": ["USER"], "full_name": "x" * 201},
    ):
        assert http.admin("POST", USERS, json=body).status_code == 422, body
    with http.engine.connect() as connection:
        emails = (
            connection.execute(text("SELECT email FROM app_user ORDER BY email")).scalars().all()
        )
    assert emails == [email("admin"), email("taken")]


# --- изменение ---------------------------------------------------------------------------------


def test_patch_fields_and_semantics(http: AdminHttp) -> None:
    target = create_user(http.engine, email("target"), roles=("USER",), full_name="Имя")
    path = f"{USERS}/{target}"

    renamed = http.admin("PATCH", path, json={"full_name": "Новое Имя"})
    promoted = http.admin("PATCH", path, json={"roles": ["USER", "ADMIN"]})
    cleared = http.admin("PATCH", path, json={"full_name": None})
    emptied = http.admin("PATCH", path, json={"roles": []})

    assert renamed.json()["full_name"] == "Новое Имя"
    assert promoted.json()["roles"] == ["ADMIN", "USER"]
    assert (cleared.json()["full_name"], cleared.json()["roles"]) == (None, ["ADMIN", "USER"])
    assert emptied.json()["roles"] == []
    assert [row[0] for row in audit_rows(http.engine)] == [
        "USER_NAME_UPDATED",
        "ROLE_GRANTED",
        "USER_NAME_UPDATED",
        "ROLE_REVOKED",
        "ROLE_REVOKED",
    ]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"email": "renamed@example.test"},
        {"is_active": None},
        {"roles": None},
        {"roles": ["OWNER"]},
        {"is_active": "yes"},
        {"unknown": 1},
    ],
)
def test_patch_validation(http: AdminHttp, body: dict[str, Any]) -> None:
    target = create_user(http.engine, email("target"))

    assert http.admin("PATCH", f"{USERS}/{target}", json=body).status_code == 422
    with http.engine.connect() as connection:
        assert connection.execute(
            text("SELECT email FROM app_user WHERE user_id = :id"), {"id": target}
        ).scalar_one() == email("target")


def test_patch_unknown_user_and_invalid_id(http: AdminHttp) -> None:
    error(http.admin("PATCH", f"{USERS}/999999", json={"full_name": "x"}), 404, "USER_NOT_FOUND")
    assert http.admin("PATCH", f"{USERS}/0", json={"full_name": "x"}).status_code == 422
    assert http.admin("PATCH", f"{USERS}/abc", json={"full_name": "x"}).status_code == 422


def test_deletion_requires_an_explicit_confirmation(http: AdminHttp) -> None:
    """Удаление есть (D148), но случайным его не сделать: подтверждение обязательно."""
    target = create_user(http.engine, email("target"))

    assert http.admin("DELETE", f"{USERS}/{target}").status_code == 422
    error(
        http.admin("DELETE", f"{USERS}/{target}", json={"confirmation": "не тот адрес"}),
        400,
        "DELETE_CONFIRMATION_MISMATCH",
    )
    # Учётная запись на месте: отказ ничего не изменил.
    assert http.admin("GET", f"{USERS}?limit=50&offset=0").json()["total"] >= 1


def test_self_access_is_protected(http: AdminHttp) -> None:
    create_user(http.engine, email("other-admin"), roles=("ADMIN",))
    path = f"{USERS}/{http.admin_id}"

    error(http.admin("PATCH", path, json={"is_active": False}), 409, "CANNOT_MODIFY_SELF_ACCESS")
    error(http.admin("PATCH", path, json={"roles": ["USER"]}), 409, "CANNOT_MODIFY_SELF_ACCESS")
    renamed = http.admin("PATCH", path, json={"full_name": "Своё Имя"})
    assert (renamed.status_code, renamed.json()["roles"]) == (200, ["ADMIN"])


def test_last_active_admin_error_is_mapped(http: AdminHttp) -> None:
    class RefusingService:
        def update_user(self, *args: Any) -> Any:
            raise LastActiveAdminRequiredError

    target = create_user(http.engine, email("other-admin"), roles=("ADMIN",))
    app.dependency_overrides[get_user_service] = RefusingService

    response = http.admin("PATCH", f"{USERS}/{target}", json={"is_active": False})

    error(response, 409, "LAST_ACTIVE_ADMIN_REQUIRED")
    assert response.json()["error"]["message"] == "At least one active administrator is required"


# --- сессии ---------------------------------------------------------------------------------------


def test_deactivation_ends_sessions_and_reactivation_requires_new_login(http: AdminHttp) -> None:
    target = create_user(http.engine, email("leaver"), roles=("USER",))
    old_token = create_session(http.engine, target)
    assert http.call("GET", "/api/v1/auth/me", old_token).status_code == 200

    deactivated = http.admin("PATCH", f"{USERS}/{target}", json={"is_active": False})

    assert (deactivated.status_code, deactivated.json()["is_active"]) == (200, False)
    error(http.call("GET", "/api/v1/auth/me", old_token), 401, "AUTH_REQUIRED")
    error(
        http.call("GET", "/api/v1/dashboard", old_token, params={"year": 2025}),
        401,
        "AUTH_REQUIRED",
    )

    reactivated = http.admin("PATCH", f"{USERS}/{target}", json={"is_active": True})

    assert (reactivated.json()["is_active"], reactivated.json()["roles"]) == (True, ["USER"])
    error(http.call("GET", "/api/v1/auth/me", old_token), 401, "AUTH_REQUIRED")
    fresh_token = create_session(http.engine, target)
    assert http.call("GET", "/api/v1/auth/me", fresh_token).status_code == 200
    assert [row[0] for row in audit_rows(http.engine)] == ["USER_DEACTIVATED", "USER_ACTIVATED"]


def test_role_change_applies_to_existing_session(http: AdminHttp) -> None:
    target = create_user(http.engine, email("promoted"), roles=("USER",))
    token = create_session(http.engine, target)
    error(http.call("GET", USERS, token), 403, "FORBIDDEN")

    http.admin("PATCH", f"{USERS}/{target}", json={"roles": ["USER", "ADMIN"]})
    assert http.call("GET", USERS, token).status_code == 200
    assert http.call("GET", "/api/v1/auth/me", token).json()["user"]["roles"] == ["ADMIN", "USER"]

    http.admin("PATCH", f"{USERS}/{target}", json={"roles": ["USER"]})
    error(http.call("GET", USERS, token), 403, "FORBIDDEN")
    assert http.call("GET", "/api/v1/auth/me", token).json()["user"]["roles"] == ["USER"]

    http.admin("PATCH", f"{USERS}/{target}", json={"roles": []})
    assert http.call("GET", "/api/v1/auth/me", token).status_code == 200
    error(http.call("GET", "/api/v1/dashboard", token, params={"year": 2025}), 403, "FORBIDDEN")


# --- безопасность ответов ------------------------------------------------------------------------


def test_responses_do_not_expose_authentication_data(http: AdminHttp) -> None:
    target = create_user(http.engine, email("target"), roles=("USER",))
    target_token = create_session(http.engine, target)
    responses = [
        http.admin("GET", USERS),
        http.admin("POST", USERS, json={"email": email("created"), "roles": ["USER"]}),
        http.admin("PATCH", f"{USERS}/{target}", json={"is_active": False}),
    ]
    with http.engine.connect() as connection:
        hashes = connection.execute(text("SELECT token_hash FROM user_session")).scalars().all()

    for response in responses:
        body = response.text.lower()
        for fragment in (
            "token",
            "hash",
            "otp",
            "session",
            "password",
            "secret",
            "audit",
            "created_by",
        ):
            assert fragment not in body, fragment
        assert http.admin_token.lower() not in body and target_token.lower() not in body
        assert not any(value in response.text for value in hashes)


def test_openapi_documents_admin_users(http: AdminHttp) -> None:
    schema = http.call("GET", "/api/openapi.json").json()
    paths = schema["paths"]

    assert set(paths[USERS]) == {"get", "post"}
    assert set(paths[f"{USERS}/{{user_id}}"]) == {"patch", "delete"}
    assert set(paths[f"{USERS}/{{user_id}}"]["patch"]["responses"]) >= {
        "200",
        "401",
        "403",
        "404",
        "409",
        "422",
    }
    assert set(paths[USERS]["post"]["responses"]) >= {"201", "400", "401", "403", "409", "422"}
    codes = set(schema["components"]["schemas"]["ErrorDetail"]["properties"]["code"]["enum"])
    assert codes >= {
        "CSRF_FAILED",
        "USER_NOT_FOUND",
        "USER_ALREADY_EXISTS",
        "EMAIL_DOMAIN_NOT_ALLOWED",
        "CANNOT_MODIFY_SELF_ACCESS",
        "LAST_ACTIVE_ADMIN_REQUIRED",
    }
    assert list(schema["components"]["schemas"]["AdminUser"]["properties"]) == ITEM_KEYS
