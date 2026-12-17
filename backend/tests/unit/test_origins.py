# Modified for the Nova BI demo edition. See NOTICE.
"""Нормализация origin и настройка APP_TRUSTED_ORIGINS (D72)."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.origins import normalize_origin, try_normalize_origin

SECRET = "test-only-otp-hmac-secret-0123456789abcdef"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://localhost:8080", "http://localhost:8080"),
        ("  HTTP://LocalHost:8080 ", "http://localhost:8080"),
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080"),
        ("http://example.test:80", "http://example.test"),
        ("https://example.test:443", "https://example.test"),
        ("https://example.test:8443", "https://example.test:8443"),
        ("http://[::1]:8080", "http://[::1]:8080"),
        ("https://bi.example.test", "https://bi.example.test"),
    ],
)
def test_origin_is_normalized_to_scheme_host_and_effective_port(value: str, expected: str) -> None:
    assert normalize_origin(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "*",
        "https://*.example.test",
        "null",
        "localhost:8080",
        "ftp://example.test",
        "http://example.test/",
        "http://example.test/app",
        "http://example.test?x=1",
        "http://example.test#top",
        "http://user:pass@example.test",
        "http://exa mple.test",
        "http://example.test:99999",
        "http://example.test:abc",
        "http://-bad-.test",
        "javascript:alert(1)",
    ],
)
def test_non_origins_are_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        normalize_origin(value)
    assert try_normalize_origin(value) is None


def test_trusted_origins_setting_is_normalized_and_deduplicated() -> None:
    settings = Settings(
        app_trusted_origins=" http://LOCALHOST:8080, http://127.0.0.1:8080,,http://localhost:8080 "
    )

    assert settings.app_trusted_origins == "http://localhost:8080,http://127.0.0.1:8080"
    assert settings.trusted_origins == frozenset({"http://localhost:8080", "http://127.0.0.1:8080"})


@pytest.mark.parametrize(
    "value", ["*", "http://localhost:8080/", "http://*.example.test", "example.test"]
)
def test_invalid_trusted_origin_is_rejected_in_any_environment(value: str) -> None:
    with pytest.raises(ValidationError, match="APP_TRUSTED_ORIGINS contains an invalid origin"):
        Settings(app_trusted_origins=value)


def test_development_allows_http_localhost_and_empty_list() -> None:
    assert Settings(
        app_env="development",
        auth_otp_hmac_secret=SECRET,
        app_trusted_origins="http://localhost:8080,http://127.0.0.1:8080",
    ).trusted_origins
    # Пустой список вне production допустим: изменяющие запросы тогда просто отклоняются.
    assert (
        Settings(app_env="development", auth_otp_hmac_secret=SECRET).trusted_origins == frozenset()
    )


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


def test_production_accepts_https_origins() -> None:
    settings = Settings(
        **production(app_trusted_origins="https://bi.example.test,https://bi2.example.test:8443")
    )

    assert settings.trusted_origins == frozenset(
        {"https://bi.example.test", "https://bi2.example.test:8443"}
    )


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "APP_TRUSTED_ORIGINS is required"),
        (" , ", "APP_TRUSTED_ORIGINS is required"),
        ("http://bi.example.test", "APP_TRUSTED_ORIGINS must contain only https origins"),
        ("https://bi.example.test,http://localhost:8080", "must contain only https origins"),
        ("https://*.example.test", "invalid origin"),
        ("https://bi.example.test/app", "invalid origin"),
        ("https://bi.example.test?next=1", "invalid origin"),
        ("https://bi.example.test#x", "invalid origin"),
    ],
)
def test_production_refuses_unsafe_trusted_origins(value: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(**production(app_trusted_origins=value))
