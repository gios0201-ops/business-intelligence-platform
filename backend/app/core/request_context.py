# Modified for the Nova BI demo edition. See NOTICE.
"""Идентификатор запроса в контексте выполнения (этап 13B, D100).

Значение живёт в `contextvars`: каждый запрос (и каждая задача asyncio) видит своё,
глобального изменяемого «текущего запроса» нет. Логи берут идентификатор отсюда, поэтому
его не нужно передавать параметром через слои приложения.
"""

import re
import secrets
from contextvars import ContextVar
from typing import Final

# Формат Nginx `$request_id` — 32 шестнадцатеричных символа. Принимаем и другие безопасные
# значения того же вида, но ограничиваем набор символов и длину: идентификатор попадает в
# журнал и в заголовок ответа.
REQUEST_ID_PATTERN: Final = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

_request_id: ContextVar[str | None] = ContextVar("nova_bi_request_id", default=None)


def new_request_id() -> str:
    """Случайный идентификатор для запросов, пришедших без заголовка."""
    return secrets.token_hex(16)


def sanitize_request_id(value: str | None) -> str:
    """Возвращает пришедший идентификатор, если он допустим, иначе новый.

    Пустой, слишком длинный или содержащий посторонние символы заголовок не принимается:
    значение попадает в журналы и в заголовок ответа.
    """
    if value is not None and REQUEST_ID_PATTERN.match(value):
        return value
    return new_request_id()


def set_request_id(request_id: str):
    """Устанавливает идентификатор для текущего контекста, возвращает токен для сброса."""
    return _request_id.set(request_id)


def reset_request_id(token) -> None:
    _request_id.reset(token)


def get_request_id() -> str | None:
    return _request_id.get()
