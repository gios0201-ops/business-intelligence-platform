"""Middleware идентификатора запроса, журнала завершения и HTTP-метрик (этап 13B, D100, D101).

Идентификатор берётся из заголовка `X-Request-ID` (его ставит production Nginx, генерируя
собственный `$request_id` и не доверяя клиентскому), проверяется и кладётся в контекст
выполнения. Прямой вызов backend без заголовка получает сгенерированный идентификатор.
Тот же идентификатор возвращается клиенту в ответе — в том числе на ошибках.

Необработанное исключение перехватывается здесь, пока идентификатор запроса ещё известен:
в журнал уходит одна запись `unhandled_exception` с `request_id`, методом, путём и
трассировкой, клиент получает стандартный ответ 500 с `X-Request-ID` и без подробностей.
Раньше исключение уходило дальше: ответ 500 формировал внешний слой Starlette уже без этого
заголовка, а трассировку печатал uvicorn — без `request_id`, метода и пути.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Final

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import metrics
from app.core.request_context import reset_request_id, sanitize_request_id, set_request_id
from app.services.incident_core import CURRENT_REQUEST_ID, request_boundary
from app.services.incident_runtime import STORE

REQUEST_ID_HEADER: Final = "x-request-id"

logger = logging.getLogger("app.request")


class RequestContextMiddleware:
    """Ставит идентификатор запроса, пишет строку журнала и метрики на завершённый запрос."""

    def __init__(self, app: ASGIApp, *, internal_error_response: Callable[[], Response]) -> None:
        self._app = app
        self._internal_error_response = internal_error_response

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = sanitize_request_id(Headers(scope=scope).get(REQUEST_ID_HEADER))
        token = set_request_id(request_id)
        incident_token = CURRENT_REQUEST_ID.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False
        failed = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self._app(scope, receive, send_with_request_id)
        except Exception as exc:
            failed = True
            component, category, endpoint = request_boundary(scope)
            await asyncio.to_thread(
                STORE.record,
                component,
                "BACKGROUND_TASK" if response_started and category == "HTTP" else category,
                exc,
                request_id=request_id,
                endpoint=endpoint,
            )
            _log_unhandled(scope, request_id=request_id, exc=exc)
            # Если заголовки уже отправлены (сбой фоновой задачи после ответа), ответ заменить
            # нельзя. Исключение дальше не поднимается: трассировка уже в журнале вместе с
            # идентификатором запроса, а повторная запись uvicorn была бы без него.
            if not response_started:
                response = self._internal_error_response()
                await response(scope, receive, send_with_request_id)
        finally:
            if status_code >= 500 and not failed:
                component, category, endpoint = request_boundary(scope)
                await asyncio.to_thread(
                    STORE.record, component, category, request_id=request_id, endpoint=endpoint
                )
            seconds = time.perf_counter() - started
            if failed:
                level = logging.ERROR
            elif status_code >= 500:
                level = logging.WARNING
            else:
                level = logging.INFO
            _log_request(
                scope, request_id=request_id, status_code=status_code, seconds=seconds, level=level
            )
            metrics.observe_http_request(
                method=scope.get("method", ""),
                route=_route_template(scope),
                status=status_code,
                seconds=seconds,
            )
            reset_request_id(token)
            CURRENT_REQUEST_ID.reset(incident_token)


def _route_template(scope: Scope) -> str:
    """Шаблон маршрута (`/api/v1/admin/imports/{batch_id}`); без совпадения — `unmatched`.

    Фактический путь в метку не идёт: в нём идентификаторы, а несуществующих путей
    бесконечно много. Маршрут подключённого роутера хранит путь без префикса родителя
    (`/admin/imports/{batch_id}` без `/api/v1`); префикс — статические сегменты фактического
    пути перед сегментами самого маршрута. Все маршруты приложения сверяет с OpenAPI тест.
    """
    template = getattr(scope.get("route"), "path", None)
    if not isinstance(template, str):
        return metrics.UNMATCHED_ROUTE
    segments = scope.get("path", "").split("/")
    prefix = segments[: len(segments) - template.count("/")]
    return "/".join(prefix) + template


def _log_unhandled(scope: Scope, *, request_id: str, exc: Exception) -> None:
    # Трассировка и тип ошибки — только в журнал; ответ клиенту их не содержит.
    logger.error(
        "unhandled_exception",
        exc_info=exc,
        extra={
            "request_id": request_id,
            "event_fields": {"method": scope.get("method", ""), "path": scope.get("path", "")},
        },
    )


def _log_request(
    scope: Scope, *, request_id: str, status_code: int, seconds: float, level: int
) -> None:
    # Строка запроса (query) не пишется: в ней бывают параметры выборок. Тела, cookie и
    # заголовки авторизации не логируются никогда.
    logger.log(
        level,
        "http_request",
        extra={
            # Идентификатор кладётся в саму запись: обработчик может форматировать её позже,
            # когда контекст запроса уже сброшен.
            "request_id": request_id,
            "event_fields": {
                "method": scope.get("method", ""),
                "path": scope.get("path", ""),
                "status": status_code,
                "duration_ms": round(seconds * 1000, 1),
            },
        },
    )
