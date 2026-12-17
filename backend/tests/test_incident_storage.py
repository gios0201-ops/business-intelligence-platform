"""Isolated operational storage never touches application/business rows."""

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text

from app.models.incident import IncidentTable
from app.services.incident_storage import IncidentStore


def test_atomic_dedup_recovery_retention_and_fail_safe(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "incidents.db"))
    IncidentTable.create(engine)
    store = IncidentStore(lambda: engine, "BI")
    store.record("Mail", "MAIL", ConnectionRefusedError("secret"))
    store.record("Mail", "MAIL", ConnectionRefusedError("different secret"))
    rows, available = store.latest()
    assert available and len(rows) == 1
    assert rows[0]["occurrence_count"] == 2
    assert "secret" not in str(rows)
    store.recover("Mail")
    assert store.latest()[0][0]["status"] == "RECOVERED"
    assert store.latest()[0][0]["recovered_at"]
    store.record("Mail", "MAIL", TimeoutError())
    assert len(store.latest()[0]) == 2
    with engine.begin() as connection:
        connection.execute(text("UPDATE system_incidents SET last_seen=0"))
    store.record("API", "HTTP")
    assert len(store.latest()[0]) == 1
    IncidentTable.drop(engine)
    store.record("Mail", "MAIL", ConnectionRefusedError())
    assert store.latest()[1] is False
    assert store.latest()[0]


def test_storage_failure_and_recursion_are_bounded():
    called = []
    store = None

    def broken():
        called.append(1)
        store.record("Mail", "MAIL", RuntimeError("do-not-log"))
        raise RuntimeError("password=do-not-log")

    store = IncidentStore(broken, "BI")
    store.record("API", "HTTP")
    store.record("API", "HTTP")
    assert len(called) == 1
    assert store.fallback.latest()[0]["occurrence_count"] == 2


def test_dependency_recovery_does_not_resolve_application_errors(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "recovery.db"))
    IncidentTable.create(engine)
    store = IncidentStore(lambda: engine, "BI")
    store.record("Database", "DATABASE", RuntimeError())
    store.record("Database", "DATABASE", TimeoutError())
    store.recover("Database", dependency_only=True)
    rows, available = store.latest()
    assert available
    assert {row["exception_type"]: row["status"] for row in rows} == {
        "RuntimeError": "ACTIVE",
        "TimeoutError": "RECOVERED",
    }
    fallback = store.fallback.latest()
    assert {row["exception_type"]: row["status"] for row in fallback} == {
        "RuntimeError": "ACTIVE",
        "TimeoutError": "RECOVERED",
    }


def test_broken_logger_does_not_break_recording(monkeypatch):
    from app.services import incident_storage

    def broken(*args, **kwargs):
        raise RuntimeError("do not expose logging or storage internals")

    monkeypatch.setattr(incident_storage.logger, "warning", broken)
    store = IncidentStore(broken, "BI")
    store.record("API", "HTTP")
    store.recover("API")
    assert len(store.fallback.latest()) == 1


def test_new_migration_upgrade_downgrade_reupgrade_preserves_existing_data(tmp_path):
    root = Path(__file__).resolve().parents[1]
    paths = list(root.glob("alembic/versions/0017_system_incidents.py"))
    paths += list(root.glob("migrations/versions/7d903b1a2c44_system_incidents.py"))
    assert len(paths) == 1
    spec = importlib.util.spec_from_file_location("isolated_incident_migration", paths[0])
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = create_engine("sqlite:///" + str(tmp_path / "migration.db"))
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE existing_business (value TEXT NOT NULL)"))
        connection.execute(text("INSERT INTO existing_business VALUES ('preserved')"))
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            module.upgrade()
            module.downgrade()
            module.upgrade()
        preserved = connection.execute(text("SELECT value FROM existing_business")).scalar()
        assert preserved == "preserved"
        assert connection.execute(text("SELECT count(*) FROM system_incidents")).scalar() == 0
