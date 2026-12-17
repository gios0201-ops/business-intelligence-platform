"""Идентификатор запроса: проверка входящего значения и контекст (этап 13B)."""

import pytest

from app.core.request_context import (
    get_request_id,
    new_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)


def test_new_request_id_is_unique_and_hex() -> None:
    first, second = new_request_id(), new_request_id()

    assert first != second
    assert len(first) == 32
    assert all(character in "0123456789abcdef" for character in first)


@pytest.mark.parametrize(
    "value",
    [
        "0123456789abcdef0123456789abcdef",  # формат $request_id Nginx
        "trace-id_1.2",
        "A" * 64,
    ],
)
def test_valid_incoming_identifier_is_kept(value: str) -> None:
    assert sanitize_request_id(value) == value


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "short",
        "A" * 65,
        "id with space",
        "id\nmultiline",
        "id;injected",
        "перевод",
        "<script>",
    ],
)
def test_unsafe_incoming_identifier_is_replaced(value: str | None) -> None:
    generated = sanitize_request_id(value)

    assert generated != value
    assert len(generated) == 32


def test_context_variable_is_set_and_reset() -> None:
    assert get_request_id() is None

    token = set_request_id("0123456789abcdef0123456789abcdef")
    assert get_request_id() == "0123456789abcdef0123456789abcdef"

    reset_request_id(token)
    assert get_request_id() is None
