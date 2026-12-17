"""Fail-safe PostgreSQL persistence with atomic deduplication and bounded retention."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from sqlalchemy import Engine, delete, select, text, update

from app.models.incident import IncidentTable
from app.services.incident_core import CURRENT_REQUEST_ID, FallbackHistory, incident, safe_output

logger = logging.getLogger(__name__)
_recording: ContextVar[bool] = ContextVar("incident_recording", default=False)


def _warn(event: str) -> None:
    try:
        logger.warning(event)
    except Exception:
        # A broken logging handler cannot change the application's error path.
        return


class IncidentStore:
    def __init__(self, engine: Callable[[], Engine], service: str) -> None:
        self.engine = engine
        self.service = service
        self.fallback = FallbackHistory()
        self._lock = threading.Lock()
        self._retry_at = 0.0
        self._recovery_at: dict[str, float] = {}

    def record(
        self,
        component: str,
        category: str,
        exc: BaseException | None = None,
        *,
        request_id: str | None = None,
        stage: str | None = None,
        endpoint: str | None = None,
    ) -> None:
        if _recording.get():
            return
        token = _recording.set(True)
        request_id = request_id or CURRENT_REQUEST_ID.get()
        try:
            if exc is not None:
                module = type(exc).__module__
                if module.startswith(("sqlalchemy", "psycopg", "asyncpg")):
                    component, category = "Database", "DATABASE"
                elif module.startswith("redis"):
                    component, category = "Redis", "REDIS"
            row = incident(
                self.service,
                component,
                category,
                exc,
                request_id=request_id,
                stage=stage,
                endpoint=endpoint,
            )
            self.fallback.record(row)
            with self._lock:
                self._recovery_at.pop(component, None)
                if time.monotonic() < self._retry_at:
                    return
            engine = self.engine()
            with engine.begin() as connection:
                if engine.dialect.name == "postgresql":
                    connection.execute(text("SET LOCAL statement_timeout = '1000ms'"))
                    # Serialize retention with insertion: the bound holds across workers.
                    connection.execute(text("SELECT pg_advisory_xact_lock(904126)"))
                connection.execute(
                    text(
                        "INSERT INTO system_incidents "
                        "(id,payload,first_seen,last_seen,occurrence_count,status,recovered_at) "
                        "VALUES (:id,:payload,:first_seen,:last_seen,1,'ACTIVE',NULL) "
                        "ON CONFLICT (id) DO UPDATE SET "
                        "payload=excluded.payload,last_seen=excluded.last_seen,"
                        "occurrence_count=system_incidents.occurrence_count+1,"
                        "status='ACTIVE',recovered_at=NULL"
                    ),
                    {
                        "id": row["id"],
                        "payload": json.dumps(row),
                        "first_seen": row["first_seen"],
                        "last_seen": row["last_seen"],
                    },
                )
                connection.execute(
                    delete(IncidentTable).where(
                        IncidentTable.c.last_seen < time.time() - 30 * 86400,
                    )
                )
                stale = (
                    select(IncidentTable.c.id)
                    .order_by(
                        IncidentTable.c.last_seen.desc(),
                        IncidentTable.c.id,
                    )
                    .offset(5000)
                    .limit(5000)
                )
                connection.execute(delete(IncidentTable).where(IncidentTable.c.id.in_(stale)))
        except Exception:
            # No exception text, logging handler integration or recursive recording.
            with self._lock:
                self._retry_at = time.monotonic() + 15
            _warn("INCIDENT_STORAGE_UNAVAILABLE")
        finally:
            _recording.reset(token)

    def latest(self) -> tuple[list[dict[str, Any]], bool]:
        try:
            engine = self.engine()
            with engine.connect() as connection:
                if engine.dialect.name == "postgresql":
                    connection.execute(text("SET LOCAL statement_timeout = '1000ms'"))
                rows = connection.execute(
                    select(IncidentTable).order_by(IncidentTable.c.last_seen.desc()).limit(100),
                ).mappings()
                result = []
                for row in rows:
                    payload = json.loads(row["payload"])
                    payload.update(
                        {
                            key: row[key]
                            for key in (
                                "id",
                                "first_seen",
                                "last_seen",
                                "occurrence_count",
                                "status",
                                "recovered_at",
                            )
                        }
                    )
                    result.append(safe_output(payload))
                return result, True
        except Exception:
            return self.fallback.latest(), False

    def recover(self, component: str, *, dependency_only: bool = False) -> None:
        self.fallback.recover(component, dependency_only=dependency_only)
        with self._lock:
            if time.monotonic() < self._recovery_at.get(component, 0):
                return
            self._recovery_at[component] = time.monotonic() + 15
        try:
            engine = self.engine()
            with engine.begin() as connection:
                if engine.dialect.name == "postgresql":
                    connection.execute(text("SET LOCAL statement_timeout = '1000ms'"))
                # Component comes from fixed server-side health sources, never the client.
                active = connection.execute(
                    select(IncidentTable.c.id, IncidentTable.c.payload)
                    .where(
                        IncidentTable.c.status == "ACTIVE",
                    )
                    .limit(5000),
                ).mappings()
                ids = [
                    row["id"]
                    for row in active
                    if json.loads(row["payload"]).get("component") == component
                    and (
                        not dependency_only
                        or json.loads(row["payload"]).get("exception_type")
                        in {
                            "OSError",
                            "TimeoutError",
                            "ConnectionError",
                            "ConnectionRefusedError",
                            "OperationalError",
                            "DBAPIError",
                        }
                    )
                ]
                if ids:
                    connection.execute(
                        update(IncidentTable)
                        .where(
                            IncidentTable.c.id.in_(ids),
                        )
                        .values(status="RECOVERED", recovered_at=time.time())
                    )
        except Exception:
            _warn("INCIDENT_RECOVERY_STORAGE_UNAVAILABLE")
