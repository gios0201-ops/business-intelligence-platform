"""Проверка окружения интеграционных тестов.

Интеграционные тесты работают только с изолированной тестовой БД: `APP_ENV=test` и имя
базы, оканчивающееся на `_test`. Раньше в чужом окружении они молча пропускались, и
`pytest` в обычном контейнере backend показывал «успех», проверив лишь модульный слой.
Теперь такой запуск — ошибка с подсказкой, как запустить проверку правильно.

Модуль намеренно лёгкий (без `app.main` и фикстур): его проверяет модульный тест. Имена
функций не начинаются с `test_` — иначе pytest собрал бы их как тесты в импортирующем модуле.
"""

from typing import Final

import pytest
from sqlalchemy.engine import URL, make_url

from app.core.config import Settings

TEST_DATABASE_SUFFIX: Final = "_test"

WRONG_ENVIRONMENT_MESSAGE: Final = (
    "Integration tests require the isolated backend-test environment "
    "(APP_ENV=test and a database whose name ends with '_test').\n"
    "Full backend check:  ./scripts/check-backend.sh\n"
    "Fast unit tests:     ./scripts/check-backend.sh --unit\n"
    "Do not use `docker compose exec backend pytest` as a backend check: the regular backend "
    "container is not an isolated integration-test environment."
)


def integration_database_url(settings: Settings) -> URL | None:
    """URL тестовой БД или `None`, если окружение не является изолированным тестовым."""
    if settings.app_env != "test":
        return None
    try:
        raw_url = settings.sqlalchemy_url()
    except RuntimeError:
        return None
    url = make_url(raw_url) if isinstance(raw_url, str) else raw_url
    if not (url.database or "").endswith(TEST_DATABASE_SUFFIX):
        return None
    return url


def require_integration_database_url(settings: Settings) -> URL:
    """URL тестовой БД; в чужом окружении — провал теста, а не пропуск."""
    url = integration_database_url(settings)
    if url is None:
        pytest.fail(WRONG_ENVIRONMENT_MESSAGE, pytrace=False)
    return url
