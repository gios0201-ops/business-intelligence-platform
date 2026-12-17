# Modified for the Nova BI demo edition. See NOTICE.
"""Вход по одноразовому коду и серверные сессии (D60–D62).

Правила:

* код получает только заранее заведённый активный пользователь из разрешённого домена;
  саморегистрации нет. Остальные запросы молча игнорируются — наружу ответ одинаковый;
* действителен только последний код пользователя: выпуск нового аннулирует прежние;
* пауза между запросами и часовой лимит считаются по истории `auth_otp` в БД;
* проверка кода блокирует его строку (`FOR UPDATE`), поэтому один код нельзя применить
  дважды даже параллельно; неверная попытка увеличивает счётчик, на лимите код аннулируется;
* сессия фиксированной длительности; токен уходит только в cookie, в БД — его SHA-256;
* проверка сессии — один SQL-запрос: сессия, пользователь и роли вместе.

Все отметки времени — UTC с часовым поясом; источник времени подменяется в тестах.
"""

import logging
from collections.abc import Callable, Set
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import Connection, Engine, text

from app.core import metrics
from app.core.config import Settings
from app.demo import GUEST, demo_enabled
from app.services.auth.audit import write_audit
from app.services.auth.emails import is_domain_allowed, mask_email
from app.services.auth.errors import InvalidOrExpiredCodeError
from app.services.auth.tokens import (
    generate_otp,
    generate_session_token,
    hash_otp,
    is_well_formed_session_token,
    session_token_digest,
    verify_otp,
)

logger = logging.getLogger(__name__)

AUTH_METHOD_OTP: Final = "OTP"
MAX_USER_AGENT_LENGTH: Final = 512

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class AuthPrincipal:
    """Аутентифицированный пользователь запроса. `user_id` — только для внутреннего кода."""

    user_id: int
    email: str
    full_name: str | None
    roles: frozenset[str]
    session_expires_at: datetime

    def has_any_role(self, roles: Set[str]) -> bool:
        return not self.roles.isdisjoint(roles)


@dataclass(frozen=True, slots=True)
class PendingCode:
    """Выпущенный код, который нужно доставить после фиксации транзакции."""

    email: str
    code: str
    expires_in: timedelta


@dataclass(frozen=True, slots=True)
class LoginResult:
    """Успешный вход: токен — только для cookie, в ответ API не попадает."""

    session_token: str
    principal: AuthPrincipal


# --- ключ HMAC ---------------------------------------------------------------------------

# Только для APP_ENV=test: детерминированный ключ тестовой инфраструктуры. Не секрет и никогда
# не применяется в development и production — там ключ обязателен в настройках.
TEST_ONLY_OTP_HMAC_KEY: Final = b"nova-bi/test-only-otp-hmac-key/not-a-secret"


def resolve_otp_hmac_secret(settings: Settings) -> bytes:
    """Ключ HMAC из окружения. Новый ключ не создаётся: он должен переживать перезапуск."""
    if settings.auth_otp_hmac_secret is not None:
        return settings.auth_otp_hmac_secret.get_secret_value().encode("utf-8")
    if settings.app_env == "test":
        return TEST_ONLY_OTP_HMAC_KEY
    raise RuntimeError(f"AUTH_OTP_HMAC_SECRET is required when APP_ENV={settings.app_env}")


# --- запросы ------------------------------------------------------------------------------

_PRINCIPAL_BY_TOKEN = text(
    "SELECT u.user_id, u.email, u.full_name, s.expires_at, s.auth_method, "
    "       coalesce(array_agg(r.code ORDER BY r.code) FILTER (WHERE r.code IS NOT NULL), "
    "                '{}') AS roles "
    "FROM user_session s "
    "JOIN app_user u ON u.user_id = s.user_id "
    "LEFT JOIN user_role ur ON ur.user_id = u.user_id "
    "LEFT JOIN role r ON r.role_id = ur.role_id "
    "WHERE s.token_hash = :token_hash AND s.revoked_at IS NULL "
    "  AND s.expires_at > :now AND u.is_active "
    "GROUP BY u.user_id, s.session_id"
)


class AuthService:
    def __init__(
        self,
        engine: Engine,
        settings: Settings,
        *,
        clock: Clock = utc_now,
        otp_hmac_secret: bytes | None = None,
    ) -> None:
        self._engine = engine
        self._settings = settings
        self._clock = clock
        self._secret = otp_hmac_secret or resolve_otp_hmac_secret(settings)
        self._allowed_domains = settings.allowed_email_domains

    # --- выпуск кода ----------------------------------------------------------------------

    def request_code(self, email: str) -> PendingCode | None:
        """Выпускает код, если пользователь вправе его получить. Иначе — `None` без причины."""
        masked = mask_email(email)
        if not is_domain_allowed(email, self._allowed_domains):
            logger.info("OTP request ignored for %s: domain not allowed", masked)
            metrics.OTP_REQUESTS.labels(outcome="ignored").inc()
            hash_otp(self._secret, email="dummy@domain.test", code="000000")
            return None

        now = self._clock()
        settings = self._settings
        with self._engine.begin() as connection:
            # Блокировка строки пользователя сериализует параллельные запросы кода.
            user = connection.execute(
                text("SELECT user_id FROM app_user WHERE email = :email AND is_active FOR UPDATE"),
                {"email": email},
            ).one_or_none()
            if user is None:
                logger.info("OTP request ignored for %s: no active user", masked)
                metrics.OTP_REQUESTS.labels(outcome="ignored").inc()
                hash_otp(self._secret, email="dummy@domain.test", code="000000")
                return None

            history = connection.execute(
                text(
                    "SELECT max(created_at) AS last_created_at, "
                    "       count(*) FILTER (WHERE created_at > :hour_ago) AS last_hour "
                    "FROM auth_otp WHERE email = :email"
                ),
                {"email": email, "hour_ago": now - timedelta(hours=1)},
            ).one()
            cooldown = timedelta(seconds=settings.auth_otp_resend_cooldown_seconds)
            if history.last_created_at is not None and history.last_created_at > now - cooldown:
                logger.info("OTP request throttled for %s: resend cooldown", masked)
                metrics.OTP_REQUESTS.labels(outcome="throttled").inc()
                return None
            if history.last_hour >= settings.auth_otp_max_requests_per_hour:
                logger.info("OTP request throttled for %s: hourly limit", masked)
                metrics.OTP_REQUESTS.labels(outcome="throttled").inc()
                return None

            connection.execute(
                text(
                    "UPDATE auth_otp SET invalidated_at = :now "
                    "WHERE email = :email AND consumed_at IS NULL AND invalidated_at IS NULL"
                ),
                {"email": email, "now": now},
            )
            code = generate_otp()
            expires_in = timedelta(seconds=settings.auth_otp_ttl_seconds)
            connection.execute(
                text(
                    "INSERT INTO auth_otp (email, code_hash, created_at, expires_at) "
                    "VALUES (:email, :code_hash, :created_at, :expires_at)"
                ),
                {
                    "email": email,
                    "code_hash": hash_otp(self._secret, email=email, code=code),
                    "created_at": now,
                    "expires_at": now + expires_in,
                },
            )
            write_audit(
                connection,
                occurred_at=now,
                action="OTP_REQUESTED",
                entity="app_user",
                entity_id=user.user_id,
                user_id=user.user_id,
            )
        logger.info("OTP issued for %s", masked)
        metrics.OTP_REQUESTS.labels(outcome="issued").inc()
        return PendingCode(email=email, code=code, expires_in=expires_in)

    # --- проверка кода ----------------------------------------------------------------------

    def verify_code(self, email: str, code: str, *, user_agent: str | None = None) -> LoginResult:
        """Проверяет код и открывает сессию. Любой отказ — `InvalidOrExpiredCodeError`."""
        masked = mask_email(email)
        if not is_domain_allowed(email, self._allowed_domains):
            logger.info("Login failed for %s: domain not allowed", masked)
            metrics.OTP_VERIFICATIONS.labels(outcome=metrics.FAILURE).inc()
            raise InvalidOrExpiredCodeError

        now = self._clock()
        settings = self._settings
        result: LoginResult | None = None
        with self._engine.begin() as connection:
            otp = connection.execute(
                text(
                    "SELECT otp_id, code_hash, expires_at, attempts FROM auth_otp "
                    "WHERE email = :email AND consumed_at IS NULL AND invalidated_at IS NULL "
                    "ORDER BY created_at DESC, otp_id DESC LIMIT 1 FOR UPDATE"
                ),
                {"email": email},
            ).one_or_none()
            user = connection.execute(
                text(
                    "SELECT u.user_id, u.full_name, "
                    "       coalesce(array_agg(r.code ORDER BY r.code) "
                    "                FILTER (WHERE r.code IS NOT NULL), '{}') AS roles "
                    "FROM app_user u "
                    "LEFT JOIN user_role ur ON ur.user_id = u.user_id "
                    "LEFT JOIN role r ON r.role_id = ur.role_id "
                    "WHERE u.email = :email AND u.is_active GROUP BY u.user_id"
                ),
                {"email": email},
            ).one_or_none()

            failure_reason: str | None = None
            if otp is None:
                failure_reason = "no_active_code"
                self._code_matches(
                    email, code, hash_otp(self._secret, email="dummy@domain.test", code="000000")
                )
            elif otp.expires_at <= now:
                failure_reason = "expired"
            elif otp.attempts >= settings.auth_otp_max_attempts:
                failure_reason = "attempts_exhausted"
                self._invalidate(connection, otp.otp_id, now)
            elif user is None or not self._code_matches(email, code, otp.code_hash):
                failure_reason = "no_active_user" if user is None else "wrong_code"
                attempts = otp.attempts + 1
                connection.execute(
                    text("UPDATE auth_otp SET attempts = :attempts WHERE otp_id = :otp_id"),
                    {"attempts": attempts, "otp_id": otp.otp_id},
                )
                if attempts >= settings.auth_otp_max_attempts:
                    self._invalidate(connection, otp.otp_id, now)
            else:
                result = self._open_session(connection, otp.otp_id, user, email, now, user_agent)

            if failure_reason is not None and user is not None:
                write_audit(
                    connection,
                    occurred_at=now,
                    action="LOGIN_FAILED",
                    entity="app_user",
                    entity_id=user.user_id,
                    user_id=user.user_id,
                    payload={"reason": failure_reason},
                )

        if result is None:
            logger.info("Login failed for %s: %s", masked, failure_reason)
            metrics.OTP_VERIFICATIONS.labels(outcome=metrics.FAILURE).inc()
            raise InvalidOrExpiredCodeError
        logger.info("Login succeeded for %s", masked)
        metrics.OTP_VERIFICATIONS.labels(outcome=metrics.SUCCESS).inc()
        return result

    def _code_matches(self, email: str, code: str, stored: str) -> bool:
        return verify_otp(self._secret, email=email, code=code, stored=stored)

    @staticmethod
    def _invalidate(connection: Connection, otp_id: int, now: datetime) -> None:
        connection.execute(
            text("UPDATE auth_otp SET invalidated_at = :now WHERE otp_id = :otp_id"),
            {"now": now, "otp_id": otp_id},
        )

    def _open_session(
        self,
        connection: Connection,
        otp_id: int,
        user: Any,
        email: str,
        now: datetime,
        user_agent: str | None,
    ) -> LoginResult:
        connection.execute(
            text("UPDATE auth_otp SET consumed_at = :now WHERE otp_id = :otp_id"),
            {"now": now, "otp_id": otp_id},
        )
        connection.execute(
            text("UPDATE app_user SET last_login_at = :now WHERE user_id = :user_id"),
            {"now": now, "user_id": user.user_id},
        )
        token = generate_session_token()
        expires_at = now + timedelta(seconds=self._settings.auth_session_ttl_seconds)
        session_id = connection.execute(
            text(
                "INSERT INTO user_session "
                "(user_id, token_hash, auth_method, created_at, expires_at, user_agent) "
                "VALUES (:user_id, :token_hash, :auth_method, :created_at, :expires_at, "
                "        :user_agent) "
                "RETURNING session_id"
            ),
            {
                "user_id": user.user_id,
                "token_hash": session_token_digest(token),
                "auth_method": AUTH_METHOD_OTP,
                "created_at": now,
                "expires_at": expires_at,
                "user_agent": None if user_agent is None else user_agent[:MAX_USER_AGENT_LENGTH],
            },
        ).scalar_one()
        write_audit(
            connection,
            occurred_at=now,
            action="LOGIN_SUCCESS",
            entity="user_session",
            entity_id=session_id,
            user_id=user.user_id,
            payload={"auth_method": AUTH_METHOD_OTP},
        )
        return LoginResult(
            session_token=token,
            principal=AuthPrincipal(
                user_id=user.user_id,
                email=email,
                full_name=user.full_name,
                roles=frozenset(user.roles),
                session_expires_at=expires_at,
            ),
        )

    # --- сессии -----------------------------------------------------------------------------

    def demo_login(self) -> LoginResult | None:
        """Only issue a short, read-only session on the dedicated local demo."""
        if not demo_enabled(self._settings):
            return None
        now = self._clock()
        expires = now + timedelta(minutes=30)
        token = generate_session_token()
        with self._engine.begin() as conn:
            if not conn.scalar(text("SELECT to_regclass('public.nova_demo_marker')")):
                return None
            user = conn.execute(
                text(
                    "SELECT u.user_id,u.full_name FROM app_user u "
                    "JOIN user_role ur USING(user_id) JOIN role r USING(role_id) "
                    "WHERE u.is_active AND u.email=:email GROUP BY u.user_id "
                    "HAVING count(*)=1 AND min(r.code)='USER'"
                ),
                {"email": GUEST},
            ).one_or_none()
            if user is None:
                return None
            sid = conn.execute(
                text(
                    "INSERT INTO user_session(user_id,token_hash,auth_method,"
                    "created_at,expires_at) "
                    "VALUES (:uid,:digest,'DEV_LOGIN',:now,:expires) RETURNING session_id"
                ),
                {
                    "uid": user.user_id,
                    "digest": session_token_digest(token),
                    "now": now,
                    "expires": expires,
                },
            ).scalar_one()
            write_audit(
                conn,
                occurred_at=now,
                action="LOGIN_SUCCESS",
                entity="user_session",
                entity_id=sid,
                user_id=user.user_id,
                payload={"auth_method": "DEV_LOGIN"},
            )
            return LoginResult(
                session_token=token,
                principal=AuthPrincipal(
                    user_id=user.user_id,
                    email=GUEST,
                    full_name=user.full_name,
                    roles=frozenset({"USER"}),
                    session_expires_at=expires,
                ),
            )

    def authenticate(self, session_token: str) -> AuthPrincipal | None:
        """Пользователь по токену cookie. Один SQL-запрос; без записи в БД."""
        if not is_well_formed_session_token(session_token):
            return None
        with self._engine.connect() as connection:
            row = connection.execute(
                _PRINCIPAL_BY_TOKEN,
                {"token_hash": session_token_digest(session_token), "now": self._clock()},
            ).one_or_none()
        if row is None or not is_domain_allowed(row.email, self._allowed_domains):
            return None
        if row.auth_method == "DEV_LOGIN" and (
            not demo_enabled(self._settings) or row.email != GUEST or set(row.roles) != {"USER"}
        ):
            return None
        return AuthPrincipal(
            user_id=row.user_id,
            email=row.email,
            full_name=row.full_name,
            roles=frozenset(row.roles),
            session_expires_at=row.expires_at.astimezone(UTC),
        )

    def logout(self, session_token: str) -> None:
        """Отзывает сессию, если она действует. Повторный вызов ничего не делает."""
        if not is_well_formed_session_token(session_token):
            return
        now = self._clock()
        with self._engine.begin() as connection:
            row = connection.execute(
                text(
                    "UPDATE user_session SET revoked_at = :now "
                    "WHERE token_hash = :token_hash AND revoked_at IS NULL "
                    "RETURNING session_id, user_id"
                ),
                {"now": now, "token_hash": session_token_digest(session_token)},
            ).one_or_none()
            if row is not None:
                write_audit(
                    connection,
                    occurred_at=now,
                    action="LOGOUT",
                    entity="user_session",
                    entity_id=row.session_id,
                    user_id=row.user_id,
                )
