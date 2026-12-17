"""Формат журнала backend: JSON-строки production и текст development (этап 13B)."""

import json
import logging

from app.core.config import Settings
from app.core.logging import JsonFormatter, TextFormatter, configure_logging
from app.core.request_context import reset_request_id, set_request_id

RECORD_ARGS = ("app.test", logging.INFO, "module.py", 10)


def _record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(*RECORD_ARGS, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_writes_required_fields() -> None:
    payload = json.loads(JsonFormatter().format(_record("http_request")))

    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert payload["event"] == "http_request"
    assert payload["timestamp"].endswith("+00:00")
    assert "request_id" not in payload


def test_json_formatter_adds_request_id_from_context() -> None:
    token = set_request_id("0123456789abcdef0123456789abcdef")
    try:
        payload = json.loads(JsonFormatter().format(_record("http_request")))
    finally:
        reset_request_id(token)

    assert payload["request_id"] == "0123456789abcdef0123456789abcdef"


def test_json_formatter_includes_event_fields() -> None:
    record = _record(
        "http_request",
        event_fields={"method": "GET", "path": "/api/health", "status": 200, "duration_ms": 1.5},
    )

    payload = json.loads(JsonFormatter().format(record))

    assert payload["method"] == "GET"
    assert payload["path"] == "/api/health"
    assert payload["status"] == 200
    assert payload["duration_ms"] == 1.5


def test_json_formatter_reports_exception_type() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.LogRecord(*RECORD_ARGS, "failed", None, sys.exc_info())

    payload = json.loads(JsonFormatter().format(record))

    assert payload["error_type"] == "ValueError"
    assert "traceback" in payload


def test_production_defaults_to_json_and_development_to_text() -> None:
    production = Settings(
        app_env="production",
        auth_otp_hmac_secret="x" * 32,
        auth_cookie_secure=True,
        auth_mail_provider="smtp",
        smtp_host="smtp.invalid",
        smtp_port=587,
        smtp_from="noreply@example.test",
        app_trusted_origins="https://bi.example.test",
    )

    assert production.effective_log_format == "json"
    development = Settings(app_env="development", auth_otp_hmac_secret="x" * 32)
    assert development.effective_log_format == "text"
    assert (
        Settings(
            app_env="development", auth_otp_hmac_secret="x" * 32, log_format="json"
        ).effective_log_format
        == "json"
    )


def test_text_formatter_appends_event_fields() -> None:
    record = _record("http_request", event_fields={"method": "GET", "path": "/api/health"})

    line = TextFormatter("%(levelname)s %(name)s: %(message)s").format(record)

    assert line == "INFO app.test: http_request method=GET path=/api/health"


def test_configure_logging_keeps_uvicorn_access_logger_untouched() -> None:
    """--no-access-log отключает access-log uvicorn; настройка журнала не должна его включать."""
    access_logger = logging.getLogger("uvicorn.access")
    previous_handlers, previous_propagate = list(access_logger.handlers), access_logger.propagate
    root = logging.getLogger()
    root_handlers, root_level = list(root.handlers), root.level
    try:
        access_logger.handlers = []
        access_logger.propagate = False  # как ставит uvicorn при --no-access-log

        configure_logging(log_format="json", level="INFO")

        assert access_logger.propagate is False
        assert access_logger.handlers == []
    finally:
        access_logger.handlers = previous_handlers
        access_logger.propagate = previous_propagate
        root.handlers = root_handlers
        root.setLevel(root_level)


def test_configure_logging_installs_single_handler() -> None:
    root = logging.getLogger()
    previous_handlers, previous_level = list(root.handlers), root.level
    try:
        configure_logging(log_format="json", level="INFO")

        assert len(root.handlers) == 1
        assert isinstance(root.handlers[0].formatter, JsonFormatter)
        for name in ("uvicorn", "uvicorn.error"):
            assert logging.getLogger(name).handlers == []
            assert logging.getLogger(name).propagate is True
    finally:
        root.handlers = previous_handlers
        root.setLevel(previous_level)
