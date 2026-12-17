"""Нормализация, домены и маскирование email (D18.b-1)."""

import pytest

from app.services.auth.emails import (
    InvalidEmailError,
    email_domain,
    is_domain_allowed,
    mask_email,
    normalize_email,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("user@example.test", "user@example.test"),
        ("  User.Name@Example.TEST \t", "user.name@example.test"),
        ("first+tag@sub.example.test", "first+tag@sub.example.test"),
    ],
)
def test_normalize_trims_and_lowercases(raw: str, expected: str) -> None:
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "user",
        "user@",
        "@example.test",
        "user@example",
        "user@@example.test",
        "user name@example.test",
        ".user@example.test",
        "user.@example.test",
        "us..er@example.test",
        "user@-example.test",
        "user@example..test",
        "пользователь@example.test",
        "a" * 65 + "@example.test",
        "user@" + "a" * 320 + ".test",
    ],
)
def test_normalize_rejects_invalid_addresses(raw: str) -> None:
    with pytest.raises(InvalidEmailError):
        normalize_email(raw)


def test_domain_policy_is_an_explicit_allow_list() -> None:
    allowed = frozenset({"example.test", "allowed.test"})

    assert email_domain("user@sub.example.test") == "sub.example.test"
    assert is_domain_allowed("user@example.test", allowed)
    assert is_domain_allowed("user@allowed.test", allowed)
    assert not is_domain_allowed("user@forbidden.test", allowed)
    # Поддомен разрешённого домена не разрешён автоматически.
    assert not is_domain_allowed("user@sub.example.test", allowed)
    # Пустой список ничего не разрешает (fail closed).
    assert not is_domain_allowed("user@example.test", frozenset())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("user@example.test", "u***@example.test"),
        ("a@example.test", "a***@example.test"),
        ("not-an-email", "***"),
    ],
)
def test_mask_email(value: str, expected: str) -> None:
    assert mask_email(value) == expected
