"""Opt-in network-authorized ingress; never authorizes owner Basic Auth over HTTP."""

import asyncio
import ipaddress
import os
import socket
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.services.emergency_diagnostics import diagnostic_page, page
from app.services.incident_core import CachedHealth

MARKER_HEADER = "X-BI-Internal-Diagnostics"
MARKER_VALUE = "network-acl-v1"  # Not a credential; TCP peer verification is mandatory.


def trusted_nginx_peer(request: Request) -> bool:
    """Docker service DNS and raw ASGI peer, not client-supplied IP headers.

    Only nginx/backend occupy the unpublished production app network. Docker/DNS
    administrators are inside the infrastructure trust boundary. Uvicorn must
    retain --no-proxy-headers. A missing service/DNS/client always fails closed.
    """
    if os.getenv("BI_LAN_DIAGNOSTICS", "0") != "1":
        return False
    if request.headers.getlist(MARKER_HEADER) != [MARKER_VALUE]:
        return False
    peer = request.scope.get("client")
    if not peer:
        return False
    try:
        actual = ipaddress.ip_address(peer[0])
        addresses = socket.getaddrinfo("nginx", None, type=socket.SOCK_STREAM)
        return actual in {ipaddress.ip_address(item[4][0]) for item in addresses}
    except (OSError, ValueError):
        return False


def routes(
    health: CachedHealth,
    history_reader: Callable[[], tuple[list[dict[str, Any]], bool]],
    details_reader: Callable[[], dict[str, Any]],
) -> APIRouter:
    router = APIRouter()

    @router.get("/_internal/diagnostics", include_in_schema=False)
    async def diagnostics(request: Request) -> HTMLResponse:
        if not await asyncio.to_thread(trusted_nginx_peer, request):
            return page("Не найдено", "", status=404)
        return await diagnostic_page(
            health,
            history_reader,
            request,
            title="Аварийная диагностика",
            details_reader=details_reader,
        )

    return router
