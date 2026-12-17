"""Миграции: состав схемы, соответствие моделям, FK и roundtrip upgrade → downgrade → upgrade."""

from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect

from alembic import command
from app.models import Base
from tests.integration.conftest import alembic_config, run_alembic
from tests.integration.helpers import scalar

EXPECTED_TABLES = {
    "dim_period",
    "dim_site",
    "dim_group",
    "dim_category",
    "dim_personnel_group",
    "dim_limit_article",
    "dim_gge_group",
    "plan_version",
    "import_batch",
    "import_error",
    "dataset_version_active",
    "dataset_version_log",
    "period_actualization",
    "period_data_status",
    "period_status_log",
    "fact_finance",
    "fact_plan_finance",
    "fact_opening_balance",
    "map_source_article",
    "fact_headcount",
    "fact_limit_input",
    "fact_gge_limit_input",
    "fact_limit_actual_snapshot",
    "map_limit_article_category",
    "app_user",
    "role",
    "user_role",
    "auth_otp",
    "user_session",
    "audit_log",
    "app_setting",
    "system_incidents",
}

EXPECTED_REVISIONS = [
    "0001",
    "0002",
    "0003",
    "0004",
    "0005",
    "0006",
    "0007",
    "0008",
    "0009",
    "0010",
    "0011",
    # 0012 зарезервирована за AD FS (фаза 2.4): её ветка ещё не влита в main.
    "0013",
    "0014",
    "0015",
    "0016",
    "0017",
]
HEAD_REVISION = EXPECTED_REVISIONS[-1]


def _public_tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def test_revisions_are_linear_and_ordered() -> None:
    script = ScriptDirectory.from_config(alembic_config())
    revisions = [rev.revision for rev in script.walk_revisions("base", "head")]
    assert list(reversed(revisions)) == EXPECTED_REVISIONS
    assert script.get_heads() == [HEAD_REVISION]


def test_upgrade_head_creates_expected_tables(migrated: Engine) -> None:
    assert _public_tables(migrated) == EXPECTED_TABLES
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_models_match_migrations(migrated: Engine) -> None:
    # alembic check падает, если autogenerate находит расхождения моделей и схемы БД.
    run_alembic(migrated, command.check)


def test_no_native_enum_types(migrated: Engine) -> None:
    with migrated.connect() as conn:
        enum_count = scalar(
            conn,
            "SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
            "WHERE t.typtype = 'e' AND n.nspname = 'public'",
        )
    assert enum_count == 0


def test_all_foreign_keys_exist_and_are_validated(migrated: Engine) -> None:
    expected = sum(len(table.foreign_key_constraints) for table in Base.metadata.tables.values())
    with migrated.connect() as conn:
        actual = scalar(
            conn,
            "SELECT count(*) FROM pg_constraint "
            "WHERE contype = 'f' AND connamespace = 'public'::regnamespace",
        )
        not_validated = scalar(
            conn,
            "SELECT count(*) FROM pg_constraint "
            "WHERE contype = 'f' AND connamespace = 'public'::regnamespace AND NOT convalidated",
        )
    assert actual == expected
    assert not_validated == 0


def test_roundtrip_downgrade_base_then_upgrade_head(migrated: Engine) -> None:
    run_alembic(migrated, command.downgrade, "base")
    assert _public_tables(migrated) == set()
    with migrated.connect() as conn:
        assert scalar(conn, "SELECT count(*) FROM pg_extension WHERE extname = 'btree_gist'") == 0

    run_alembic(migrated, command.upgrade, "head")
    assert _public_tables(migrated) == EXPECTED_TABLES
    with migrated.connect() as conn:
        assert scalar(conn, "SELECT count(*) FROM dim_category") == 32
        assert scalar(conn, "SELECT version_num FROM alembic_version") == HEAD_REVISION
    run_alembic(migrated, command.check)
