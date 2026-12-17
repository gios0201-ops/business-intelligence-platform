"""Помощники тестов аутентификации (этап 8).

Адреса — только в зарезервированном домене `example.test`; реальные адреса и домены
в тестах не используются. Время управляется `FakeClock`, без ожиданий.
"""

import hashlib
import secrets
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

from pydantic import SecretStr
from sqlalchemy import Connection, Engine, text

from app.core.config import Settings

TEST_DOMAIN: Final = "example.test"
OTHER_ALLOWED_DOMAIN: Final = "allowed.test"
FORBIDDEN_DOMAIN: Final = "forbidden.test"
TEST_OTP_SECRET: Final = "test-only-otp-hmac-secret-0123456789abcdef"
# TestClient обращается к приложению как `http://testserver`: это и есть доверенный origin тестов.
TEST_ORIGIN: Final = "http://testserver"
CSRF_HEADERS: Final = {"Origin": TEST_ORIGIN, "X-CSRF-Protection": "1"}
START: Final = datetime(2026, 9, 14, 9, 0, tzinfo=UTC)
AUTH_ACTIONS: Final = (
    "OTP_REQUESTED",
    "LOGIN_SUCCESS",
    "LOGIN_FAILED",
    "LOGOUT",
    "USER_CREATED",
    "ROLE_GRANTED",
    "ROLE_REVOKED",
    "USER_ACTIVATED",
    "USER_DEACTIVATED",
    "USER_NAME_UPDATED",
)


def email(local: str, domain: str = TEST_DOMAIN) -> str:
    return f"{local}@{domain}"


def auth_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "auth_allowed_domains": f"{TEST_DOMAIN},{OTHER_ALLOWED_DOMAIN}",
        "auth_otp_hmac_secret": SecretStr(TEST_OTP_SECRET),
        "app_trusted_origins": TEST_ORIGIN,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class FakeClock:
    """Управляемое время UTC для сервиса входа."""

    def __init__(self, start: datetime = START) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@dataclass
class RecordingSender:
    """Отправитель кода для тестов: запоминает письма вместо отправки."""

    sent: list[tuple[str, str, timedelta]] = field(default_factory=list)

    def send_code(self, email: str, code: str, expires_in: timedelta) -> None:
        self.sent.append((email, code, expires_in))

    @property
    def last_code(self) -> str:
        return self.sent[-1][1]


def create_user(
    engine: Engine | Connection,
    address: str,
    *,
    roles: Iterable[str] = ("USER",),
    active: bool = True,
    full_name: str | None = None,
) -> int:
    def run(connection: Connection) -> int:
        user_id = connection.execute(
            text(
                "INSERT INTO app_user (email, full_name, is_active) "
                "VALUES (:email, :full_name, :active) RETURNING user_id"
            ),
            {"email": address, "full_name": full_name, "active": active},
        ).scalar_one()
        for role in roles:
            connection.execute(
                text(
                    "INSERT INTO user_role (user_id, role_id) "
                    "SELECT :user_id, role_id FROM role WHERE code = :code"
                ),
                {"user_id": user_id, "code": role},
            )
        return int(user_id)

    if isinstance(engine, Connection):
        return run(engine)
    with engine.begin() as connection:
        return run(connection)


def create_session(
    engine: Engine,
    user_id: int,
    *,
    created_at: datetime | None = None,
    ttl: timedelta = timedelta(days=3),
    revoked: bool = False,
) -> str:
    """Сессия напрямую в БД, минуя вход: для проверки защиты маршрутов."""
    token = secrets.token_urlsafe(32)
    created = created_at or datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO user_session "
                "(user_id, token_hash, auth_method, created_at, expires_at, revoked_at) "
                "VALUES (:user_id, :token_hash, 'OTP', :created_at, :expires_at, :revoked_at)"
            ),
            {
                "user_id": user_id,
                "token_hash": hashlib.sha256(token.encode()).hexdigest(),
                "created_at": created,
                "expires_at": created + ttl,
                "revoked_at": created if revoked else None,
            },
        )
    return token


def set_user_active(engine: Engine, user_id: int, active: bool) -> None:
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE app_user SET is_active = :active WHERE user_id = :user_id"),
            {"active": active, "user_id": user_id},
        )


def delete_auth_data(engine: Engine) -> None:
    """Удаляет пользователей, коды и сессии тестов. Справочник ролей не трогает."""
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM user_session"))
        connection.execute(text("DELETE FROM auth_otp"))
        connection.execute(text("DELETE FROM user_role"))
        connection.execute(
            text("DELETE FROM audit_log WHERE user_id IS NOT NULL OR action = ANY(:actions)"),
            {"actions": list(AUTH_ACTIONS)},
        )
        # Настройка, записанная тестом от имени пользователя, ссылалась бы на него: строки
        # из миграции 0007 оставлены — у них автора нет.
        connection.execute(text("DELETE FROM app_setting WHERE updated_by IS NOT NULL"))
        connection.execute(text("DELETE FROM app_user"))
