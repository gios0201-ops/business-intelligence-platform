"""Защита изменяющих запросов API от CSRF (D71).

Сессия — HttpOnly-cookie `SameSite=Lax`. Поверх этого каждый POST / PUT / PATCH / DELETE к API v1
обязан одновременно:

* прийти с заголовком `Origin`, который после нормализации точно совпадает с одним из
  `APP_TRUSTED_ORIGINS`;
* нести заголовок `X-CSRF-Protection: 1`. Браузер не отправит его с чужого сайта без CORS
  preflight, а CORS не разрешён;
* не быть помеченным браузером как `Sec-Fetch-Site: cross-site`. Этот заголовок —
  дополнительный сигнал: при `same-origin` / `same-site` проверка Origin всё равно обязательна.

Отказ — 403 `CSRF_FAILED` без подробностей; причина пишется только в журнал сервера.
"""

import logging
from typing import Final

from fastapi import Request

from app.api.v1.security import SettingsDep
from app.core.origins import try_normalize_origin

logger = logging.getLogger(__name__)

UNSAFE_METHODS: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_HEADER: Final = "X-CSRF-Protection"
CSRF_HEADER_VALUE: Final = "1"
MAX_LOGGED_ORIGIN_LENGTH: Final = 120


class CsrfFailedError(Exception):
    """Изменяющий запрос не прошёл проверку происхождения."""


def _reject(request: Request, reason: str) -> None:
    origin = (request.headers.get("origin") or "-")[:MAX_LOGGED_ORIGIN_LENGTH]
    logger.warning(
        "CSRF check failed: %s %s: %s (origin %r)", request.method, request.url.path, reason, origin
    )
    raise CsrfFailedError


def verify_csrf(request: Request, settings: SettingsDep) -> None:
    """Зависимость роутера API v1: безопасные методы пропускаются без проверок."""
    if request.method not in UNSAFE_METHODS:
        return
    if (request.headers.get("sec-fetch-site") or "").strip().lower() == "cross-site":
        _reject(request, "cross-site request")
    origin = request.headers.get("origin")
    if origin is None:
        _reject(request, "missing Origin")
        return
    if try_normalize_origin(origin) not in settings.trusted_origins:
        _reject(request, "untrusted Origin")
    if request.headers.get(CSRF_HEADER) != CSRF_HEADER_VALUE:
        _reject(request, f"missing {CSRF_HEADER} header")
