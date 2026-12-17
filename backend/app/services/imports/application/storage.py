"""Хранилище оригиналов загруженных файлов.

Интерфейс `FileStorage` отделяет workflow импорта от конкретного носителя: локальный
том можно заменить на S3/MinIO/NAS, не трогая сервис импорта. Содержимое файлов в БД не
хранится — в `import_batch.stored_path` лежит только относительный ключ.

Ключ строит приложение из безопасных идентификаторов. Имя файла пользователя никогда не
участвует в построении пути: оно сохраняется отдельно как метаданные.
"""

import os
import re
import uuid
from pathlib import Path
from typing import Final, Protocol

# Ключ: сегменты из латиницы, цифр, точки, дефиса и подчёркивания. Первый символ не может
# быть точкой, поэтому «.» и «..» остаются недопустимыми; служебный префикс `_staging` — да.
_SEGMENT = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")
MAX_KEY_LENGTH: Final = 400
ORIGINAL_FILE_NAME: Final = "original.xlsx"
STAGING_PREFIX: Final = "_staging"
MIGRATION_REPORT_JSON: Final = "migration-report.json"
MIGRATION_REPORT_MARKDOWN: Final = "migration-report.md"


class StorageKeyError(ValueError):
    """Ключ хранилища не прошёл проверку или ведёт за пределы каталога."""


def validate_storage_key(key: str) -> str:
    """Проверяет ключ: только относительный путь из безопасных сегментов."""
    if not key or len(key) > MAX_KEY_LENGTH:
        raise StorageKeyError("пустой или слишком длинный ключ хранилища")
    if key.startswith("/") or "\\" in key or "\x00" in key:
        raise StorageKeyError("ключ хранилища должен быть относительным путём")
    if len(key) > 1 and key[1] == ":":
        raise StorageKeyError("ключ хранилища не может содержать букву диска")
    segments = key.split("/")
    if any(not _SEGMENT.match(segment) for segment in segments):
        raise StorageKeyError("недопустимый сегмент ключа хранилища")
    return key


def build_storage_key(year: int, dataset_type: str, batch_uuid: str) -> str:
    """Итоговый ключ файла: `<год>/<набор>/<uuid>/original.xlsx`."""
    return validate_storage_key(f"{year}/{dataset_type}/{batch_uuid}/{ORIGINAL_FILE_NAME}")


def build_staging_key(batch_uuid: str) -> str:
    return validate_storage_key(f"{STAGING_PREFIX}/{batch_uuid}.xlsx")


def sibling_key(storage_key: str, file_name: str) -> str:
    """Ключ соседнего артефакта в папке того же батча.

    Отчёт о миграции лежит рядом с оригиналом файла, поэтому его расположение
    однозначно выводится из `import_batch.stored_path` и не дублируется в БД (D41).
    """
    validate_storage_key(storage_key)
    folder, separator, _ = storage_key.rpartition("/")
    if not separator:
        raise StorageKeyError("ключ хранилища не содержит папки батча")
    return validate_storage_key(f"{folder}/{file_name}")


def new_batch_uuid() -> str:
    return uuid.uuid4().hex


class FileStorage(Protocol):
    """Контракт хранилища оригиналов загрузок."""

    def stage(self, key: str, payload: bytes) -> None:
        """Сохраняет файл во временное место."""

    def finalize(self, staging_key: str, final_key: str) -> None:
        """Переводит временный файл в итоговый ключ."""

    def read(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None:
        """Удаляет файл; отсутствие файла ошибкой не считается."""


class LocalFileStorage:
    """Хранилище на локальном томе (Docker volume `uploads_data`)."""

    def __init__(self, base_dir: Path | str) -> None:
        self._base_dir = Path(base_dir).resolve()

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def _resolve(self, key: str) -> Path:
        validate_storage_key(key)
        path = (self._base_dir / key).resolve()
        # Вторая линия защиты: даже корректный по виду ключ не должен выводить за каталог
        # (например, через символическую ссылку внутри хранилища).
        if not path.is_relative_to(self._base_dir):
            raise StorageKeyError("ключ хранилища ведёт за пределы каталога загрузок")
        return path

    def stage(self, key: str, payload: bytes) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.part")
        temporary.write_bytes(payload)
        os.replace(temporary, path)

    def finalize(self, staging_key: str, final_key: str) -> None:
        source = self._resolve(staging_key)
        target = self._resolve(final_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        # os.replace атомарен в пределах одной файловой системы; хранилище одно.
        os.replace(source, target)

    def read(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        path.unlink(missing_ok=True)
