# Modified for the Nova BI demo edition. See NOTICE.
"""Одноразовые коды и токены сессий (D61, D62).

Код входа — 6 цифр, то есть всего миллион вариантов. Обычный SHA-256 от кода из дампа БД
перебирается мгновенно, поэтому в `auth_otp.code_hash` хранится HMAC-SHA256 с серверным
секретом и случайной солью кода. Без секрета дамп БД бесполезен для подбора.

Токен сессии — 256 бит из `secrets`; в БД хранится только его SHA-256. Для высокоэнтропийного
случайного значения медленный парольный хэш не нужен.
"""

import hashlib
import hmac
import re
import secrets
from typing import Final

OTP_DIGITS: Final = 6
OTP_HASH_VERSION: Final = "v1"
OTP_HMAC_CONTEXT: Final = b"nova-bi/auth-otp/v1"
OTP_SALT_BYTES: Final = 16
SESSION_TOKEN_BYTES: Final = 32
# `token_urlsafe(32)`: 43 символа base64url без выравнивания.
_SESSION_TOKEN_PATTERN: Final = re.compile(r"[A-Za-z0-9_-]{43}")


def generate_otp() -> str:
    """Шесть цифр `000000`–`999999` из криптографически стойкого источника."""
    return f"{secrets.randbelow(10**OTP_DIGITS):0{OTP_DIGITS}d}"


def _frame(part: bytes) -> bytes:
    # Длина перед каждой частью: границы полей однозначны при любых значениях.
    return len(part).to_bytes(4, "big") + part


def otp_digest(secret: bytes, *, email: str, code: str, salt: bytes) -> bytes:
    """HMAC-SHA256(secret, context ‖ salt ‖ email ‖ code) с явными длинами частей."""
    message = b"".join(
        _frame(part)
        for part in (OTP_HMAC_CONTEXT, salt, email.encode("utf-8"), code.encode("ascii"))
    )
    return hmac.new(secret, message, hashlib.sha256).digest()


def hash_otp(secret: bytes, *, email: str, code: str) -> str:
    """Значение для `auth_otp.code_hash`: `v1$<соль hex>$<hmac hex>`."""
    salt = secrets.token_bytes(OTP_SALT_BYTES)
    digest = otp_digest(secret, email=email, code=code, salt=salt)
    return f"{OTP_HASH_VERSION}${salt.hex()}${digest.hex()}"


def verify_otp(secret: bytes, *, email: str, code: str, stored: str) -> bool:
    """Проверка кода с постоянным временем сравнения. Непонятный формат — отказ."""
    version, _, rest = stored.partition("$")
    salt_hex, _, digest_hex = rest.partition("$")
    if version != OTP_HASH_VERSION or not salt_hex or not digest_hex:
        return False
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    actual = otp_digest(secret, email=email, code=code, salt=salt)
    return hmac.compare_digest(actual, expected)


def generate_session_token() -> str:
    """Токен сессии для cookie: 256 бит, URL-safe base64."""
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def is_well_formed_session_token(token: str) -> bool:
    """Отсекает заведомо чужие значения cookie до обращения к БД."""
    return _SESSION_TOKEN_PATTERN.fullmatch(token) is not None


def session_token_digest(token: str) -> str:
    """Значение для `user_session.token_hash`: SHA-256 hex."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()
