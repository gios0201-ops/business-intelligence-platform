"""Помощники тестов версий плана (этап 12): синтетический план 2027 с различимыми суммами."""

import json
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import Engine, text

from app.services.calculations import serialization
from app.services.calculations.context import snapshot_connection
from app.services.calculations.dashboard import calculate_dashboard
from app.services.imports.application.import_service import ImportOutcome, PlanVersionRequest
from tests.integration.imports_admin_helpers import ADMIN_EMAIL, YEAR, Workflow
from tests.integration.imports_helpers import GROUP_INCOME, plan_row

ALL_MONTHS = tuple(range(1, 13))


def import_plan(
    workflow: Workflow,
    code: str,
    amount: float,
    months: Iterable[int] = ALL_MONTHS,
    *,
    year: int = YEAR,
    apply: bool = True,
    activate: bool = False,
) -> ImportOutcome:
    """Загружает FIN_PLAN версии `code`: доход `amount` млн ₽ в каждом из месяцев."""
    rows = [plan_row(date(year, month, 1), GROUP_INCOME, amount) for month in months]
    return workflow.imports.import_payload(
        workflow.workbook("FIN_PLAN", rows),
        file_name=f"{code.lower()}.xlsx",
        plan_version=PlanVersionRequest(
            code=code, name=f"Синтетический план {code}", activate=activate
        ),
        actor_email=ADMIN_EMAIL,
        apply=apply,
    )


def version_id(engine: Engine, code: str, year: int = YEAR) -> int:
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT plan_version_id FROM plan_version WHERE year = :year AND code = :code"),
            {"year": year, "code": code},
        ).scalar_one()


def statuses(engine: Engine, year: int = YEAR) -> dict[str, str]:
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT code, status FROM plan_version WHERE year = :year"), {"year": year}
        ).all()
    return {row.code: row.status for row in rows}


def active_count(engine: Engine, year: int = YEAR) -> int:
    return list(statuses(engine, year).values()).count("ACTIVE")


def plan_audit(engine: Engine) -> list[tuple[str, int | None, dict[str, Any]]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT entity_id, user_id, payload FROM audit_log "
                "WHERE action = 'PLAN_VERSION_ACTIVATED' ORDER BY id"
            )
        ).all()
    return [(row.entity_id, row.user_id, row.payload) for row in rows]


def dashboard_json(engine: Engine, year: int = YEAR) -> dict[str, Any]:
    with snapshot_connection(engine) as connection:
        result = calculate_dashboard(connection, year=year)
    return json.loads(serialization.to_json(serialization.dashboard(result)))


def income_plan(payload: dict[str, Any]) -> str | None:
    """Годовой план дохода из ответа Dashboard."""
    items = payload["finance_summary"]["full_year_plan"]
    return next(item["plan"] for item in items if item["code"] == "INCOME")
