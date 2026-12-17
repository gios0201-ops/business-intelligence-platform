"""Готовность backend обслуживать рабочие запросы (readiness).

Liveness (`GET /api/health`) отвечает только на вопрос «жив ли процесс». Readiness
(`GET /api/health/ready`) проверяет зависимости, без которых рабочие запросы не выполнить:

* `database` — соединение из общего пула приложения и `SELECT 1`;
* `schema`   — ревизия Alembic в БД совпадает с единственной head миграций в коде;
* `storage`  — каталог загрузок существует и доступен на запись: временный файл создаётся и
  сразу удаляется.

SMTP в готовность не входит: без почты не выдаются только коды входа, остальная работа
продолжается. Сбой доставки виден по событию `smtp_delivery_failure` и метрике.

Каждая проверка ограничена по времени (`PROBE_TIMEOUT_SECONDS`): зависший пул, соединение или
диск дают ответ «не готов», а не зависший запрос. Результат не кешируется — каждый вызов
проверяет зависимости заново, поэтому после их восстановления готовность возвращается без
перезапуска. Кешируется только head миграций кода: он не меняется до пересборки образа.
"""

import errno
import logging
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path
from typing import Final

import anyio
import anyio.to_thread
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import ProgrammingError, SQLAlchemyError

from app.core import metrics

logger = logging.getLogger(__name__)

OK: Final = "ok"
UNAVAILABLE: Final = "unavailable"
MISMATCH: Final = "mismatch"
UNKNOWN: Final = "unknown"

# Healthcheck контейнера ждёт ответа 3 с: проверки укладываются с запасом.
PROBE_TIMEOUT_SECONDS: Final = 2.0
# Ограничение запросов проверки — только в её транзакции (SET LOCAL), не глобально.
STATEMENT_TIMEOUT_MS: Final = 1000
# Суффикс `.part`: если процесс прервётся между созданием и удалением пробного файла, остаток
# будет классифицирован уборкой хранилища как временный артефакт и удалён после отсрочки.
STORAGE_PROBE_PREFIX: Final = "readiness-"
STORAGE_PROBE_SUFFIX: Final = ".part"
UNDEFINED_TABLE_SQLSTATE: Final = "42P01"

BACKEND_DIR: Final = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class Readiness:
    database: str
    schema: str
    storage: str

    @property
    def ready(self) -> bool:
        return self.database == OK and self.schema == OK and self.storage == OK

    def as_dict(self) -> dict[str, str]:
        return {
            "status": "ok" if self.ready else "error",
            "database": self.database,
            "schema": self.schema,
            "storage": self.storage,
        }


def _log_failure(component: str, reason: str, **fields: object) -> None:
    logger.warning(
        "readiness_check_failed",
        extra={"event_fields": {"component": component, "reason": reason, **fields}},
    )


@cache
def code_schema_head() -> str:
    """Единственная head миграций в коде; читается один раз на процесс."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    heads = ScriptDirectory.from_config(config).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"expected exactly one Alembic head, found {len(heads)}")
    return heads[0]


def _database_revisions(connection: Connection) -> frozenset[str]:
    try:
        rows = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalars()
        return frozenset(rows)
    except ProgrammingError as exc:
        if getattr(exc.orig, "sqlstate", None) == UNDEFINED_TABLE_SQLSTATE:
            # Схема не создавалась миграциями: это расхождение, а не недоступность БД.
            return frozenset()
        raise


def probe_database(engine: Engine) -> tuple[str, str]:
    """Состояние БД и ревизии схемы. Подробности — только в журнал."""
    try:
        expected: str | None = code_schema_head()
    except Exception as exc:  # сбой чтения миграций образа не должен ронять проверку
        logger.error(
            "readiness_check_failed",
            exc_info=exc,
            extra={"event_fields": {"component": "schema", "reason": "code_head_unavailable"}},
        )
        expected = None

    database, schema = UNAVAILABLE, UNKNOWN
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
            connection.exec_driver_sql("SELECT 1")
            database = OK
            revisions = _database_revisions(connection)
    except SQLAlchemyError as exc:
        # Текст ошибки драйвера может содержать адрес и имя пользователя БД: пишется только тип.
        component = "schema" if database == OK else "database"
        _log_failure(component, "error", error_type=type(exc).__name__)
        return database, schema

    if expected is None:
        return database, UNKNOWN
    if revisions != {expected}:
        _log_failure(
            "schema",
            "mismatch",
            database_revisions=sorted(revisions),
            code_head=expected,
        )
        return database, MISMATCH
    return database, OK


def probe_storage(directory: Path) -> str:
    """Каталог загрузок существует, в нём можно создать, записать и удалить файл."""
    if not directory.is_dir():
        _log_failure("storage", "not_a_directory")
        return UNAVAILABLE
    try:
        descriptor, name = tempfile.mkstemp(
            prefix=STORAGE_PROBE_PREFIX, suffix=STORAGE_PROBE_SUFFIX, dir=directory
        )
        try:
            try:
                os.write(descriptor, b"ready")
            finally:
                os.close(descriptor)
        finally:
            os.unlink(name)
    except OSError as exc:
        code = errno.errorcode.get(exc.errno, "unknown") if exc.errno else "unknown"
        _log_failure("storage", "error", error_type=type(exc).__name__, errno=code)
        return UNAVAILABLE
    return OK


async def _bounded[T](probe: Callable[[], T], *, component: str, fallback: T, timeout: float) -> T:
    with anyio.move_on_after(timeout):
        # Поток, не уложившийся в срок, оставляется дорабатывать сам: ответ не ждёт его.
        return await anyio.to_thread.run_sync(probe, abandon_on_cancel=True)
    _log_failure(component, "timeout", timeout_seconds=timeout)
    return fallback


async def check_readiness(
    engine: Engine, storage_dir: Path, *, timeout: float = PROBE_TIMEOUT_SECONDS
) -> Readiness:
    """Проверки БД и хранилища идут параллельно, каждая — не дольше `timeout`."""
    database_state: tuple[str, str] = (UNAVAILABLE, UNKNOWN)
    storage_state = UNAVAILABLE

    async def run_database() -> None:
        nonlocal database_state
        database_state = await _bounded(
            partial(probe_database, engine),
            component="database",
            fallback=(UNAVAILABLE, UNKNOWN),
            timeout=timeout,
        )

    async def run_storage() -> None:
        nonlocal storage_state
        storage_state = await _bounded(
            partial(probe_storage, storage_dir),
            component="storage",
            fallback=UNAVAILABLE,
            timeout=timeout,
        )

    async with anyio.create_task_group() as group:
        group.start_soon(run_database)
        group.start_soon(run_storage)

    database, schema = database_state
    readiness = Readiness(database=database, schema=schema, storage=storage_state)
    if readiness.database != OK:
        metrics.READINESS_FAILURES.labels(component="database").inc()
    elif readiness.schema != OK:
        # При недоступной БД ревизия неизвестна: это не отдельный сбой схемы.
        metrics.READINESS_FAILURES.labels(component="schema").inc()
    if readiness.storage != OK:
        metrics.READINESS_FAILURES.labels(component="storage").inc()
    return readiness
