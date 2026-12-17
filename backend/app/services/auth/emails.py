"""Нормализация, проверка и маскирование email."""

import re
from collections.abc import Set
from typing import Final

MAX_EMAIL_LENGTH: Final = 320
MAX_LOCAL_PART_LENGTH: Final = 64

_EMAIL_PATTERN: Final = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)


class InvalidEmailError(ValueError):
    """Строка не является допустимым адресом email."""


def normalize_email(raw: str) -> str:
    """Обрезает пробелы, приводит к нижнему регистру и проверяет формат адреса."""
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or not _EMAIL_PATTERN.fullmatch(email):
        raise InvalidEmailError("invalid email address")
    local, _, _ = email.partition("@")
    if len(local) > MAX_LOCAL_PART_LENGTH or local.startswith(".") or local.endswith("."):
        raise InvalidEmailError("invalid email address")
    if ".." in local:
        raise InvalidEmailError("invalid email address")
    return email


def email_domain(email: str) -> str:
    return email.rpartition("@")[2]


def is_domain_allowed(email: str, allowed_domains: Set[str]) -> bool:
    """Домен в явном списке разрешённых (D18.b-1). Пустой список не разрешает ничего."""
    return email_domain(email) in allowed_domains


def mask_email(email: str) -> str:
    """Для журналов: `user@example.test` → `u***@example.test`."""
    local, at, domain = email.partition("@")
    if not at:
        return "***"
    return f"{local[:1]}***@{domain}"
