# Modified for the Nova BI demo edition. See NOTICE.
"""Настройки аутентификации и защита production-конфигурации (D64, D18.b)."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import CONFIRMED_ALLOWED_DOMAINS, Settings
from app.services.auth import service

SECRET = "test-only-otp-hmac-secret-0123456789abcdef"


def production(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "app_env": "production",
        "auth_otp_hmac_secret": SECRET,
        "auth_cookie_secure": True,
        "auth_mail_provider": "smtp",
        "smtp_host": "smtp.example.test",
        "smtp_port": 587,
        "smtp_from": "nova-bi@example.test",
        "app_trusted_origins": "https://bi.example.test",
    }
    values.update(overrides)
    return values


def test_defaults_follow_specification() -> None:
    settings = Settings()

    assert settings.auth_otp_ttl_seconds == 600
    assert settings.auth_otp_max_attempts == 5
    assert settings.auth_otp_resend_cooldown_seconds == 60
    assert settings.auth_otp_max_requests_per_hour == 5
    assert settings.auth_session_ttl_seconds == 259_200
    assert settings.auth_cookie_name == "nova_bi_session"
    assert settings.auth_cookie_secure is False
    assert settings.auth_mail_provider == "console"
    assert settings.auth_otp_hmac_secret is None


def test_confirmed_allowed_domains_are_the_default() -> None:
    assert CONFIRMED_ALLOWED_DOMAINS == "demo.test,nova.test,team.test"
    assert Settings().allowed_email_domains == frozenset({"demo.test", "nova.test", "team.test"})


def test_allowed_domains_are_normalized() -> None:
    settings = Settings(auth_allowed_domains=" Example.TEST , allowed.test,, ")

    assert settings.auth_allowed_domains == "example.test,allowed.test"
    assert settings.allowed_email_domains == frozenset({"example.test", "allowed.test"})


@pytest.mark.parametrize("value", ["", " , ", "not a domain", "example", "@example.test"])
def test_invalid_or_empty_allowed_domains_are_rejected(value: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_ALLOWED_DOMAINS"):
        Settings(auth_allowed_domains=value)


def test_production_with_safe_settings_is_accepted() -> None:
    settings = Settings(**production())

    assert settings.auth_mail_provider == "smtp"
    assert SECRET not in repr(settings)
    assert SECRET not in str(settings.model_dump())


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        (
            {"auth_otp_hmac_secret": None},
            "AUTH_OTP_HMAC_SECRET is required when APP_ENV=production",
        ),
        ({"auth_otp_hmac_secret": ""}, "AUTH_OTP_HMAC_SECRET is required when APP_ENV=production"),
        ({"auth_cookie_secure": False}, "AUTH_COOKIE_SECURE must be true"),
        ({"auth_mail_provider": "console"}, "AUTH_MAIL_PROVIDER must be smtp"),
        ({"smtp_host": None}, "SMTP_HOST, SMTP_PORT and SMTP_FROM are required"),
        ({"smtp_port": ""}, "SMTP_HOST, SMTP_PORT and SMTP_FROM are required"),
        ({"smtp_from": None}, "SMTP_HOST, SMTP_PORT and SMTP_FROM are required"),
    ],
)
def test_production_refuses_unsafe_authentication(override: dict[str, Any], problem: str) -> None:
    with pytest.raises(ValidationError, match=problem) as error:
        Settings(**production(**override))

    assert SECRET not in str(error.value)


INTERNAL_ORIGIN = "http://192.0.2.236"


def direct_http(**overrides: Any) -> dict[str, Any]:
    """Внутренний production без TLS (D109): явная топология, http-origin, cookie без Secure."""
    values: dict[str, Any] = {
        "deployment_topology": "direct-http",
        "app_trusted_origins": INTERNAL_ORIGIN,
        "auth_cookie_secure": False,
    }
    values.update(overrides)
    return production(**values)


def test_https_edge_is_the_default_production_topology() -> None:
    settings = Settings(**production())

    assert settings.deployment_topology == "edge-https"
    assert settings.auth_cookie_secure is True


def test_direct_http_topology_accepts_internal_http_origin_and_plain_cookie() -> None:
    settings = Settings(**direct_http())

    assert settings.deployment_topology == "direct-http"
    assert settings.trusted_origins == frozenset({INTERNAL_ORIGIN})
    assert settings.auth_cookie_secure is False


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        # Небезопасные значения без явной топологии по-прежнему запрещены.
        ({"auth_cookie_secure": False}, "AUTH_COOKIE_SECURE must be true"),
        ({"app_trusted_origins": INTERNAL_ORIGIN}, "must contain only https origins"),
        (
            {"app_trusted_origins": INTERNAL_ORIGIN, "auth_cookie_secure": False},
            "AUTH_COOKIE_SECURE must be true",
        ),
    ],
)
def test_http_values_without_explicit_topology_are_refused(
    override: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        Settings(**production(**override))


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        (
            {"auth_cookie_secure": True},
            "AUTH_COOKIE_SECURE must be false when DEPLOYMENT_TOPOLOGY=direct-http",
        ),
        ({"app_trusted_origins": ""}, "APP_TRUSTED_ORIGINS is required"),
        ({"auth_mail_provider": "console"}, "AUTH_MAIL_PROVIDER must be smtp"),
    ],
)
def test_direct_http_topology_keeps_other_production_safeguards(
    override: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        Settings(**direct_http(**override))


def test_unknown_deployment_topology_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(**production(deployment_topology="http"))


SMTP_PASSWORD = "fake-smtp-password-for-tests"


def test_smtp_credentials_with_starttls_on_587_are_accepted() -> None:
    settings = Settings(
        **production(smtp_username="mailer", smtp_password=SMTP_PASSWORD, smtp_starttls=True)
    )

    assert (settings.smtp_port, settings.smtp_starttls) == (587, True)
    assert SMTP_PASSWORD not in repr(settings)


def test_smtp_relay_without_credentials_may_skip_starttls() -> None:
    settings = Settings(**production(smtp_starttls=False))

    assert (settings.smtp_username, settings.smtp_password, settings.smtp_starttls) == (
        None,
        None,
        False,
    )


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        # D110: неявный TLS не поддерживается — понятная ошибка вместо таймаута при отправке.
        ({"smtp_port": 465}, "SMTP_PORT 465 requires implicit TLS, which is not supported"),
        (
            {"smtp_port": 465, "smtp_username": "mailer", "smtp_password": SMTP_PASSWORD},
            "use port 587 with SMTP_STARTTLS=true",
        ),
        # AUTH не должен уходить до шифрования.
        (
            {"smtp_username": "mailer", "smtp_password": SMTP_PASSWORD, "smtp_starttls": False},
            "SMTP_STARTTLS must be true when SMTP_USERNAME and SMTP_PASSWORD are set",
        ),
        # Логин и пароль — только парой.
        ({"smtp_username": "mailer"}, "SMTP_USERNAME and SMTP_PASSWORD must be set together"),
        ({"smtp_password": SMTP_PASSWORD}, "SMTP_USERNAME and SMTP_PASSWORD must be set together"),
        (
            {"smtp_username": "mailer", "smtp_password": ""},
            "SMTP_USERNAME and SMTP_PASSWORD must be set together",
        ),
    ],
)
def test_production_refuses_unsupported_or_plaintext_smtp(
    override: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem) as error:
        Settings(**production(**override))

    assert SMTP_PASSWORD not in str(error.value)


def _smtp(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "auth_mail_provider": "smtp",
        "smtp_host": "smtp.example.test",
        "smtp_port": 587,
        "smtp_from": "nova-bi@example.test",
    }
    values.update(overrides)
    return values


def test_smtp_transport_rules_apply_wherever_smtp_provider_is_used() -> None:
    with pytest.raises(ValidationError, match="SMTP_PORT 465 requires implicit TLS"):
        Settings(app_env="development", auth_otp_hmac_secret=SECRET, **_smtp(smtp_port=465))
    with pytest.raises(ValidationError, match="SMTP_USERNAME and SMTP_PASSWORD"):
        Settings(app_env="test", **_smtp(smtp_username="mailer"))


def test_smtp_values_are_ignored_by_console_provider() -> None:
    # Без SMTP-провайдера поведение dev/test не меняется.
    settings = Settings(
        app_env="development",
        auth_otp_hmac_secret=SECRET,
        smtp_port=465,
        smtp_username="mailer",
        smtp_starttls=False,
    )

    assert settings.auth_mail_provider == "console"


def test_validation_errors_do_not_echo_secret_inputs() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(
            **production(
                auth_cookie_secure=False,
                smtp_password="fake-smtp-password-for-tests",
                postgres_password="fake-db-password-for-tests",
            )
        )

    message = str(error.value)
    assert "AUTH_COOKIE_SECURE must be true" in message
    for secret in (SECRET, "fake-smtp-password-for-tests", "fake-db-password-for-tests"):
        assert secret not in message


def test_development_with_secret_allows_console_and_insecure_cookie() -> None:
    settings = Settings(app_env="development", auth_otp_hmac_secret=SECRET)

    assert (settings.auth_mail_provider, settings.auth_cookie_secure) == ("console", False)


@pytest.mark.parametrize("value", [None, ""])
def test_development_without_hmac_secret_is_rejected(value: str | None) -> None:
    with pytest.raises(
        ValidationError, match="AUTH_OTP_HMAC_SECRET is required when APP_ENV=development"
    ):
        Settings(app_env="development", auth_otp_hmac_secret=value)


def test_development_startup_without_secret_in_environment_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Так backend читает настройки при старте: только из окружения процесса."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("AUTH_OTP_HMAC_SECRET", raising=False)

    with pytest.raises(ValidationError, match="AUTH_OTP_HMAC_SECRET is required"):
        Settings()

    monkeypatch.setenv("AUTH_OTP_HMAC_SECRET", SECRET)
    assert Settings().auth_otp_hmac_secret is not None


@pytest.mark.parametrize("app_env", ["development", "production", "test"])
def test_short_hmac_secret_is_rejected_in_any_environment(app_env: str) -> None:
    with pytest.raises(ValidationError, match="at least 32 characters") as error:
        Settings(**production(app_env=app_env, auth_otp_hmac_secret="too-short-secret"))

    assert "too-short-secret" not in str(error.value)


def test_hmac_secret_of_exactly_32_characters_is_accepted() -> None:
    assert Settings(app_env="development", auth_otp_hmac_secret="x" * 32).auth_otp_hmac_secret
    assert Settings(**production(auth_otp_hmac_secret="y" * 32)).auth_otp_hmac_secret


@pytest.mark.parametrize(
    "field",
    [
        "auth_otp_ttl_seconds",
        "auth_otp_max_attempts",
        "auth_otp_resend_cooldown_seconds",
        "auth_otp_max_requests_per_hour",
        "auth_session_ttl_seconds",
    ],
)
def test_authentication_limits_must_be_positive(field: str) -> None:
    with pytest.raises(ValidationError, match="must be positive"):
        Settings(**{field: 0})


@pytest.mark.parametrize("name", ["", "bad name", "session;", "a" * 65])
def test_cookie_name_format(name: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_COOKIE_NAME"):
        Settings(auth_cookie_name=name)


# --- ключ HMAC -----------------------------------------------------------------------------


@pytest.mark.parametrize("app_env", ["development", "production", "test"])
def test_explicit_hmac_secret_is_used_in_every_environment(app_env: str) -> None:
    settings = Settings(**production(app_env=app_env))

    assert service.resolve_otp_hmac_secret(settings) == SECRET.encode()


def test_hmac_key_is_stable_and_never_generated() -> None:
    """Повторное чтение настроек (как после перезапуска) даёт тот же ключ."""
    first = service.resolve_otp_hmac_secret(
        Settings(app_env="development", auth_otp_hmac_secret=SECRET)
    )
    second = service.resolve_otp_hmac_secret(
        Settings(app_env="development", auth_otp_hmac_secret=SECRET)
    )

    assert first == second == SECRET.encode()
    assert not hasattr(service, "_ephemeral_otp_secret")


def test_test_only_key_is_used_only_in_test_environment() -> None:
    assert service.resolve_otp_hmac_secret(Settings(app_env="test")) == (
        service.TEST_ONLY_OTP_HMAC_KEY
    )
    development = service.resolve_otp_hmac_secret(
        Settings(app_env="development", auth_otp_hmac_secret=SECRET)
    )
    assert development != service.TEST_ONLY_OTP_HMAC_KEY


@pytest.mark.parametrize("app_env", ["development", "production"])
def test_missing_secret_is_refused_even_without_validation(app_env: str) -> None:
    # model_construct обходит валидацию настроек: тестовый ключ всё равно не подставляется.
    settings = Settings.model_construct(app_env=app_env, auth_otp_hmac_secret=None)

    with pytest.raises(RuntimeError, match=f"required when APP_ENV={app_env}"):
        service.resolve_otp_hmac_secret(settings)


# --- внешняя точка входа перед direct-http (D164) -------------------------------------------

EXTERNAL_ORIGIN = "https://bi.example.test"


def test_direct_http_accepts_an_external_https_origin() -> None:
    """Перед приложением может стоять туннель, который терминирует TLS сам.

    Раньше такой origin отвергался: считалось, что при direct-http https-источника не
    бывает. Он бывает — и без него вход с внешнего домена упирается в проверку CSRF.
    """
    settings = Settings(**direct_http(app_trusted_origins=EXTERNAL_ORIGIN))

    assert settings.trusted_origins == frozenset({EXTERNAL_ORIGIN})


def test_direct_http_accepts_internal_and_external_origins_together() -> None:
    """Внутренний адрес по http и внешний домен по https работают одновременно."""
    settings = Settings(**direct_http(app_trusted_origins=f"{INTERNAL_ORIGIN},{EXTERNAL_ORIGIN}"))

    assert settings.trusted_origins == frozenset({INTERNAL_ORIGIN, EXTERNAL_ORIGIN})


def test_direct_http_still_forbids_secure_cookie() -> None:
    """Послабление касается только списка источников: остальные правила на месте."""
    with pytest.raises(ValidationError, match="AUTH_COOKIE_SECURE must be false"):
        Settings(**direct_http(app_trusted_origins=EXTERNAL_ORIGIN, auth_cookie_secure=True))


def test_edge_https_still_refuses_http_origins() -> None:
    """У edge-https правило не менялось: там http-источник — ошибка настройки."""
    with pytest.raises(ValidationError, match="must contain only https origins"):
        Settings(**production(app_trusted_origins=f"{EXTERNAL_ORIGIN},{INTERNAL_ORIGIN}"))


def test_wildcard_origin_is_refused_in_any_topology() -> None:
    """Подстановочный знак не становится доверенным источником ни при какой топологии."""
    for factory in (direct_http, production):
        with pytest.raises(ValidationError, match="without wildcards"):
            factory_settings = factory(app_trusted_origins="https://*.example.test")
            Settings(**factory_settings)
