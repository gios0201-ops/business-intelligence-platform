# Modified for the Nova BI demo edition. See NOTICE.
"""Настройки приложения из переменных окружения."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

from app.core.origins import normalize_origin

MEGABYTE = 1024 * 1024

# Разрешённые домены email подтверждены бизнесом (D18.b-1). Это явный список, а не признак
# «корпоративности» домена.
CONFIRMED_ALLOWED_DOMAINS = "demo.test,nova.test,team.test"
MIN_OTP_HMAC_SECRET_LENGTH = 32
# Порт SMTPS: соединение начинается сразу с TLS, а SmtpOtpSender умеет только STARTTLS (D110).
SMTP_IMPLICIT_TLS_PORT = 465
_DOMAIN_PATTERN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_COOKIE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Settings(BaseSettings):
    """Конфигурация backend.

    Значения берутся только из окружения процесса; файл .env читает Docker Compose.
    """

    # Ошибки валидации попадают в журнал при старте: входные значения (пароли, ключи) в них
    # не выводятся.
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    app_env: Literal["development", "test", "production"] = "development"

    # Журналирование (D101): production по умолчанию пишет JSON-строки для сборщика логов,
    # development — читаемый текст. Значение `auto` выбирается по APP_ENV.
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["auto", "json", "text"] = "auto"

    # Полный URL подключения имеет приоритет; иначе URL собирается из POSTGRES_*.
    database_url: SecretStr | None = None
    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_db: str | None = None
    postgres_user: str | None = None
    postgres_password: SecretStr | None = None

    dev_login_enabled: bool = False
    dev_admin_email: str | None = None

    # Точные origin, с которых принимаются изменяющие запросы API (D71, D72). Не выводятся из
    # Host / X-Forwarded-*: доверенный прокси не настроен (D20).
    app_trusted_origins: str = ""

    # Топология production (D109). `edge-https` (по умолчанию): HTTPS завершает внешний прокси,
    # cookie только Secure, origin только https. `direct-http`: осознанный внутренний режим без
    # TLS — клиенты локальной сети обращаются к Nginx проекта напрямую по HTTP; только в нём
    # production допускает http-origin и cookie без Secure.
    deployment_topology: Literal["edge-https", "direct-http"] = "edge-https"

    # Хранилище оригиналов загруженных файлов: каталог монтируется как Docker volume,
    # в БД хранится только относительный ключ (import_batch.stored_path).
    import_storage_dir: Path = Path("/var/lib/nova-bi/uploads")
    import_max_file_size_mb: int = 25
    import_max_rows: int = 50_000
    import_max_uncompressed_size_mb: int = 150

    # --- аутентификация (этап 8) ---------------------------------------------------------
    auth_otp_ttl_seconds: int = 600
    auth_otp_max_attempts: int = 5
    auth_otp_resend_cooldown_seconds: int = 60
    auth_otp_max_requests_per_hour: int = 5
    auth_session_ttl_seconds: int = 259_200
    # Ключ HMAC для хэшей одноразовых кодов. Только из окружения, в Git не хранится.
    # Обязателен в development и production: ключ должен быть стабилен между перезапусками,
    # иначе выпущенные коды перестанут проверяться. Без него допускается только APP_ENV=test.
    auth_otp_hmac_secret: SecretStr | None = None
    auth_cookie_name: str = "nova_bi_session"
    auth_cookie_secure: bool = False
    auth_mail_provider: Literal["console", "smtp"] = "console"
    auth_allowed_domains: str = CONFIRMED_ALLOWED_DOMAINS

    # SMTP (D18.b-2 — параметры не подтверждены; значения задаются только окружением).
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_starttls: bool = True
    smtp_tls_verify: bool = True

    @field_validator(
        "database_url",
        "postgres_db",
        "postgres_user",
        "postgres_password",
        "dev_admin_email",
        "auth_otp_hmac_secret",
        "smtp_host",
        "smtp_port",
        "smtp_username",
        "smtp_password",
        "smtp_from",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator(
        "import_max_file_size_mb",
        "import_max_rows",
        "import_max_uncompressed_size_mb",
    )
    @classmethod
    def _must_be_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("import limits must be positive")
        return value

    @field_validator(
        "auth_otp_ttl_seconds",
        "auth_otp_max_attempts",
        "auth_otp_resend_cooldown_seconds",
        "auth_otp_max_requests_per_hour",
        "auth_session_ttl_seconds",
    )
    @classmethod
    def _auth_limits_must_be_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("authentication limits must be positive")
        return value

    @field_validator("auth_otp_hmac_secret")
    @classmethod
    def _secret_must_be_long_enough(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < MIN_OTP_HMAC_SECRET_LENGTH:
            raise ValueError(
                f"AUTH_OTP_HMAC_SECRET must be at least {MIN_OTP_HMAC_SECRET_LENGTH} characters"
            )
        return value

    @field_validator("auth_cookie_name")
    @classmethod
    def _cookie_name_format(cls, value: str) -> str:
        if not _COOKIE_NAME_PATTERN.fullmatch(value):
            raise ValueError("AUTH_COOKIE_NAME must contain only letters, digits, '_' or '-'")
        return value

    @field_validator("auth_allowed_domains")
    @classmethod
    def _allowed_domains_format(cls, value: str) -> str:
        domains = [item.strip().lower() for item in value.split(",") if item.strip()]
        invalid = [domain for domain in domains if not _DOMAIN_PATTERN.fullmatch(domain)]
        if invalid:
            raise ValueError(f"AUTH_ALLOWED_DOMAINS contains invalid domains: {', '.join(invalid)}")
        if not domains:
            # Fail closed: пустой список не означает «любой домен».
            raise ValueError("AUTH_ALLOWED_DOMAINS must list at least one domain")
        return ",".join(domains)

    @field_validator("app_trusted_origins")
    @classmethod
    def _trusted_origins_format(cls, value: str) -> str:
        normalized: list[str] = []
        for item in value.split(","):
            if not item.strip():
                continue
            try:
                origin = normalize_origin(item)
            except ValueError as exc:
                raise ValueError(f"APP_TRUSTED_ORIGINS contains an invalid origin: {exc}") from exc
            if origin not in normalized:
                normalized.append(origin)
        return ",".join(normalized)

    @property
    def trusted_origins(self) -> frozenset[str]:
        """Нормализованные доверенные origin; пустое множество — изменяющие запросы запрещены."""
        return frozenset(origin for origin in self.app_trusted_origins.split(",") if origin)

    @property
    def import_max_file_size_bytes(self) -> int:
        return self.import_max_file_size_mb * MEGABYTE

    @property
    def import_max_uncompressed_size_bytes(self) -> int:
        return self.import_max_uncompressed_size_mb * MEGABYTE

    @property
    def allowed_email_domains(self) -> frozenset[str]:
        """Разрешённые домены email (D18.b-1); список не бывает пустым."""
        return frozenset(domain for domain in self.auth_allowed_domains.split(",") if domain)

    @property
    def effective_log_format(self) -> str:
        """Формат журнала: `auto` → json в production, текст в остальных окружениях."""
        if self.log_format != "auto":
            return self.log_format
        return "json" if self.app_env == "production" else "text"

    @model_validator(mode="after")
    def _forbid_dev_login_in_production(self) -> "Settings":
        # D18.a: временный dev-login не должен быть доступен в production.
        if self.app_env == "production" and self.dev_login_enabled:
            raise ValueError("DEV_LOGIN_ENABLED must be false when APP_ENV=production")
        return self

    @model_validator(mode="after")
    def _authentication_safeguards(self) -> "Settings":
        """Backend не стартует с небезопасной или нестабильной конфигурацией входа (D64)."""
        problems: list[str] = []
        if self.app_env != "test" and self.auth_otp_hmac_secret is None:
            problems.append(f"AUTH_OTP_HMAC_SECRET is required when APP_ENV={self.app_env}")
        if self.auth_mail_provider == "smtp":
            # Ограничения самого отправителя — в любом окружении, где он используется.
            problems.extend(self._smtp_transport_problems())
        if self.app_env != "production":
            if problems:
                raise ValueError("Unsafe authentication settings: " + "; ".join(problems))
            return self
        direct_http = self.deployment_topology == "direct-http"
        # direct-http допускает и https-источник (D164): перед приложением может стоять
        # внешняя точка входа, которая терминирует TLS сама (туннель, реверс-прокси
        # провайдера) и ходит в него по http. Список источников всё равно явный и без
        # подстановочных знаков — их отвергает normalize_origin.
        if direct_http and self.auth_cookie_secure:
            # Браузер не сохраняет Secure-cookie, полученную по HTTP: вход бы молча не работал.
            problems.append("AUTH_COOKIE_SECURE must be false when DEPLOYMENT_TOPOLOGY=direct-http")
        elif not direct_http and not self.auth_cookie_secure:
            problems.append("AUTH_COOKIE_SECURE must be true")
        if self.auth_mail_provider != "smtp":
            problems.append("AUTH_MAIL_PROVIDER must be smtp (console is development only)")
        elif self.smtp_host is None or self.smtp_port is None or self.smtp_from is None:
            problems.append("SMTP_HOST, SMTP_PORT and SMTP_FROM are required for smtp provider")
        if not self.trusted_origins:
            problems.append("APP_TRUSTED_ORIGINS is required")
        elif not direct_http and any(
            not origin.startswith("https://") for origin in self.trusted_origins
        ):
            # У edge-https нет причин доверять http-источнику: cookie там Secure, и браузер
            # по http её даже не отправит — такой origin означал бы ошибку настройки.
            problems.append("APP_TRUSTED_ORIGINS must contain only https origins")
        if problems:
            raise ValueError("Unsafe authentication settings: " + "; ".join(problems))
        return self

    def _smtp_transport_problems(self) -> list[str]:
        """SMTP-транспорт, который умеет SmtpOtpSender (D110): STARTTLS до AUTH, без SMTPS."""
        problems: list[str] = []
        if self.smtp_port == SMTP_IMPLICIT_TLS_PORT:
            # Иначе отправка молча упиралась бы в таймаут: сервер ждёт TLS с первого байта.
            problems.append(
                "SMTP_PORT 465 requires implicit TLS, which is not supported; "
                "use port 587 with SMTP_STARTTLS=true"
            )
        has_username = self.smtp_username is not None
        has_password = self.smtp_password is not None
        if has_username != has_password:
            problems.append("SMTP_USERNAME and SMTP_PASSWORD must be set together")
        elif has_username and not self.smtp_starttls:
            # Сервер может предложить AUTH до шифрования: пароль ушёл бы открытым текстом.
            problems.append(
                "SMTP_STARTTLS must be true when SMTP_USERNAME and SMTP_PASSWORD are set"
            )
        return problems

    def sqlalchemy_url(self) -> str | URL:
        """URL подключения SQLAlchemy; пароль экранируется через URL.create."""
        if self.database_url is not None:
            return self.database_url.get_secret_value()

        missing = [
            name
            for name, value in (
                ("POSTGRES_DB", self.postgres_db),
                ("POSTGRES_USER", self.postgres_user),
                ("POSTGRES_PASSWORD", self.postgres_password),
            )
            if value is None
        ]
        if missing:
            raise RuntimeError(f"Database settings are incomplete: {', '.join(missing)}")

        assert self.postgres_password is not None
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
