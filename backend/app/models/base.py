"""Базовый класс ORM и соглашения об именах ограничений."""

from collections.abc import Iterable

from sqlalchemy import CheckConstraint, MetaData
from sqlalchemy.orm import DeclarativeBase

# Детерминированные имена ограничений: модели и миграции используют одни и те же имена.
# Шаблоны используют только первую колонку, чтобы имена укладывались в лимит PostgreSQL (63).
# Составные ограничения и индексы получают явные имена в моделях.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def values_check(column: str, values: Iterable[str], name: str) -> CheckConstraint:
    """CHECK для enum-подобного поля: varchar + CHECK вместо native ENUM (решение этапа 3)."""
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


# Формат технических кодов справочников: латиница в верхнем регистре, цифры, подчёркивание.
CODE_FORMAT_CHECK = "code ~ '^[A-Z][A-Z0-9_]*$'"
