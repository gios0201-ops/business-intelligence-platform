"""Bounded, allowlisted diagnostics: no exception messages, headers or bodies."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from itertools import islice
from typing import Any

REDACTED = "***REDACTED***"
CURRENT_REQUEST_ID: ContextVar[str | None] = ContextVar("incident_request_id", default=None)
ERROR_TYPES = frozenset(
    {
        "Exception",
        "RuntimeError",
        "ValueError",
        "TypeError",
        "KeyError",
        "AssertionError",
        "OSError",
        "TimeoutError",
        "ConnectionError",
        "ConnectionRefusedError",
        "OperationalError",
        "DBAPIError",
        "SQLAlchemyError",
        "SMTPConnectError",
        "SMTPAuthenticationError",
        "SMTPServerDisconnected",
        "HTTPStatusError",
        "ReadTimeout",
    }
)
CATEGORIES = frozenset(
    {
        "MAIL",
        "AUTH",
        "DATABASE",
        "REDIS",
        "HTTP",
        "WORKER",
        "OCR",
        "LLM",
        "DOCLING",
        "IMPORT",
        "UPLOAD",
        "BACKGROUND_TASK",
        "UPSTREAM",
        "CONFIG",
        "UNKNOWN",
    }
)
SECRET_KEY = re.compile(
    r"password|passwd|secret|token|api.?key|authorization|cookie|session|otp|magic.?link|dsn",
    re.I,
)
ASSIGNMENT = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|authorization|cookie|otp)"
    r"\s*[:=]\s*[^\s,;]+",
)
URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s]+", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+")
SAFE_FACTS = frozenset({"stage", "reason", "exception_type", "error_code", "probe_result"})


STAGES = frozenset({"connect", "starttls", "login", "send", "compose", "noop", "request", "task"})
ERROR_CODES = frozenset(
    {
        "MAIL_UNAVAILABLE",
        "DATABASE_UNAVAILABLE",
        "REDIS_UNAVAILABLE",
        "DEPENDENCY_UNAVAILABLE",
        "INTERNAL_SERVICE_ERROR",
    }
)


def sanitize(value: Any, *, depth: int = 0) -> Any:
    """Defense in depth for structured input. Not a license to store arbitrary text."""
    if depth >= 5:
        return REDACTED
    if isinstance(value, Mapping):
        return {
            str(key)[:64]: (
                REDACTED if SECRET_KEY.search(str(key)) else sanitize(item, depth=depth + 1)
            )
            for key, item in islice(value.items(), 30)
        }
    if isinstance(value, list | tuple):
        return [sanitize(item, depth=depth + 1) for item in value[:30]]
    if isinstance(value, str):
        value = URL.sub(REDACTED, value)
        value = EMAIL.sub(REDACTED, value)
        return ASSIGNMENT.sub(REDACTED, value)[:512]
    if value is None or isinstance(value, int | float | bool):
        return value
    return REDACTED


def identifier(value: str | None) -> str | None:
    if value and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        return value
    return None


def safe_endpoint(value: Any) -> str | None:
    if (
        isinstance(value, str)
        and value.startswith(("/", "app.tasks."))
        and "://" not in value
        and re.fullmatch(r"[a-zA-Z0-9_./{}:-]{1,256}", value)
    ):
        return value
    return None


def request_boundary(scope: Mapping[str, Any]) -> tuple[str, str, str | None]:
    # Only router-declared templates, never the actual URL, query or parameters.
    endpoint = safe_endpoint(getattr(scope.get("route"), "path", None))
    if endpoint and "/auth/" in endpoint:
        return "Auth", "AUTH", endpoint
    if endpoint and "/imports" in endpoint:
        return "Import", "IMPORT", endpoint
    if endpoint and "/upload" in endpoint:
        return "Upload", "UPLOAD", endpoint
    return "API", "HTTP", endpoint


def safe_failure(exc: BaseException | None) -> tuple[str, str]:
    """Never str(exc): unknown exceptions may contain credentials or user data."""
    if isinstance(exc, TimeoutError | ConnectionError | OSError):
        if isinstance(exc, ConnectionRefusedError):
            return "ConnectionRefusedError", "Connection refused"
        if isinstance(exc, TimeoutError):
            return "TimeoutError", "Dependency timeout"
        return "OSError", "Dependency connection failed"
    name = type(exc).__name__ if exc is not None else "Exception"
    return name if name in ERROR_TYPES else "Exception", "Unexpected service failure"


def incident(
    service: str,
    component: str,
    category: str,
    exc: BaseException | None = None,
    *,
    request_id: str | None = None,
    stage: str | None = None,
    endpoint: str | None = None,
) -> dict[str, Any]:
    exception_type, reason = safe_failure(exc)
    category = category if category in CATEGORIES else "UNKNOWN"
    component = identifier(component) or "UNKNOWN"
    service = identifier(service) or "UNKNOWN"
    fingerprint = hashlib.sha256(
        json.dumps(
            [service, component, category, exception_type, reason, safe_endpoint(endpoint)]
        ).encode()
    ).hexdigest()
    now = time.time()
    return {
        "id": fingerprint,
        "service": service,
        "component": component,
        "category": category,
        "severity": "ERROR",
        "status": "ACTIVE",
        "short_message": reason,
        "safe_details": reason,
        "exception_type": exception_type,
        "error_code": {
            "MAIL": "MAIL_UNAVAILABLE",
            "DATABASE": "DATABASE_UNAVAILABLE",
            "REDIS": "REDIS_UNAVAILABLE",
        }.get(
            category,
            "DEPENDENCY_UNAVAILABLE"
            if category in {"OCR", "LLM", "UPSTREAM"}
            else "INTERNAL_SERVICE_ERROR",
        ),
        "request_id": identifier(request_id),
        "endpoint": safe_endpoint(endpoint),
        "first_seen": now,
        "last_seen": now,
        "occurrence_count": 1,
        "recovered_at": None,
        "metadata_safe": {"stage": stage if stage in STAGES else "request", "reason": reason},
        "traceback_safe": None,
    }


def safe_output(row: Mapping[str, Any]) -> dict[str, Any]:
    """Reconstruct allowlisted output, even when stored payload is tampered with."""
    allowed_reasons = {
        "Connection refused",
        "Dependency timeout",
        "Dependency connection failed",
        "Unexpected service failure",
    }
    result = incident(
        str(row.get("service", "")),
        str(row.get("component", "")),
        str(row.get("category", "")),
    )
    for field in ("id", "request_id"):
        result[field] = identifier(str(row.get(field) or "")) or None
    code = row.get("error_code")
    result["endpoint"] = safe_endpoint(row.get("endpoint"))
    result["error_code"] = (
        code if isinstance(code, str) and code in ERROR_CODES else "INTERNAL_SERVICE_ERROR"
    )
    name = row.get("exception_type")
    result["exception_type"] = (
        name if isinstance(name, str) and name in ERROR_TYPES else "Exception"
    )
    reason = row.get("short_message")
    result["short_message"] = (
        reason
        if isinstance(reason, str) and reason in allowed_reasons
        else "Unexpected service failure"
    )
    result["safe_details"] = result["short_message"]
    result["severity"] = (
        row.get("severity")
        if row.get("severity")
        in (
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        )
        else "ERROR"
    )
    result["status"] = "RECOVERED" if row.get("status") == "RECOVERED" else "ACTIVE"
    for field in ("first_seen", "last_seen", "recovered_at", "occurrence_count"):
        value = row.get(field)
        result[field] = (
            value
            if isinstance(value, int | float)
            and not isinstance(value, bool)
            and 0 <= value <= 10**12
            and math.isfinite(value)
            else None
        )
    if result["occurrence_count"] is None:
        result["occurrence_count"] = 1
    metadata = row.get("metadata_safe")
    stage = metadata.get("stage") if isinstance(metadata, Mapping) else None
    result["metadata_safe"] = {
        "stage": stage if isinstance(stage, str) and stage in STAGES else "request",
        "reason": result["short_message"],
    }
    return result


def safe_mail_details(raw: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in ("failure_count", "last_failure", "last_success", "last_probe"):
        value = raw.get(key)
        result[key] = (
            value
            if isinstance(value, int | float)
            and not isinstance(value, bool)
            and 0 <= value <= 10**12
            and math.isfinite(value)
            else None
        )
    for key, allowed, default in (
        ("state", {"AVAILABLE", "UNAVAILABLE"}, "UNKNOWN"),
        ("probe_result", {"RUNNING", "SUCCESS", "FAILED"}, "UNKNOWN"),
        ("stage", STAGES, None),
        (
            "safe_reason",
            {
                "Connection refused",
                "Dependency timeout",
                "Dependency connection failed",
                "Unexpected service failure",
            },
            None,
        ),
    ):
        value = raw.get(key)
        result[key] = value if isinstance(value, str) and value in allowed else default
    return result


def copy_diagnostics(row: Mapping[str, Any]) -> str:
    return "\n".join(
        f"{key}: {value}" for key, value in safe_output(row).items() if value is not None
    )


class FallbackHistory:
    """Process-local bounded fallback. Never claim cross-worker persistence."""

    def __init__(self, limit: int = 100) -> None:
        self.limit = limit
        self._lock = threading.Lock()
        self._rows: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def record(self, row: Mapping[str, Any]) -> None:
        row = safe_output(row)
        key = str(row["id"])
        with self._lock:
            old = self._rows.pop(key, None)
            if old:
                row["first_seen"] = old["first_seen"]
                row["occurrence_count"] = old["occurrence_count"] + 1
            self._rows[key] = row
            while len(self._rows) > self.limit:
                self._rows.popitem(last=False)

    def latest(self) -> list[dict[str, Any]]:
        with self._lock:
            return [safe_output(row) for row in reversed(self._rows.values())]

    def recover(self, component: str, *, dependency_only: bool = False) -> None:
        with self._lock:
            for row in self._rows.values():
                if (
                    row["component"] == component
                    and row["status"] == "ACTIVE"
                    and (
                        not dependency_only
                        or row["exception_type"]
                        in {
                            "OSError",
                            "TimeoutError",
                            "ConnectionError",
                            "ConnectionRefusedError",
                            "OperationalError",
                            "DBAPIError",
                        }
                    )
                ):
                    row.update(status="RECOVERED", recovered_at=time.time())


class CachedHealth:
    """Short-lived snapshots; concurrent page loads share one bounded refresh."""

    def __init__(self, reader: Callable[[], dict[str, str]], ttl: float = 15) -> None:
        self.reader = reader
        self.ttl = ttl
        self._lock = threading.Lock()
        self._at = 0.0
        self._value: dict[str, str] = {}

    def snapshot(self) -> dict[str, str]:
        with self._lock:
            if time.monotonic() - self._at >= self.ttl:
                try:
                    self._value = self.reader()
                except Exception:
                    self._value = {"API": "AVAILABLE", "Database": "UNKNOWN"}
                self._at = time.monotonic()
            return {
                key: value
                if isinstance(value, str) and value in {"AVAILABLE", "UNAVAILABLE", "UNKNOWN"}
                else "UNKNOWN"
                for key, value in self._value.items()
            }
