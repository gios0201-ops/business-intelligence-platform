# Modified for the Nova BI demo edition. See NOTICE.
"""Liveness и readiness на настоящей тестовой PostgreSQL.

* недоступность БД — TCP-прокси до тестовой БД, который останавливается и запускается снова
  на том же порту: приложение и движок те же, перезапуска нет;
* расхождение схемы — отдельная временная база (основная тестовая БД и её `alembic_version`
  не трогаются), удаляется после теста;
* хранилище — отсутствующий каталог и файл на месте каталога; настоящий read-only том
  проверяется на изолированном production-like стеке.
"""

import json
import secrets
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import URL, Engine, create_engine, pool

from app.core.config import get_settings
from app.core.database import build_engine, get_engine
from app.main import app
from tests.integration.auth_helpers import auth_settings
from tests.integration.conftest import alembic_config
from tests.integration.environment import require_integration_database_url
from tests.observability_helpers import events, json_lines, sample

LIVE = "/api/health"
READY = "/api/health/ready"
READY_BODY = {"status": "ok", "database": "ok", "schema": "ok", "storage": "ok"}
DB_PASSWORD = "readiness-db-password-marker"


class TcpProxy:
    """Пересылка TCP до PostgreSQL; `stop` рвёт все соединения, `start` слушает тот же порт."""

    def __init__(self, target: tuple[str, int]) -> None:
        self._target = target
        self._lock = threading.Lock()
        self._sockets: set[socket.socket] = set()
        self._listener: socket.socket | None = None
        self.port = 0

    def start(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", self.port))
        listener.listen()
        self.port = listener.getsockname()[1]
        self._listener = listener
        threading.Thread(target=self._accept, args=(listener,), daemon=True).start()

    def stop(self) -> None:
        listener, self._listener = self._listener, None
        if listener is not None:
            # shutdown будит поток, ждущий в accept; одного close для этого мало.
            self._close(listener)
        with self._lock:
            connections, self._sockets = self._sockets, set()
        for connection in connections:
            self._close(connection)

    def _accept(self, listener: socket.socket) -> None:
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            try:
                upstream = socket.create_connection(self._target, timeout=3)
            except OSError:
                client.close()
                continue
            with self._lock:
                self._sockets.update({client, upstream})
            for source, target in ((client, upstream), (upstream, client)):
                threading.Thread(target=self._pump, args=(source, target), daemon=True).start()

    def _pump(self, source: socket.socket, target: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                target.sendall(data)
        except OSError:
            pass
        finally:
            self._close(source)
            self._close(target)

    @staticmethod
    def _close(sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()


class Readiness:
    """Приложение с подменёнными движком и каталогом хранилища."""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def use(self, engine: Engine, storage_dir: Path) -> None:
        settings = auth_settings(import_storage_dir=storage_dir)
        app.dependency_overrides[get_engine] = lambda: engine
        app.dependency_overrides[get_settings] = lambda: settings

    def ready(self) -> Response:
        return self.client.get(READY)

    def live(self) -> Response:
        return self.client.get(LIVE)


@pytest.fixture
def health(migrated: Engine) -> Iterator[Readiness]:
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield Readiness(client)
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)


@pytest.fixture
def database_url(migrated: Engine) -> URL:
    return require_integration_database_url(get_settings())


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    directory = tmp_path / "uploads"
    directory.mkdir()
    return directory


@pytest.fixture
def app_engine(database_url: URL) -> Iterator[Engine]:
    """Движок с настройками приложения (пул, pre-ping, таймаут подключения)."""
    engine = build_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def proxy(database_url: URL) -> Iterator[TcpProxy]:
    tcp = TcpProxy((database_url.host or "localhost", database_url.port or 5432))
    tcp.start()
    yield tcp
    tcp.stop()


@pytest.fixture
def disposable_database(database_url: URL) -> Iterator[URL]:
    """Пустая временная база на тестовом сервере; удаляется вместе с соединениями."""
    name = f"nova_bi_readiness_{secrets.token_hex(4)}_test"
    admin = create_engine(database_url, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        yield database_url.set(database=name)
    finally:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.dispose()


def assert_body(response: Response, status: int, **components: str) -> None:
    assert response.status_code == status, response.text
    assert response.json() == {
        **READY_BODY,
        "status": "ok" if status == 200 else "error",
        **components,
    }
    assert response.headers["cache-control"] == "no-store"


def code_head() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


# --- A. всё доступно -----------------------------------------------------------------------------


def test_ready_when_database_schema_and_storage_are_available(
    health: Readiness, app_engine: Engine, storage: Path
) -> None:
    health.use(app_engine, storage)

    for _ in range(5):
        assert_body(health.ready(), 200)

    # Проверка берёт соединение из общего пула и возвращает его: новых подключений нет.
    assert app_engine.pool.checkedout() == 0
    assert app_engine.pool.checkedin() == 1
    assert list(storage.iterdir()) == []


# --- B, E, F. БД недоступна и возвращается -------------------------------------------------------


def test_database_outage_is_not_ready_and_recovers_without_restart(
    health: Readiness, database_url: URL, proxy: TcpProxy, storage: Path
) -> None:
    url = database_url.set(host="127.0.0.1", port=proxy.port)
    engine = build_engine(url)
    health.use(engine, storage)
    try:
        assert_body(health.ready(), 200)
        failures = sample("nova_bi_readiness_failures_total", component="database")

        proxy.stop()
        started = time.perf_counter()
        outage = health.ready()
        elapsed = time.perf_counter() - started

        assert_body(outage, 503, database="unavailable", schema="unknown")
        assert elapsed < 2.5
        if database_url.password:
            assert database_url.password not in outage.text
        assert DB_PASSWORD not in outage.text
        assert sample("nova_bi_readiness_failures_total", component="database") == failures + 1
        # Liveness не зависит от БД: процесс жив и отвечает.
        live = health.live()
        assert (live.status_code, live.json()) == (200, {"status": "ok"})

        proxy.start()
        assert_body(health.ready(), 200)
    finally:
        engine.dispose()


def test_unreachable_database_is_logged_without_connection_details(
    health: Readiness, database_url: URL, storage: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]
    engine = build_engine(
        database_url.set(host="127.0.0.1", port=closed_port, password=DB_PASSWORD)
    )
    health.use(engine, storage)
    caplog.set_level("WARNING")
    try:
        assert_body(health.ready(), 503, database="unavailable", schema="unknown")
    finally:
        engine.dispose()

    [failure] = events(caplog.records, "readiness_check_failed")
    assert (failure["component"], failure["error_type"]) == ("database", "OperationalError")
    # Текст ошибки драйвера (адрес, пользователь, причина) в журнал не попадает.
    log_text = json.dumps(json_lines(caplog.records), ensure_ascii=False)
    for fragment in (DB_PASSWORD, "127.0.0.1", database_url.username or "", "refused"):
        assert fragment not in log_text


# --- C. схема не совпадает -----------------------------------------------------------------------


def test_schema_mismatch_is_not_ready_and_recovers_without_restart(
    health: Readiness,
    disposable_database: URL,
    storage: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    engine = build_engine(disposable_database)
    health.use(engine, storage)
    caplog.set_level("WARNING")

    def execute(sql: str, **params: Any) -> None:
        with engine.begin() as connection:
            connection.exec_driver_sql(sql, params or None)

    try:
        # Схема не создавалась миграциями вовсе.
        assert_body(health.ready(), 503, schema="mismatch")

        execute("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)")
        execute("INSERT INTO alembic_version VALUES ('0000_older_revision')")
        failures = sample("nova_bi_readiness_failures_total", component="schema")
        assert_body(health.ready(), 503, schema="mismatch")
        assert sample("nova_bi_readiness_failures_total", component="schema") == failures + 1

        mismatch = events(caplog.records, "readiness_check_failed")[-1]
        assert mismatch["reason"] == "mismatch"
        assert mismatch["database_revisions"] == ["0000_older_revision"]
        assert mismatch["code_head"] == code_head()

        execute("UPDATE alembic_version SET version_num = %(head)s", head=code_head())
        assert_body(health.ready(), 200)
    finally:
        engine.dispose()


# --- D, E. хранилище -----------------------------------------------------------------------------


def test_storage_unavailable_is_not_ready_and_recovers_without_restart(
    health: Readiness, app_engine: Engine, tmp_path: Path
) -> None:
    directory = tmp_path / "uploads"
    health.use(app_engine, directory)

    assert_body(health.ready(), 503, storage="unavailable")

    directory.write_text("a file where the storage directory should be")
    assert_body(health.ready(), 503, storage="unavailable")

    directory.unlink()
    directory.mkdir()
    assert_body(health.ready(), 200)


def test_readiness_latency_is_tens_of_milliseconds(
    health: Readiness, app_engine: Engine, storage: Path
) -> None:
    health.use(app_engine, storage)
    health.ready()  # первое подключение пула и чтение head миграций

    durations = []
    for _ in range(20):
        started = time.perf_counter()
        assert health.ready().status_code == 200
        durations.append(time.perf_counter() - started)

    # Грубая граница без хрупкости: медиана ответа — доли секунды, а не секунды.
    assert sorted(durations)[len(durations) // 2] < 0.25
