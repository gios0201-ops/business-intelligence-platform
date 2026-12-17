"""Standalone status and owner diagnostics, independent of application auth."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import os
import secrets
import stat
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from starlette.datastructures import Headers

from app.services.incident_core import (
    CATEGORIES,
    CachedHealth,
    FallbackHistory,
    copy_diagnostics,
    safe_mail_details,
    safe_output,
)

COMPONENTS = frozenset(
    {
        "API",
        "Database",
        "Redis",
        "Mail",
        "Worker",
        "Extract worker",
        "Sync worker",
        "Estimate worker",
        "Beat",
        "OCR",
        "LLM",
        "VLM",
    }
)
LABELS = {
    "AVAILABLE": "Работает",
    "UNAVAILABLE": "Недоступен",
    "UNKNOWN": "Неизвестно",
}
HEADERS = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}
_AUTH_SLOTS = threading.BoundedSemaphore(2)


def _owner_record(path: Path) -> dict[str, str] | None:
    """Only regular, private files. No symlink traversal or unbounded reads."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                return None
            if info.st_size > 2048:
                return None
            encoded = stream.read(2049)
            if len(encoded) > 2048:
                return None
            record = json.loads(encoded)
        if not isinstance(record, dict):
            return None
        if not isinstance(record.get("username"), str):
            return None
        if not 1 <= len(record["username"]) <= 64:
            return None
        if len(bytes.fromhex(record["salt"])) != 32:
            return None
        if len(bytes.fromhex(record["password_hash"])) != 64:
            return None
        if "tls_proxy_proof_sha256" in record:
            if len(bytes.fromhex(record["tls_proxy_proof_sha256"])) != 32:
                return None
        return record
    except (OSError, ValueError, TypeError, KeyError):
        return None


def secure_transport(request: Request, path: Path) -> bool:
    """Only real ASGI HTTPS or a provisioned server-only TLS proxy proof."""
    if request.url.scheme == "https":
        return True
    record = _owner_record(path)
    if not record:
        return False
    expected = record.get("tls_proxy_proof_sha256", "")
    supplied = request.headers.get("X-Diagnostics-TLS-Proof", "")
    if not isinstance(expected, str) or len(expected) != 64:
        return False
    if not 32 <= len(supplied) <= 128:
        return False
    actual = hashlib.sha256(supplied.encode()).hexdigest()
    return hmac.compare_digest(expected, actual)


def owner_allowed(request: Request, path: Path) -> bool:
    """Bound expensive password verification, including direct HTTPS requests."""
    if not _AUTH_SLOTS.acquire(blocking=False):
        return False
    try:
        return _verify_owner(request, path)
    finally:
        _AUTH_SLOTS.release()


def _verify_owner(request: Request, path: Path) -> bool:
    """ASGI scheme must be HTTPS; never trust user-supplied forwarded headers."""
    if not secure_transport(request, path):
        return False
    import base64
    import binascii

    raw = Headers(scope=request.scope).get("authorization", "")
    if not raw.startswith("Basic ") or len(raw) > 1024:
        return False
    try:
        decoded = base64.b64decode(raw[6:], validate=True).decode("utf-8")
        username, password = decoded.split(":", 1)
    except (ValueError, UnicodeError, binascii.Error):
        return False
    if not 24 <= len(password) <= 256:
        return False
    record = _owner_record(path)
    salt = bytes.fromhex(record["salt"]) if record else bytes(32)
    expected = bytes.fromhex(record["password_hash"]) if record else bytes(64)
    supplied = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=64)
    same_password = hmac.compare_digest(supplied, expected)
    same_username = hmac.compare_digest(
        username.encode(),
        (record["username"] if record else "").encode(),
    )
    return bool(record and same_password and same_username)


def page(
    title: str, content: str, *, status: int = 200, stylesheet: str = "", script: str = ""
) -> HTMLResponse:
    nonce = secrets.token_urlsafe(18)
    headers = {
        **HEADERS,
        "Content-Security-Policy": "default-src 'none'; style-src 'nonce-"
        + nonce
        + "'; script-src 'nonce-"
        + nonce
        + "'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
    }
    document = (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>" + html.escape(title) + "</title>"
        '<style nonce="' + nonce + '">'
        "body{margin:0;font:16px system-ui;background:#f5f7fb;color:#172033}"
        "main{max-width:1200px;margin:auto;padding:20px}"
        "table{border-collapse:collapse;width:100%}"
        "th,td{padding:12px;text-align:left;border-bottom:1px solid #ccd}"
        ".scroll{overflow:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}"
        "details{padding:12px;background:white;margin:10px 0}"
        "button,a{display:inline-block;margin:8px}input,select{max-width:100%}"
        + stylesheet
        + "</style></head><body><main><h1>"
        + html.escape(title)
        + "</h1>"
        + content
        + '</main><script nonce="'
        + nonce
        + '">'
        "document.querySelectorAll('[data-copy]').forEach(function(b){"
        "b.addEventListener('click',async function(){"
        "try{await navigator.clipboard.writeText("
        "document.getElementById(b.dataset.copy).textContent);"
        "b.textContent='Скопировано'}catch(e){b.textContent='Выделите текст ниже и скопируйте'}})})"
        + (";\n" + script if script else "")
        + "</script></body></html>"
    )
    return HTMLResponse(document, status_code=status, headers=headers)


async def diagnostic_page(
    health: CachedHealth,
    history_reader: Callable[[], tuple[list[dict[str, Any]], bool]],
    request: Request,
    *,
    title: str = "Диагностика",
    details_reader: Callable[[], dict[str, Any]] | None = None,
) -> HTMLResponse:
    """Shared rendering only; authentication belongs to each route's own guard."""
    values = await asyncio.to_thread(health.snapshot)
    values = {key: value for key, value in values.items() if key in COMPONENTS}
    try:
        rows, available = await asyncio.to_thread(history_reader)
    except Exception:
        # Diagnostics itself must still open when a history adapter fails.
        rows, available = [], False
    rows = [safe_output(row) for row in rows[:100]]
    query = request.query_params.get("q", "")[:128].casefold()
    status_filter = request.query_params.get("status", "")
    severity = request.query_params.get("severity", "")
    category = request.query_params.get("category", "")
    days = request.query_params.get("days", "")
    import time

    cutoff = time.time() - (int(days) * 86400 if days in {"1", "7", "30"} else 30 * 86400)
    rows = [
        row
        for row in rows
        if (not status_filter or row["status"] == status_filter)
        and (not severity or row["severity"] == severity)
        and (not category or row["category"] == category)
        and (row["last_seen"] or 0) >= cutoff
        and (not query or query in copy_diagnostics(row).casefold())
    ]
    states = "".join(
        "<tr><td>" + html.escape(key) + "</td><td>" + LABELS[value] + "</td></tr>"
        for key, value in values.items()
    )
    content = (
        "<h2>Состояние сервисов</h2><table>" + states + "</table>"
        "<h2>Последние incidents</h2><form method='get'>"
        "<input name='q' aria-label='Поиск' placeholder='Request ID / error code / сообщение'>"
        "<select name='status' aria-label='Статус'><option value=''>Все статусы</option>"
        "<option>ACTIVE</option><option>RECOVERED</option></select>"
        "<select name='severity' aria-label='Severity'><option value=''>Все уровни</option>"
        "<option>INFO</option><option>WARNING</option><option>ERROR</option><option>CRITICAL</option></select>"
        "<select name='category' aria-label='Категория'><option value=''>Все категории</option>"
        + "".join("<option>" + category + "</option>" for category in sorted(CATEGORIES))
        + "</select><select name='days' aria-label='Период'><option value='30'>30 дней</option>"
        "<option value='7'>7 дней</option><option value='1'>1 день</option></select>"
        "<button>Обновить / Фильтровать</button></form>"
    )
    if not available:
        content += (
            "<p role='status'>Хранилище истории недоступно, показан текущий статус. "
            "Последние события ниже — ограниченная память текущего процесса.</p>"
        )
    if details_reader:
        try:
            details = safe_mail_details(await asyncio.to_thread(details_reader))
        except Exception:
            details = safe_mail_details({})
        content += (
            "<h2>Почтовый сервис / circuit</h2><pre>"
            + html.escape(json.dumps(details, ensure_ascii=False, indent=2))
            + "</pre>"
        )
    if not rows:
        content += "<p>Нет доступных инцидентов.</p>"
    for index, row in enumerate(rows):
        copied = html.escape(copy_diagnostics(row))
        content += (
            "<details><summary>"
            + html.escape(str(row["component"]))
            + " — "
            + html.escape(str(row["short_message"]))
            + " — "
            + html.escape(str(row["status"]))
            + " / "
            + html.escape(str(row["severity"]))
            + " / повторов: "
            + str(row["occurrence_count"])
            + "</summary>"
            '<button type="button" data-copy="incident-'
            + str(index)
            + '">Скопировать диагностику</button><pre id="incident-'
            + str(index)
            + '">'
            + copied
            + "</pre></details>"
        )
    if title == "Аварийная диагностика":
        from app.services.diagnostics_presentation import render_internal_page

        return render_internal_page(
            title, content, values, rows, available, details if details_reader else {}, request
        )
    return page(title, content)


def routes(
    health: CachedHealth,
    history: FallbackHistory,
    owner_path: Callable[[], Path] | None = None,
    history_reader: Callable[[], tuple[list[dict[str, Any]], bool]] | None = None,
    details_reader: Callable[[], dict[str, Any]] | None = None,
) -> APIRouter:
    """Callbacks must not depend on login, SMTP, API keys or application users."""
    router = APIRouter()

    def statuses() -> dict[str, str]:
        return {key: value for key, value in health.snapshot().items() if key in COMPONENTS}

    @router.get("/status", include_in_schema=False)
    async def public_status() -> HTMLResponse:
        values = await asyncio.to_thread(statuses)
        values = {
            key: value
            for key, value in values.items()
            if key in {"API", "Database", "Mail", "Worker", "OCR", "LLM"}
        }
        if values.get("API") == "UNAVAILABLE":
            title = "Сервис временно недоступен"
        elif any(value != "AVAILABLE" for value in values.values()):
            title = "Частичная деградация"
        else:
            title = "Сервис работает"
        rows = "".join(
            "<tr><td>" + html.escape(key) + "</td><td>" + LABELS[value] + "</td></tr>"
            for key, value in values.items()
        )
        hint = (
            "<p>Почтовый сервис недоступен. Попробуйте ещё раз позже.</p>"
            if values.get("Mail") == "UNAVAILABLE"
            else ""
        )
        return page(title, hint + "<table>" + rows + "</table>")

    @router.get("/diagnostics", include_in_schema=False)
    async def diagnostics(request: Request) -> HTMLResponse:
        # Reject cleartext before examining credentials and never challenge over HTTP.
        path = (
            owner_path()
            if owner_path
            else Path(os.getenv("DIAGNOSTICS_OWNER_FILE", "/run/secrets/incident-owner.json"))
        )
        if not secure_transport(request, path):
            return page("Доступ запрещён", "<p>Требуется защищённое соединение.</p>", status=403)
        if not await asyncio.to_thread(owner_allowed, request, path):
            response = page(
                "Доступ запрещён", "<p>Требуется авторизация владельца.</p>", status=401
            )
            response.headers["WWW-Authenticate"] = (
                'Basic realm="Owner diagnostics", charset="UTF-8"'
            )
            return response
        return await diagnostic_page(
            health,
            history_reader or (lambda: (history.latest(), False)),
            request,
            title="Диагностика владельца",
            details_reader=details_reader,
        )

    return router
