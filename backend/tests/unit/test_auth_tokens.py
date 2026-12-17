# Modified for the Nova BI demo edition. See NOTICE.
"""Одноразовые коды, HMAC и токены сессий (D61, D62)."""

import hashlib
import hmac
import re

import pytest

from app.services.auth import tokens

SECRET = b"known-answer-secret-for-tests-0123456789"
SALT = bytes(range(16))
EMAIL = "user@example.test"
# Эталон вычислен независимо от кода: HMAC-SHA256 над частями с 4-байтовой длиной (big-endian):
# b"nova-bi/auth-otp/v1" ‖ соль ‖ email (UTF-8) ‖ код (ASCII).
KNOWN_DIGEST = "ca677e9e1b8ecfe950460a31ed5775affdd6576c19592f00e8bcd0fbbe7f769a"


def framed(*parts: bytes) -> bytes:
    return b"".join(len(part).to_bytes(4, "big") + part for part in parts)


# --- код ------------------------------------------------------------------------------------


def test_generated_code_is_six_digits() -> None:
    codes = {tokens.generate_otp() for _ in range(200)}

    assert all(re.fullmatch(r"\d{6}", code) for code in codes)
    assert len(codes) > 150, "коды не повторяются подряд"


def test_generated_code_keeps_leading_zeros(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_randbelow(limit: int) -> int:
        calls.append(limit)
        return 42

    monkeypatch.setattr(tokens.secrets, "randbelow", fake_randbelow)

    assert tokens.generate_otp() == "000042"
    assert calls == [1_000_000], "источник — secrets, весь диапазон 000000–999999"


# --- HMAC ------------------------------------------------------------------------------------


def test_otp_digest_matches_canonical_encoding() -> None:
    digest = tokens.otp_digest(SECRET, email=EMAIL, code="012345", salt=SALT)

    assert digest.hex() == KNOWN_DIGEST
    expected = hmac.new(
        SECRET,
        framed(b"nova-bi/auth-otp/v1", SALT, EMAIL.encode(), b"012345"),
        hashlib.sha256,
    ).hexdigest()
    assert digest.hex() == expected


def test_length_framing_separates_fields() -> None:
    """Без длин `a@b.test` + `123456` и `a@b.test1` + `23456` дали бы одинаковые байты."""
    first = tokens.otp_digest(SECRET, email="a@b.test", code="123456", salt=SALT)
    second = tokens.otp_digest(SECRET, email="a@b.test1", code="23456", salt=SALT)

    assert first != second


@pytest.mark.parametrize(
    "change",
    [
        {"secret": b"another-secret-for-tests-0123456789abcd"},
        {"email": "other@example.test"},
        {"code": "012346"},
        {"salt": bytes(16)},
    ],
)
def test_every_input_changes_the_digest(change: dict[str, object]) -> None:
    arguments: dict[str, object] = {"email": EMAIL, "code": "012345", "salt": SALT}
    secret = change.pop("secret", SECRET)
    arguments.update(change)

    assert tokens.otp_digest(secret, **arguments).hex() != KNOWN_DIGEST  # type: ignore[arg-type]


def test_hash_otp_format_has_no_plaintext_and_random_salt() -> None:
    first = tokens.hash_otp(SECRET, email=EMAIL, code="987654")
    second = tokens.hash_otp(SECRET, email=EMAIL, code="987654")

    assert re.fullmatch(r"v1\$[0-9a-f]{32}\$[0-9a-f]{64}", first)
    assert first != second, "соль случайная для каждого кода"
    assert "987654" not in first
    assert len(first) <= 255, "помещается в auth_otp.code_hash"


def test_verify_otp_accepts_only_matching_code_email_and_secret() -> None:
    stored = tokens.hash_otp(SECRET, email=EMAIL, code="987654")

    assert tokens.verify_otp(SECRET, email=EMAIL, code="987654", stored=stored)
    assert not tokens.verify_otp(SECRET, email=EMAIL, code="987655", stored=stored)
    assert not tokens.verify_otp(SECRET, email="other@example.test", code="987654", stored=stored)
    assert not tokens.verify_otp(b"x" * 40, email=EMAIL, code="987654", stored=stored)


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "987654",
        "v1$",
        "v1$zz$zz",
        f"v2${SALT.hex()}${KNOWN_DIGEST}",
        f"v1${SALT.hex()}",
        hashlib.sha256(b"012345").hexdigest(),
    ],
)
def test_verify_otp_rejects_malformed_hashes(stored: str) -> None:
    assert not tokens.verify_otp(SECRET, email=EMAIL, code="012345", stored=stored)


def test_verify_otp_uses_constant_time_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    compared: list[tuple[bytes, bytes]] = []
    original = hmac.compare_digest

    def recording_compare(left: bytes, right: bytes) -> bool:
        compared.append((left, right))
        return original(left, right)

    monkeypatch.setattr(tokens.hmac, "compare_digest", recording_compare)

    assert tokens.verify_otp(
        SECRET, email=EMAIL, code="012345", stored=f"v1${SALT.hex()}${KNOWN_DIGEST}"
    )
    assert len(compared) == 1


# --- токен сессии -------------------------------------------------------------------------


def test_session_token_has_256_bits_and_is_url_safe() -> None:
    values = {tokens.generate_session_token() for _ in range(100)}

    assert len(values) == 100
    for value in values:
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", value)
        assert tokens.is_well_formed_session_token(value)


def test_session_token_digest_is_sha256_hex() -> None:
    assert tokens.session_token_digest("token") == (
        "3c469e9d6c5875d37a43f353d4f88e61fcf812c66eee3457465a40b0da4153e0"
    )


@pytest.mark.parametrize(
    "value",
    ["", "short", "a" * 42, "a" * 44, "a" * 42 + "=", "a" * 42 + "é", "a" * 42 + " "],
)
def test_malformed_session_tokens_are_rejected(value: str) -> None:
    assert not tokens.is_well_formed_session_token(value)
