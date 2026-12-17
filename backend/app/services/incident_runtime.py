"""BI diagnostics reuse the existing PostgreSQL pool and mail circuit."""

from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.services.auth.mail_health import MAIL_CIRCUIT
from app.services.incident_core import CachedHealth, safe_mail_details
from app.services.incident_storage import IncidentStore


@lru_cache
def diagnostics_engine() -> Engine:
    return create_engine(
        get_settings().sqlalchemy_url(),
        poolclass=NullPool,
        connect_args={"connect_timeout": 2},
    )


STORE = IncidentStore(diagnostics_engine, "BI")


def read_health() -> dict[str, str]:
    result = {"API": "AVAILABLE", "Database": "UNKNOWN", "Mail": "UNKNOWN"}
    try:
        with diagnostics_engine().connect() as connection:
            connection.execute(text("SET LOCAL statement_timeout = '1000ms'"))
            connection.execute(text("SELECT 1"))
    except Exception:
        result["Database"] = "UNAVAILABLE"
    else:
        result["Database"] = "AVAILABLE"
        STORE.recover("Database", dependency_only=True)
    try:
        if get_settings().auth_mail_provider == "smtp":
            result["Mail"] = MAIL_CIRCUIT.snapshot()["state"]
    except Exception:
        pass
    return result


HEALTH = CachedHealth(read_health)


def read_mail_details() -> dict[str, Any]:
    try:
        if get_settings().auth_mail_provider != "smtp":
            return safe_mail_details({})
        details = MAIL_CIRCUIT.snapshot()
        rows, _ = STORE.latest()
        mail = next((row for row in rows if row["component"] == "Mail"), None)
        if mail:
            details.update(
                safe_reason=mail["safe_details"], stage=mail["metadata_safe"].get("stage")
            )
        return safe_mail_details(details)
    except Exception:
        return safe_mail_details({})
