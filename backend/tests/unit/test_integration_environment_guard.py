# Modified for the Nova BI demo edition. See NOTICE.
"""Интеграционные тесты в чужом окружении проваливаются, а не пропускаются молча.

Регрессия процессного дефекта: `pytest` в обычном контейнере backend пропускал весь
интеграционный слой (~535 тестов) и завершался успешно. Проверяется сама логика защиты —
поднимать ради этого неправильный контейнер не нужно.
"""

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from tests.integration.environment import (
    WRONG_ENVIRONMENT_MESSAGE,
    integration_database_url,
    require_integration_database_url,
)

TEST_DATABASE = "postgresql+psycopg://synthetic@db_test:5432/nova_bi_test"


def _settings(app_env: str = "test", database_url: str = TEST_DATABASE) -> Settings:
    """Настройки без остальной валидации: защита читает только окружение и адрес БД.

    Иначе `production` упал бы на проверке SMTP и origin ещё до защиты — и тест проверял бы
    не её, а валидацию настроек.
    """
    return Settings.model_construct(app_env=app_env, database_url=SecretStr(database_url))


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"app_env": "development"}, id="development"),
        pytest.param({"app_env": "production"}, id="production"),
        pytest.param(
            {"database_url": "postgresql+psycopg://synthetic@db:5432/nova_bi"},
            id="non-test-database",
        ),
    ],
)
def test_wrong_environment_fails_instead_of_skipping(overrides: dict[str, object]) -> None:
    settings = _settings(**overrides)  # type: ignore[arg-type]
    assert integration_database_url(settings) is None

    # `Failed` и `Skipped` — разные исключения: если защита снова начнёт пропускать тесты,
    # `pytest.raises` не поймает пропуск и этот тест упадёт.
    with pytest.raises(pytest.fail.Exception) as failure:
        require_integration_database_url(settings)

    assert not isinstance(failure.value, pytest.skip.Exception)
    assert str(failure.value) == WRONG_ENVIRONMENT_MESSAGE
    assert "./scripts/check-backend.sh" in WRONG_ENVIRONMENT_MESSAGE


def test_isolated_test_environment_is_accepted() -> None:
    url = require_integration_database_url(_settings())
    assert url.database == "nova_bi_test"


def test_message_names_the_misleading_command() -> None:
    """Сообщение объясняет, почему привычная команда не является проверкой."""
    assert "docker compose exec backend pytest" in WRONG_ENVIRONMENT_MESSAGE
    assert "--unit" in WRONG_ENVIRONMENT_MESSAGE
