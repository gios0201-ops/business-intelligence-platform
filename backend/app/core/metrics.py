# Modified for the Nova BI demo edition. See NOTICE.
"""Операционные метрики backend в формате Prometheus.

Метрики корректны при нескольких воркерах uvicorn. В production задана переменная
`PROMETHEUS_MULTIPROC_DIR` — отдельный tmpfs контейнера: каждый воркер пишет значения в свои
mmap-файлы, а `GET /metrics` суммирует файлы всех воркеров, поэтому ответ не зависит от того,
какой воркер принял запрос. Без переменной (разработка, тесты) значения живут в памяти
процесса. Режим выбирает сама библиотека при импорте, до создания первой метрики.

Метки — только из закрытых наборов значений: маршрут пишется шаблоном
(`/api/v1/admin/imports/{batch_id}`), а не фактическим путём; email, batch_id, request_id,
имя файла и пользователь в метки не попадают. Код входа не попадает никуда.
"""

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Final

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    disable_created_metrics,
    generate_latest,
)
from prometheus_client.multiprocess import MultiProcessCollector

MULTIPROCESS_DIR_ENV: Final = "PROMETHEUS_MULTIPROC_DIR"

_multiprocess_dir = os.environ.get(MULTIPROCESS_DIR_ENV)
if _multiprocess_dir is not None and not os.path.isdir(_multiprocess_dir):
    # Иначе библиотека писала бы файлы метрик в текущий каталог или падала на первом запросе.
    raise RuntimeError(f"{MULTIPROCESS_DIR_ENV} must point to an existing directory")
MULTIPROCESS: Final = _multiprocess_dir is not None

# Серии `*_created` в режиме нескольких процессов не собираются: отключаем их везде, чтобы
# вывод разработки и production совпадал.
disable_created_metrics()

SUCCESS: Final = "success"
REJECTED: Final = "rejected"
FAILURE: Final = "failure"
UNKNOWN: Final = "unknown"
UNMATCHED_ROUTE: Final = "unmatched"
OTHER_METHOD: Final = "OTHER"
HTTP_METHODS: Final = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})

# Применение 50 000 строк занимает около 12 с (этап 13C): верхние корзины — с запасом.
IMPORT_BUCKETS: Final = (0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0)

REGISTRY: Final = CollectorRegistry()

HTTP_REQUESTS: Final = Counter(
    "nova_bi_http_requests_total",
    "HTTP requests completed by the backend",
    ("method", "route", "status_class"),
    registry=REGISTRY,
)
HTTP_REQUEST_DURATION: Final = Histogram(
    "nova_bi_http_request_duration_seconds",
    "HTTP request duration in the backend",
    ("method", "route"),
    registry=REGISTRY,
)

DASHBOARD_REQUESTS: Final = Counter(
    "nova_bi_dashboard_requests_total",
    "Dashboard calculations by outcome",
    ("mode", "outcome"),
    registry=REGISTRY,
)
DASHBOARD_DURATION: Final = Histogram(
    "nova_bi_dashboard_duration_seconds",
    "Dashboard calculation duration",
    ("mode",),
    registry=REGISTRY,
)

IMPORT_OPERATIONS: Final = Counter(
    "nova_bi_import_operations_total",
    "Admin import operations (upload with validation, apply, rollback) by outcome",
    ("operation", "dataset_type", "outcome"),
    registry=REGISTRY,
)
IMPORT_DURATION: Final = Histogram(
    "nova_bi_import_operation_duration_seconds",
    "Admin import operation duration",
    ("operation", "dataset_type"),
    buckets=IMPORT_BUCKETS,
    registry=REGISTRY,
)
IMPORT_VALIDATION_ISSUES: Final = Counter(
    "nova_bi_import_validation_issues_total",
    "Validation issues found in uploaded files",
    ("dataset_type", "severity"),
    registry=REGISTRY,
)

OTP_REQUESTS: Final = Counter(
    "nova_bi_auth_otp_requests_total",
    "Login code requests: issued, ignored (unknown user or domain) or throttled",
    ("outcome",),
    registry=REGISTRY,
)
OTP_VERIFICATIONS: Final = Counter(
    "nova_bi_auth_otp_verifications_total",
    "Login code verifications by outcome",
    ("outcome",),
    registry=REGISTRY,
)
SMTP_DELIVERIES: Final = Counter(
    "nova_bi_smtp_deliveries_total",
    "Login code emails handed over to the SMTP server by outcome",
    ("outcome",),
    registry=REGISTRY,
)

READINESS_FAILURES: Final = Counter(
    "nova_bi_readiness_failures_total",
    "Failed readiness checks by component",
    ("component",),
    registry=REGISTRY,
)

# Серии с заранее известными метками видны с нуля: отсутствие сбоев отличимо от отсутствия
# метрики.
for _outcome in ("issued", "ignored", "throttled"):
    OTP_REQUESTS.labels(outcome=_outcome)
for _outcome in (SUCCESS, FAILURE):
    OTP_VERIFICATIONS.labels(outcome=_outcome)
    SMTP_DELIVERIES.labels(outcome=_outcome)
for _component in ("database", "schema", "storage"):
    READINESS_FAILURES.labels(component=_component)


def status_class(status: int) -> str:
    """`200` → `2xx`; нестандартный код не порождает новую серию."""
    return f"{status // 100}xx" if 100 <= status <= 599 else "other"


def http_method(method: str) -> str:
    """Метод запроса в закрытом наборе: произвольный токен метода не создаёт серию."""
    return method if method in HTTP_METHODS else OTHER_METHOD


def observe_http_request(*, method: str, route: str, status: int, seconds: float) -> None:
    method = http_method(method)
    HTTP_REQUESTS.labels(method=method, route=route, status_class=status_class(status)).inc()
    HTTP_REQUEST_DURATION.labels(method=method, route=route).observe(seconds)


@dataclass(slots=True)
class Operation:
    """Отслеживаемая операция: метки можно уточнить в блоке, итог известен после выхода."""

    labels: dict[str, str]
    outcome: str = FAILURE
    error_type: str | None = None
    seconds: float = 0.0


@contextmanager
def track_operation(
    total: Counter,
    duration: Histogram,
    *,
    rejections: tuple[type[BaseException], ...] = (),
    **labels: str,
) -> Iterator[Operation]:
    """Итог и длительность операции: `success`, `rejected` (ожидаемый отказ) или `failure`.

    Исключение не перехватывается — только учитывается и поднимается дальше.
    """
    operation = Operation(labels=dict(labels))
    started = time.perf_counter()
    try:
        yield operation
        operation.outcome = SUCCESS
    except rejections as exc:
        operation.outcome, operation.error_type = REJECTED, type(exc).__name__
        raise
    except BaseException as exc:
        operation.error_type = type(exc).__name__
        raise
    finally:
        operation.seconds = time.perf_counter() - started
        duration.labels(**operation.labels).observe(operation.seconds)
        total.labels(**operation.labels, outcome=operation.outcome).inc()


def render_latest() -> tuple[bytes, str]:
    """Текст метрик и его тип содержимого; в production — сумма по всем воркерам."""
    if MULTIPROCESS:
        registry = CollectorRegistry()
        MultiProcessCollector(registry)
        return generate_latest(registry), CONTENT_TYPE_LATEST
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
