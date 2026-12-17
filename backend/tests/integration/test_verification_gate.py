"""Контрольный тест полного прогона: интеграционный слой выполнился на настоящей тестовой БД.

`scripts/check-backend.sh` считает прогон полным, только если этот тест прошёл: число
зелёных тестов само по себе не доказывает, что хоть один запрос дошёл до изолированной
базы. Тест намеренно выполняет SQL, а не проверяет настройки: подмена движка или
отключённая БД его провалят.
"""

from sqlalchemy import Engine, text

from app.core.config import get_settings
from tests.integration.environment import TEST_DATABASE_SUFFIX


def test_integration_suite_runs_against_isolated_test_database(migrated: Engine) -> None:
    assert get_settings().app_env == "test"
    with migrated.connect() as connection:
        database = connection.execute(text("SELECT current_database()")).scalar_one()
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert database.endswith(TEST_DATABASE_SUFFIX), database
    assert revision
