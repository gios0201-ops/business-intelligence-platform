"""Нормализация HTTP origin для проверки CSRF (D71, D72).

Origin сравнивается целиком: схема, хост и действующий порт. Подстроки, суффиксы и шаблоны не
используются. Порт по умолчанию (80 для http, 443 для https) опускается, поэтому
`http://localhost:80` и `http://localhost` — один origin.
"""

import ipaddress
import re
from typing import Final
from urllib.parse import urlsplit

DEFAULT_PORTS: Final = {"http": 80, "https": 443}
_HOSTNAME = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)


def normalize_origin(value: str) -> str:
    """`scheme://host[:port]` в каноническом виде. Всё, что не является origin, — `ValueError`."""
    raw = value.strip()
    if not raw or "*" in raw:
        raise ValueError("origin must be an exact value without wildcards")
    if any(char in raw for char in ("?", "#", "@", "\\", " ")):
        raise ValueError("origin must not contain credentials, query or fragment")
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise ValueError("origin scheme must be http or https")
    if parts.path:
        raise ValueError("origin must not contain a path")
    host = parts.hostname
    if not host:
        raise ValueError("origin must contain a host")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("origin port is invalid") from exc
    if ":" in host:
        try:
            host = f"[{ipaddress.IPv6Address(host).compressed}]"
        except ValueError as exc:
            raise ValueError("origin host is invalid") from exc
    elif not _HOSTNAME.fullmatch(host):
        raise ValueError("origin host is invalid")
    effective_port = port if port is not None else DEFAULT_PORTS[scheme]
    suffix = "" if effective_port == DEFAULT_PORTS[scheme] else f":{effective_port}"
    return f"{scheme}://{host}{suffix}"


def try_normalize_origin(value: str) -> str | None:
    """Для заголовка запроса: некорректное значение (включая `null`) — `None`."""
    try:
        return normalize_origin(value)
    except ValueError:
        return None
