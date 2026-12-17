"""Настройка журналирования backend (этап 13B, D101).

Production пишет JSON-строки в stdout: их разбирает сборщик логов, и в каждой строке есть
`request_id`, по которому запись сопоставляется с access-log Nginx. В development остаётся
читаемый текст.

Чувствительные данные в журнал не попадают: тела запросов и ответов, cookie, заголовки
авторизации и CSRF, одноразовые коды, токены сессий, ключ HMAC, пароли БД и SMTP не
логируются ни этим модулем, ни вызывающим кодом. Строка запроса (query) тоже не пишется.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, Final

from app.core.request_context import get_request_id

TEXT_FORMAT: Final = "%(levelname)s %(name)s: %(message)s"

# Поля записи logging, которые не являются дополнительными данными события.
_STANDARD_FIELDS: Final = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
    "event_fields",
}

# `uvicorn.access` намеренно не трогаем: его состоянием управляет сам uvicorn (в production он
# отключён флагом --no-access-log, запросы пишут Nginx и middleware). Если вернуть ему
# propagate, access-log uvicorn снова появится — вместе со строкой запроса.
_UVICORN_LOGGERS: Final = ("uvicorn", "uvicorn.error")


class JsonFormatter(logging.Formatter):
    """Одна строка JSON на запись; идентификатор запроса берётся из контекста."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            payload["request_id"] = request_id

        fields = getattr(record, "event_fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        for key, value in record.__dict__.items():
            if key not in _STANDARD_FIELDS and key != "request_id":
                payload[key] = value

        if record.exc_info:
            exception = record.exc_info[1]
            payload["error_type"] = type(exception).__name__ if exception else "Exception"
            payload["traceback"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    """Читаемый формат development: сообщение и дополнительные поля события через пробел."""

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        fields = getattr(record, "event_fields", None)
        if isinstance(fields, dict) and fields:
            line += " " + " ".join(f"{key}={value}" for key, value in fields.items())
        return line


def configure_logging(*, log_format: str, level: str) -> None:
    """Единственный обработчик на корневом логгере; uvicorn пишет через него же."""
    formatter: logging.Formatter = (
        JsonFormatter() if log_format == "json" else TextFormatter(TEXT_FORMAT)
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level.upper())

    # uvicorn ставит собственные обработчики с другим форматом — снимаем их, записи идут в корень.
    # Access-log uvicorn остаётся под управлением самого uvicorn (см. _UVICORN_LOGGERS).
    for name in _UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
