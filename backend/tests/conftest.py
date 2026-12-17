"""Общие правила запуска тестов backend: слои и окружение.

* Слой теста определяется каталогом: `tests/integration/` — `integration`, всё остальное —
  `unit`. Размечать сотни тестов вручную не нужно, и новый тест получает слой сам.
* Если среди выбранных тестов есть интеграционные, а окружение не изолированное тестовое,
  запуск останавливается одним понятным сообщением ещё до выполнения тестов.
* С опцией `--backend-gate` подключается проверка итогов полного прогона
  (`tests/verification_gate.py`).
"""

import logging
from collections.abc import Iterator

import pytest

from app.core.config import get_settings
from tests.integration.environment import WRONG_ENVIRONMENT_MESSAGE, integration_database_url
from tests.observability_helpers import JsonLogCapture
from tests.verification_gate import INTEGRATION, BackendGate, layer_of


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("backend-gate", "полная проверка backend")
    group.addoption(
        "--backend-gate",
        action="store_true",
        default=False,
        help="проверить, что оба слоя выполнились, а пропуски только допустимые",
    )
    group.addoption("--backend-gate-report", default=None, help="путь для JSON-сводки")


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("--backend-gate"):
        gate = BackendGate(config.getoption("--backend-gate-report"))
        config.pluginmanager.register(gate, "backend-gate")


def pytest_itemcollected(item: pytest.Item) -> None:
    """Слой по каталогу; маркер виден `-m` при отборе тестов."""
    item.add_marker(layer_of(item.nodeid))


def pytest_collection_finish(session: pytest.Session) -> None:
    """Интеграционные тесты в чужом окружении — остановка, а не молчаливый пропуск."""
    if not any(item.get_closest_marker(INTEGRATION) for item in session.items):
        return
    if integration_database_url(get_settings()) is None:
        pytest.exit(WRONG_ENVIRONMENT_MESSAGE, returncode=pytest.ExitCode.USAGE_ERROR)


@pytest.fixture
def json_log() -> Iterator[JsonLogCapture]:
    """Журнал сервера в формате production (уровень INFO, как по умолчанию в production)."""
    capture = JsonLogCapture()
    root = logging.getLogger()
    previous_level = root.level
    root.addHandler(capture)
    root.setLevel(logging.INFO)
    try:
        yield capture
    finally:
        root.removeHandler(capture)
        root.setLevel(previous_level)
