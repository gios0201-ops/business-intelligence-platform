# Modified for the Nova BI demo edition. See NOTICE.
"""Справочные данные seed-миграции 0007 и справочники лимитов миграции 0011."""

import importlib.util
from datetime import date
from pathlib import Path
from types import ModuleType

from sqlalchemy import Connection

from tests.integration.conftest import BACKEND_DIR
from tests.integration.helpers import scalar

SEED_MIGRATION = BACKEND_DIR / "alembic" / "versions" / "0007_seed_reference_data.py"

COUNTED_TABLES = (
    "dim_period",
    "dim_site",
    "dim_group",
    "dim_category",
    "dim_personnel_group",
    "dim_limit_article",
    "dim_gge_group",
    "role",
    "app_setting",
    "map_limit_article_category",
)


def _load_seed_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_migration_0007", Path(SEED_MIGRATION))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _counts(conn: Connection) -> dict[str, int]:
    return {table: scalar(conn, f"SELECT count(*) FROM {table}") for table in COUNTED_TABLES}


def test_seed_counts(conn: Connection) -> None:
    assert _counts(conn) == {
        "dim_period": 36,
        "dim_site": 2,
        "dim_group": 5,
        "dim_category": 32,
        "dim_personnel_group": 4,
        "dim_limit_article": 19,
        "dim_gge_group": 6,
        "role": 2,
        "app_setting": 3,
        "map_limit_article_category": 21,
    }


def test_periods_cover_2025_2027_with_correct_boundaries(conn: Connection) -> None:
    assert scalar(conn, "SELECT min(period_id) FROM dim_period") == 202501
    assert scalar(conn, "SELECT max(period_id) FROM dim_period") == 202712
    row = conn.exec_driver_sql(
        "SELECT quarter, month_name, month_short, start_date, end_date "
        "FROM dim_period WHERE period_id = 202602"
    ).one()
    assert tuple(row) == (1, "Февраль", "Фев", date(2026, 2, 1), date(2026, 2, 28))
    assert scalar(conn, "SELECT quarter FROM dim_period WHERE period_id = 202612") == 4


def test_categories_per_group(conn: Connection) -> None:
    rows = conn.exec_driver_sql(
        "SELECT g.code, count(*) FROM dim_category c JOIN dim_group g USING (group_id) "
        "GROUP BY g.code"
    ).all()
    assert dict(rows) == {"INCOME": 5, "PAYROLL": 4, "PERSONNEL": 9, "PROJECT": 11, "OTHER": 3}
    assert scalar(conn, "SELECT count(*) FROM dim_category WHERE is_residual") == 1
    assert scalar(conn, "SELECT code FROM dim_category WHERE is_residual") == "OTHER_EXPENSES"


def test_default_sites(conn: Connection) -> None:
    rows = conn.exec_driver_sql(
        "SELECT s.code, count(*) FROM dim_category c JOIN dim_site s "
        "ON s.site_id = c.default_site_id GROUP BY s.code"
    ).all()
    assert dict(rows) == {"NTH": 30, "CTR": 2}


def test_personnel_hierarchy(conn: Connection) -> None:
    rows = conn.exec_driver_sql(
        "SELECT c.code, p.code FROM dim_personnel_group c "
        "LEFT JOIN dim_personnel_group p ON p.personnel_group_id = c.parent_id"
    ).all()
    assert dict(rows) == {
        "WORKERS": None,
        "WORKERS_BUILDERS": "WORKERS",
        "WORKERS_DRIVERS": "WORKERS",
        "RSIS": None,
    }


def test_limit_articles_by_section(conn: Connection) -> None:
    rows = conn.exec_driver_sql(
        "SELECT section, count(*) FROM dim_limit_article GROUP BY section"
    ).all()
    assert dict(rows) == {"PERSONNEL": 13, "TMC": 2, "SUBCONTRACT": 2, "OTHER": 2}


def test_limit_mappings_are_confirmed_and_source_mapping_is_empty(conn: Connection) -> None:
    # D114: маппинг статей лимитов подтверждён миграцией 0011; маппинг CF_РФ не наполняется.
    assert scalar(conn, "SELECT count(*) FROM map_limit_article_category WHERE is_confirmed") == 21
    assert scalar(conn, "SELECT count(*) FROM map_source_article") == 0


def test_roles_and_settings(conn: Connection) -> None:
    roles = conn.exec_driver_sql("SELECT code FROM role ORDER BY code").scalars().all()
    assert roles == ["ADMIN", "USER"]
    settings = dict(conn.exec_driver_sql("SELECT key, value FROM app_setting").all())
    assert settings == {
        "top_n": 20,
        "headcount_dev_thresholds": [0, 0.12, 0.24],
        "limit_remaining_warn_pct": 0.1,
    }


def test_seed_contains_no_personal_or_business_values(conn: Connection) -> None:
    for table in (
        "app_user",
        "auth_otp",
        "user_session",
        "import_batch",
        "fact_finance",
        "fact_plan_finance",
        "fact_headcount",
        "fact_opening_balance",
        "fact_limit_input",
        "fact_gge_limit_input",
        "fact_limit_actual_snapshot",
        "plan_version",
    ):
        assert scalar(conn, f"SELECT count(*) FROM {table}") == 0, table


def test_seed_is_idempotent(conn: Connection) -> None:
    before = _counts(conn)
    _load_seed_module().seed_reference_data(conn)
    assert _counts(conn) == before
