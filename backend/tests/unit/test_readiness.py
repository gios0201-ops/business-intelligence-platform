# Modified for the Nova BI demo edition. See NOTICE.
"""Readiness без БД: хранилище, ограничение времени проверок, head миграций, учёт сбоев.

Отказ записи на read-only файловой системе моделируется подменой границы (`mkstemp`), а не
`chmod`: под root права не мешают записи, и тест проходил бы ложно. Настоящий read-only том
проверяется на изолированном production-like стеке.
"""

import errno
import logging
import threading
import time
from functools import partial
from pathlib import Path

import anyio
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from app.core import readiness
from app.services.imports.application import storage_audit
from app.services.imports.application.storage import validate_storage_key
from tests.observability_helpers import events, sample

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_storage_probe_leaves_no_files(tmp_path: Path) -> None:
    assert readiness.probe_storage(tmp_path) == readiness.OK
    assert list(tmp_path.iterdir()) == []


def test_missing_storage_directory_is_unavailable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)

    assert readiness.probe_storage(tmp_path / "missing") == readiness.UNAVAILABLE

    [failure] = events(caplog.records, "readiness_check_failed")
    assert (failure["component"], failure["reason"]) == ("storage", "not_a_directory")


def test_file_instead_of_storage_directory_is_unavailable(tmp_path: Path) -> None:
    path = tmp_path / "uploads"
    path.write_text("not a directory")

    assert readiness.probe_storage(path) == readiness.UNAVAILABLE


def test_read_only_storage_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def read_only(*args: object, **kwargs: object) -> tuple[int, str]:
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(readiness.tempfile, "mkstemp", read_only)
    caplog.set_level(logging.WARNING)

    assert readiness.probe_storage(tmp_path) == readiness.UNAVAILABLE

    [failure] = events(caplog.records, "readiness_check_failed")
    assert (failure["component"], failure["errno"]) == ("storage", "EROFS")


def test_failed_write_still_removes_probe_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def disk_full(descriptor: int, data: bytes) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(readiness.os, "write", disk_full)

    assert readiness.probe_storage(tmp_path) == readiness.UNAVAILABLE
    assert list(tmp_path.iterdir()) == []


def test_leftover_probe_file_is_removable_by_storage_cleanup() -> None:
    """Если процесс умрёт между созданием и удалением пробного файла, остаток уберёт уборка."""
    key = f"{readiness.STORAGE_PROBE_PREFIX}x1y2z3_w{readiness.STORAGE_PROBE_SUFFIX}"

    assert validate_storage_key(key) == key
    assert storage_audit._classify(key, set(), set()) == storage_audit.CATEGORY_STAGING
    assert storage_audit.CATEGORY_STAGING in storage_audit.DELETABLE_CATEGORIES


def test_code_head_is_read_from_migrations() -> None:
    script = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))

    assert readiness.code_schema_head() == script.get_current_head()


def test_several_code_heads_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    class TwoHeads:
        def get_heads(self) -> tuple[str, str]:
            return ("a1", "b2")

    monkeypatch.setattr(readiness.ScriptDirectory, "from_config", lambda config: TwoHeads())
    readiness.code_schema_head.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="exactly one Alembic head"):
            readiness.code_schema_head()
    finally:
        readiness.code_schema_head.cache_clear()


def test_readiness_contract() -> None:
    ready = readiness.Readiness(database="ok", schema="ok", storage="ok")
    broken = readiness.Readiness(database="ok", schema="mismatch", storage="ok")

    assert ready.ready and not broken.ready
    assert ready.as_dict() == {"status": "ok", "database": "ok", "schema": "ok", "storage": "ok"}
    assert broken.as_dict()["status"] == "error"


def _check(timeout: float = readiness.PROBE_TIMEOUT_SECONDS) -> readiness.Readiness:
    # Движок не используется: проверки подменены в тестах.
    engine: Engine = None  # type: ignore[assignment]
    return anyio.run(partial(readiness.check_readiness, engine, Path("/unused"), timeout=timeout))


def test_stuck_probes_answer_not_ready_within_the_timeout(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    release = threading.Event()

    def stuck_database(engine: Engine) -> tuple[str, str]:
        release.wait(10)
        return readiness.OK, readiness.OK

    def stuck_storage(directory: Path) -> str:
        release.wait(10)
        return readiness.OK

    monkeypatch.setattr(readiness, "probe_database", stuck_database)
    monkeypatch.setattr(readiness, "probe_storage", stuck_storage)
    caplog.set_level(logging.WARNING)

    started = time.perf_counter()
    try:
        result = _check(timeout=0.2)
    finally:
        release.set()

    # Обе проверки идут параллельно: ответ — через один срок, а не через их сумму.
    assert time.perf_counter() - started < 1.0
    assert result == readiness.Readiness(
        database=readiness.UNAVAILABLE, schema=readiness.UNKNOWN, storage=readiness.UNAVAILABLE
    )
    reasons = {
        (line["component"], line["reason"])
        for line in events(caplog.records, "readiness_check_failed")
    }
    assert reasons == {("database", "timeout"), ("storage", "timeout")}


def test_failures_are_counted_by_component(monkeypatch: pytest.MonkeyPatch) -> None:
    def counts() -> tuple[float, float, float]:
        return tuple(  # type: ignore[return-value]
            sample("nova_bi_readiness_failures_total", component=component)
            for component in ("database", "schema", "storage")
        )

    monkeypatch.setattr(readiness, "probe_storage", lambda directory: readiness.OK)

    monkeypatch.setattr(
        readiness, "probe_database", lambda engine: (readiness.UNAVAILABLE, readiness.UNKNOWN)
    )
    before = counts()
    assert not _check().ready
    assert counts() == (before[0] + 1, before[1], before[2])

    monkeypatch.setattr(
        readiness, "probe_database", lambda engine: (readiness.OK, readiness.MISMATCH)
    )
    before = counts()
    assert not _check().ready
    assert counts() == (before[0], before[1] + 1, before[2])

    monkeypatch.setattr(readiness, "probe_database", lambda engine: (readiness.OK, readiness.OK))
    before = counts()
    assert _check().ready
    assert counts() == before
