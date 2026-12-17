# Modified for the Nova BI demo edition. See NOTICE.
"""Операционные метрики: HTTP-счётчики, итоги операций, закрытые метки, несколько воркеров."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry, Counter, Histogram
from prometheus_client.parser import text_string_to_metric_families

from app.core import metrics
from app.main import app
from tests.observability_helpers import sample

client = TestClient(app)
BACKEND_DIR = Path(__file__).resolve().parents[2]
REQUEST_ID = "fedcba9876543210fedcba9876543210"
# Любая новая метка — осознанное решение: идентификаторы (email, batch_id, request_id, имя
# файла, пользователь) метками быть не могут.
ALLOWED_LABELS = frozenset(
    {
        "method",
        "route",
        "status_class",
        "mode",
        "outcome",
        "operation",
        "dataset_type",
        "severity",
        "component",
        "le",
    }
)


# Значение, которое подставляется вместо параметра пути (`{batch_id}` → `/…/4242`): в метках
# его быть не должно.
SENTINEL = "4242"


def label_values(exposition: str) -> set[str]:
    """Значения меток экспозиции — без числовых значений серий."""
    return {
        value
        for family in text_string_to_metric_families(exposition)
        for series in family.samples
        for value in series.labels.values()
    }


def assert_absent_from_labels(exposition: str, needle: str) -> None:
    """Проверяет, что идентификатор не попал ни в одну метку.

    Поиск подстроки по всему тексту `/metrics` для этого не годится: та же
    последовательность цифр встречается внутри длительностей и счётчиков и давала ложные
    срабатывания (нестабильный тест маршрутных меток).
    """
    offenders = sorted(value for value in label_values(exposition) if needle in value)
    assert not offenders, offenders


def test_metrics_endpoint_serves_prometheus_text() -> None:
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"
    families = {family.name for family in text_string_to_metric_families(response.text)}
    assert {
        "nova_bi_http_requests",
        "nova_bi_http_request_duration_seconds",
        "nova_bi_dashboard_requests",
        "nova_bi_import_operations",
        "nova_bi_import_validation_issues",
        "nova_bi_auth_otp_requests",
        "nova_bi_auth_otp_verifications",
        "nova_bi_smtp_deliveries",
        "nova_bi_readiness_failures",
    } <= families


def test_metrics_endpoint_is_outside_the_api_schema() -> None:
    assert "/metrics" not in client.get("/api/openapi.json").json()["paths"]


def test_http_request_increments_counter_and_duration() -> None:
    labels = {"method": "GET", "route": "/api/health"}
    before = sample("nova_bi_http_requests_total", **labels, status_class="2xx")
    durations = sample("nova_bi_http_request_duration_seconds_count", **labels)
    duration_sum = sample("nova_bi_http_request_duration_seconds_sum", **labels)

    assert client.get("/api/health").status_code == 200

    assert sample("nova_bi_http_requests_total", **labels, status_class="2xx") == before + 1
    assert sample("nova_bi_http_request_duration_seconds_count", **labels) == durations + 1
    assert sample("nova_bi_http_request_duration_seconds_sum", **labels) > duration_sum


def test_client_errors_are_counted_by_status_class() -> None:
    labels = {"method": "GET", "route": "/api/v1/auth/me", "status_class": "4xx"}
    before = sample("nova_bi_http_requests_total", **labels)

    assert client.get("/api/v1/auth/me").status_code == 401

    assert sample("nova_bi_http_requests_total", **labels) == before + 1


def test_identifiers_in_path_stay_out_of_labels() -> None:
    labels = {"method": "GET", "route": "/api/v1/admin/imports/{batch_id}", "status_class": "4xx"}
    before = sample("nova_bi_http_requests_total", **labels)

    assert client.get("/api/v1/admin/imports/918273645").status_code == 401

    assert sample("nova_bi_http_requests_total", **labels) == before + 1
    assert_absent_from_labels(client.get("/metrics").text, "918273645")


def test_unknown_paths_and_methods_share_one_series() -> None:
    labels = {"method": "OTHER", "route": metrics.UNMATCHED_ROUTE, "status_class": "4xx"}
    before = sample("nova_bi_http_requests_total", **labels)

    assert client.request("BREW", "/no-such-path-5f3c").status_code == 404

    assert sample("nova_bi_http_requests_total", **labels) == before + 1
    text = client.get("/metrics").text
    assert "no-such-path" not in text
    assert "BREW" not in text


def test_metric_labels_come_from_a_closed_set() -> None:
    client.get("/api/health", headers={"X-Request-ID": REQUEST_ID})
    client.get("/api/v1/dashboard", params={"year": 2026})

    for family in metrics.REGISTRY.collect():
        assert family.name.startswith("nova_bi_")
        for series in family.samples:
            assert set(series.labels) <= ALLOWED_LABELS, series
    assert_absent_from_labels(client.get("/metrics").text, REQUEST_ID)


@pytest.mark.parametrize(
    ("status", "expected"),
    [(200, "2xx"), (204, "2xx"), (307, "3xx"), (404, "4xx"), (503, "5xx"), (99, "other")],
)
def test_status_class(status: int, expected: str) -> None:
    assert metrics.status_class(status) == expected


def test_http_method_outside_the_known_set_is_folded() -> None:
    assert metrics.http_method("PATCH") == "PATCH"
    assert metrics.http_method("PROPFIND") == metrics.OTHER_METHOD


class ExpectedRefusal(Exception):
    pass


def test_track_operation_counts_success_rejection_and_failure() -> None:
    registry = CollectorRegistry()
    total = Counter("test_operations_total", "test", ("kind", "outcome"), registry=registry)
    duration = Histogram("test_operation_seconds", "test", ("kind",), registry=registry)

    def track() -> object:
        return metrics.track_operation(total, duration, rejections=(ExpectedRefusal,), kind="x")

    with track() as succeeded:
        pass
    with pytest.raises(ExpectedRefusal), track() as rejected:
        raise ExpectedRefusal
    with pytest.raises(RuntimeError), track() as failed:
        raise RuntimeError("unexpected")

    def value(outcome: str) -> float | None:
        return registry.get_sample_value("test_operations_total", {"kind": "x", "outcome": outcome})

    assert (value("success"), value("rejected"), value("failure")) == (1, 1, 1)
    assert registry.get_sample_value("test_operation_seconds_count", {"kind": "x"}) == 3
    assert (succeeded.outcome, succeeded.error_type) == ("success", None)
    assert (rejected.outcome, rejected.error_type) == ("rejected", "ExpectedRefusal")
    assert (failed.outcome, failed.error_type) == ("failure", "RuntimeError")


# --- несколько воркеров -----------------------------------------------------------------------

WORKER = """
import sys
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
for _ in range(int(sys.argv[1])):
    assert client.get("/api/health").status_code == 200
"""

COLLECTOR = """
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app

Path(sys.argv[1]).write_text(TestClient(app).get("/metrics").text)
"""


def _python(code: str, *args: str, env: dict[str, str]) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", code, *args],
        cwd=BACKEND_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _finish(process: subprocess.Popen[str]) -> str:
    stdout, stderr = process.communicate(timeout=120)
    assert process.returncode == 0, stderr
    return stdout


def test_metrics_are_summed_across_worker_processes(tmp_path: Path) -> None:
    """Как два воркера uvicorn: разные процессы пишут, `/metrics` любого из них видит сумму."""
    env = {**os.environ, metrics.MULTIPROCESS_DIR_ENV: str(tmp_path)}

    workers = [_python(WORKER, "3", env=env), _python(WORKER, "4", env=env)]
    for worker in workers:
        _finish(worker)
    output = tmp_path.parent / f"{tmp_path.name}-exposition.txt"
    _finish(_python(COLLECTOR, str(output), env=env))
    exposition = output.read_text()

    values = {
        (series.name, tuple(sorted(series.labels.items()))): series.value
        for family in text_string_to_metric_families(exposition)
        for series in family.samples
    }
    health = (("method", "GET"), ("route", "/api/health"))
    assert values[("nova_bi_http_requests_total", (*health, ("status_class", "2xx")))] == 7
    assert values[("nova_bi_http_request_duration_seconds_count", health)] == 7
    counter_files = {path.name for path in tmp_path.glob("counter_*.db")}
    assert len(counter_files) >= 2, counter_files


def test_missing_multiprocess_directory_fails_at_startup(tmp_path: Path) -> None:
    env = {**os.environ, metrics.MULTIPROCESS_DIR_ENV: str(tmp_path / "missing")}

    process = _python("import app.core.metrics", env=env)
    _, stderr = process.communicate(timeout=60)

    assert process.returncode != 0
    assert "PROMETHEUS_MULTIPROC_DIR must point to an existing directory" in stderr


def _concrete(template: str) -> str:
    return re.sub(r"\{[^}]+\}", SENTINEL, template)


def test_every_api_route_is_labelled_with_its_full_template() -> None:
    """Эталон — пути OpenAPI: метка совпадает с шаблоном для каждого маршрута и метода."""
    paths = client.get("/api/openapi.json").json()["paths"]
    checked = 0
    for template, operations in paths.items():
        for method in operations:
            labels = {"method": method.upper(), "route": template}
            before = sum(
                sample("nova_bi_http_requests_total", **labels, status_class=status_class)
                for status_class in ("2xx", "3xx", "4xx", "5xx")
            )
            client.request(method.upper(), _concrete(template), json={})
            after = sum(
                sample("nova_bi_http_requests_total", **labels, status_class=status_class)
                for status_class in ("2xx", "3xx", "4xx", "5xx")
            )
            assert after == before + 1, (method, template)
            checked += 1
    assert checked >= 20
    # Подставленный сегмент пути не должен стать меткой. Проверяются только значения меток:
    # в числовых значениях (длительности, счётчики) цифры подстановки встречаются случайно.
    assert_absent_from_labels(client.get("/metrics").text, SENTINEL)


# --- регрессия: ложное срабатывание проверки меток ------------------------------------------

VALUE_WITH_SENTINEL = (
    "# TYPE nova_bi_http_request_duration_seconds histogram\n"
    'nova_bi_http_request_duration_seconds_sum{method="GET",route="/api/health"} 0.004242\n'
    'nova_bi_http_request_duration_seconds_count{method="GET",route="/api/health"} 4242.0\n'
)
LABEL_WITH_SENTINEL = (
    "# TYPE nova_bi_http_requests_total counter\n"
    'nova_bi_http_requests_total{method="GET",route="/api/v1/admin/imports/4242",'
    'status_class="4xx"} 1.0\n'
)


def test_sentinel_inside_numeric_values_is_not_a_label_hit() -> None:
    """Старое ложное срабатывание: цифры подстановки внутри длительности — не метка."""
    assert SENTINEL in VALUE_WITH_SENTINEL
    assert label_values(VALUE_WITH_SENTINEL) == {"GET", "/api/health"}
    assert_absent_from_labels(VALUE_WITH_SENTINEL, SENTINEL)


def test_sentinel_inside_a_label_is_still_detected() -> None:
    assert "/api/v1/admin/imports/4242" in label_values(LABEL_WITH_SENTINEL)
    with pytest.raises(AssertionError):
        assert_absent_from_labels(LABEL_WITH_SENTINEL, SENTINEL)
