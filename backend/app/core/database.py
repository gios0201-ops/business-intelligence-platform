"""Подключение к PostgreSQL через SQLAlchemy.

Один движок с общим пулом на процесс. Перед выдачей из пула соединение проверяется
(`pool_pre_ping`): после перезапуска или недоступности БД пул сам заменяет мёртвые соединения,
перезапуск backend не нужен.
"""

from functools import lru_cache
from typing import Final

from sqlalchemy import URL, Engine, create_engine, text

from app.core.config import get_settings

CONNECT_TIMEOUT_SECONDS: Final = 3


def build_engine(url: str | URL) -> Engine:
    """Движок с настройками приложения; отдельно вызывается только в тестах."""
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


@lru_cache
def get_engine() -> Engine:
    return build_engine(get_settings().sqlalchemy_url())


def check_database() -> None:
    """Выполняет SELECT 1; при недоступности БД пробрасывает исключение."""
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))
