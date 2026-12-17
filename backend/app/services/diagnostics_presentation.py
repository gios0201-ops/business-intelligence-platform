# Modified for the Nova BI demo edition. See NOTICE.
"""Presentation only. Existing readers/filtering/redaction/guards remain authoritative."""

import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.services.incident_core import copy_diagnostics

ASSET_DIR = Path("/opt/nova-bi/diagnostics")
if not ASSET_DIR.exists():
    ASSET_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist-diagnostics"


@lru_cache(maxsize=1)
def assets() -> tuple[str, str]:
    return (
        (ASSET_DIR / "diagnostics.css").read_text(),
        (ASSET_DIR / "diagnostics.js").read_text().replace("</script", "<\\/script"),
    )


def render_internal_page(
    title: str,
    fallback: str,
    health: dict[str, str],
    rows: list[dict[str, Any]],
    available: bool,
    mail: dict[str, Any],
    request: Request,
) -> HTMLResponse:
    from app.services.emergency_diagnostics import page

    try:
        stylesheet, script = assets()
    except OSError:
        # Keep diagnostics readable even if an operator runs source without built UI assets.
        return page(title, fallback)
    payload = {
        "health": health,
        "incidents": [{**row, "copy_payload": copy_diagnostics(row)} for row in rows],
        "history_available": available,
        "mail": mail,
        "updated_at": time.time(),
        "filters": {
            "q": request.query_params.get("q", "")[:128],
            "status": request.query_params.get("status", ""),
            "severity": request.query_params.get("severity", ""),
            "category": request.query_params.get("category", ""),
            "days": request.query_params.get("days", "30"),
        },
    }
    encoded = (
        json.dumps(payload, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    content = (
        '<div id="diagnostics-root">'
        + fallback
        + '</div><script type="application/json" id="diagnostics-data">'
        + encoded
        + "</script>"
    )
    return page(title, content, stylesheet=stylesheet, script=script)
