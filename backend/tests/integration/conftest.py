"""Фикстуры интеграционных тестов схемы.

Тесты работают ТОЛЬКО с тестовой БД: APP_ENV=test и имя базы оканчивается на `_test`.
В любом другом окружении (включая dev) запуск интеграционного теста — провал с подсказкой,
а не пропуск: пропуск выглядел как успешная проверка, хотя интеграционный слой не выполнялся.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, pool, text

from alembic import command
from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.services.imports.admin.service import AdminImportService
from app.services.imports.application.import_service import ImportService
from app.services.imports.application.safety import SafetyLimits
from app.services.imports.application.storage import LocalFileStorage
from tests.integration.auth_helpers import (
    FakeClock,
    auth_settings,
    create_session,
    create_user,
    delete_auth_data,
    email,
)
from tests.integration.environment import require_integration_database_url
from tests.integration.imports_admin_helpers import ADMIN_EMAIL, Workflow
from tests.integration.imports_helpers import references_of
from tests.integration.synthetic_year import SyntheticYear, build_synthetic_year

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Таблицы, которые очищаются между тестами применения импорта. Справочники (seed) остаются.
BUSINESS_TABLES = (
    "fact_finance",
    "fact_plan_finance",
    "fact_opening_balance",
    "fact_headcount",
    "fact_limit_input",
    "fact_gge_limit_input",
    "fact_limit_actual_snapshot",
    "dataset_version_active",
    "dataset_version_log",
    "period_actualization",
    "period_data_status",
    "period_status_log",
    "import_error",
    "import_batch",
    "plan_version",
    "audit_log",
)

TEST_LIMITS = SafetyLimits(
    max_file_size_bytes=25 * 1024 * 1024,
    max_uncompressed_size_bytes=150 * 1024 * 1024,
    max_rows=50_000,
)


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


def run_alembic(engine: Engine, action: Callable[..., Any], *args: str) -> None:
    """Выполняет команду Alembic на тестовой БД через явно переданное подключение."""
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        action(config, *args)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = require_integration_database_url(get_settings())
    test_engine = create_engine(url, poolclass=pool.NullPool)
    yield test_engine
    test_engine.dispose()


@pytest.fixture(scope="session")
def migrated(engine: Engine) -> Engine:
    run_alembic(engine, command.upgrade, "head")
    return engine


@pytest.fixture
def conn(migrated: Engine) -> Iterator[Connection]:
    """Подключение в транзакции, которая откатывается после теста."""
    with migrated.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def synthetic_year(conn: Connection) -> SyntheticYear:
    """Канонический синтетический год 2025 в транзакции `conn` (этап 5B)."""
    return build_synthetic_year(conn)


def truncate_business_tables(engine: Engine) -> None:
    """Очищает данные загрузок и фактов; справочники из миграции 0007 не трогает."""
    tables = ", ".join(BUSINESS_TABLES)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def clean_db(migrated: Engine) -> Iterator[Engine]:
    """Движок с пустыми бизнес-таблицами.

    Сервис импорта коммитит собственные транзакции, поэтому откат подключения здесь
    не подходит: данные убираются явной очисткой до и после теста.
    """
    truncate_business_tables(migrated)
    yield migrated
    truncate_business_tables(migrated)


@pytest.fixture
def storage_dir(tmp_path: Path) -> Path:
    return tmp_path / "uploads"


@pytest.fixture
def import_service(clean_db: Engine, storage_dir: Path) -> ImportService:
    return ImportService(
        engine=clean_db,
        file_storage=LocalFileStorage(storage_dir),
        limits=TEST_LIMITS,
    )


# --- HTTP API (этап 6) ------------------------------------------------------------------


@pytest.fixture(scope="module")
def api_client(migrated: Engine) -> Iterator[TestClient]:
    """HTTP-клиент приложения, работающий с тестовой БД от имени пользователя с ролью USER.

    Подменяются движок и настройки (разрешённый тестовый домен). Проверка сессии, маршрут,
    `snapshot_connection`, расчёты и сериализация — настоящие. Сессия создаётся в БД
    напрямую: вход по коду проверяется отдельно. Непредвиденные исключения превращаются
    в ответ 500, а не поднимаются в тест.
    """
    settings = auth_settings()
    delete_auth_data(migrated)
    token = create_session(migrated, create_user(migrated, email("dashboard-reader")))
    app.dependency_overrides[get_engine] = lambda: migrated
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            client.cookies.set(settings.auth_cookie_name, token)
            yield client
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        delete_auth_data(migrated)


def commit_synthetic_year(engine: Engine) -> SyntheticYear:
    """Синтетический год, закоммиченный в тестовую БД: HTTP-запрос читает его в своей транзакции."""
    truncate_business_tables(engine)
    with engine.begin() as connection:
        return build_synthetic_year(connection)


@pytest.fixture(scope="module")
def committed_synthetic_year(migrated: Engine) -> Iterator[SyntheticYear]:
    """Неизменяемый в пределах модуля синтетический год; бизнес-таблицы чистятся до и после."""
    try:
        yield commit_synthetic_year(migrated)
    finally:
        truncate_business_tables(migrated)


# --- аутентификация (этап 8) ------------------------------------------------------------


@pytest.fixture
def auth_db(migrated: Engine) -> Iterator[Engine]:
    """Движок без пользователей, кодов и сессий до и после теста."""
    delete_auth_data(migrated)
    yield migrated
    delete_auth_data(migrated)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


# --- Admin workflow загрузок (этап 11) ----------------------------------------------------


def reset_imports_and_users(engine: Engine) -> None:
    """Сначала загрузки и аудит (ссылаются на пользователей), затем пользователи и сессии."""
    truncate_business_tables(engine)
    delete_auth_data(engine)


@pytest.fixture
def workflow(migrated: Engine, storage_dir: Path) -> Iterator[Workflow]:
    """Admin workflow на тестовой БД и временном хранилище от имени активного ADMIN."""
    reset_imports_and_users(migrated)
    admin_id = create_user(migrated, ADMIN_EMAIL, roles=("ADMIN",))
    file_storage = LocalFileStorage(storage_dir)
    imports = ImportService(migrated, file_storage, TEST_LIMITS)
    try:
        yield Workflow(
            engine=migrated,
            service=AdminImportService(
                migrated,
                imports,
                file_storage,
                max_file_size_bytes=TEST_LIMITS.max_file_size_bytes,
            ),
            imports=imports,
            storage_dir=storage_dir,
            admin_id=admin_id,
            references=references_of(migrated),
            limits=TEST_LIMITS,
        )
    finally:
        reset_imports_and_users(migrated)
