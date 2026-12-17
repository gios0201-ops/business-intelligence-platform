"""`GET /metrics` — операционные метрики в формате Prometheus (`app.core.metrics`).

Эндпоинт внутренний: он вне `/api/`, а project Nginx проксирует в backend только `/api/`,
поэтому снаружи `/metrics` получает SPA, а не метрики. Порт backend не публикуется; метрики
доступны только из сетей Docker проекта. В OpenAPI не входит.
"""

from typing import Final

from fastapi import APIRouter, Response

from app.core import metrics

NO_STORE: Final = {"Cache-Control": "no-store"}

router = APIRouter(tags=["metrics"])


@router.get("/metrics", include_in_schema=False)
def read_metrics() -> Response:
    payload, content_type = metrics.render_latest()
    return Response(content=payload, media_type=content_type, headers=NO_STORE)
