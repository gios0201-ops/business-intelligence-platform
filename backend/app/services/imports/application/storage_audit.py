"""Аудит и уборка хранилища загрузок (этап 13B, D98, D99).

Хранилище и БД — два независимых носителя: между записью файла и фиксацией транзакции
процесс может прерваться (долг этапа 11). Этот модуль отвечает на два вопроса — что
сейчас лежит в хранилище и что из этого безопасно удалить, — не трогая бизнес-данные.

Классификация объектов:

    referenced  файл, на который ссылается `import_batch.stored_path`, и соседние
                артефакты его батча (сводка предпросмотра, отчёты миграции);
    orphan      файл известной раскладки, но его батча в БД нет;
    staging     временный артефакт загрузки (`_staging/…`, `*.part`);
    unknown     всё остальное, включая символические ссылки и посторонние файлы;
    missing     ссылка в БД есть, файла нет (отчёт; БД не правится).

Удаление по умолчанию не выполняется. В режиме удаления снимаются только `orphan` и
`staging` старше отсрочки: свежий файл без ссылки может быть загрузкой, транзакция которой
ещё не зафиксирована. `unknown` не удаляется никогда.
"""

import os
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.services.imports.application import storage as storage_module
from app.services.imports.application.storage import (
    LocalFileStorage,
    StorageKeyError,
    validate_storage_key,
)
from app.services.imports.application.summary import SUMMARY_FILE_NAME

CATEGORY_REFERENCED: Final = "referenced"
CATEGORY_ORPHAN: Final = "orphan"
CATEGORY_STAGING: Final = "staging"
CATEGORY_UNKNOWN: Final = "unknown"
CATEGORIES: Final = (CATEGORY_REFERENCED, CATEGORY_ORPHAN, CATEGORY_STAGING, CATEGORY_UNKNOWN)

DELETABLE_CATEGORIES: Final = frozenset({CATEGORY_ORPHAN, CATEGORY_STAGING})
DEFAULT_GRACE_HOURS: Final = 24

# Папка батча: `<год>/<набор>/<uuid>`; имена файлов внутри неё известны приложению.
_BATCH_DIRECTORY = re.compile(r"^[0-9]{4}/[A-Z][A-Z0-9_]*/[0-9a-f]{32}$")
MANAGED_FILE_NAMES: Final = frozenset(
    {
        storage_module.ORIGINAL_FILE_NAME,
        SUMMARY_FILE_NAME,
        storage_module.MIGRATION_REPORT_JSON,
        storage_module.MIGRATION_REPORT_MARKDOWN,
    }
)
_STAGING_FILE = re.compile(r"^_staging/[0-9a-f]{32}\.xlsx$")
_PART_SUFFIX: Final = ".part"


@dataclass(frozen=True)
class StorageObject:
    """Файл хранилища и его классификация."""

    key: str
    category: str
    size_bytes: int
    modified_at: datetime

    def age(self, now: datetime) -> timedelta:
        return now - self.modified_at


@dataclass(frozen=True)
class StorageAudit:
    """Снимок хранилища на момент проверки."""

    scanned_at: datetime
    storage_root: Path
    objects: tuple[StorageObject, ...] = ()
    missing_references: tuple[str, ...] = ()
    batches_with_reference: int = 0

    def by_category(self, category: str) -> tuple[StorageObject, ...]:
        return tuple(item for item in self.objects if item.category == category)

    def counts(self) -> dict[str, int]:
        counter = Counter(item.category for item in self.objects)
        return {category: counter.get(category, 0) for category in CATEGORIES}

    def sizes(self) -> dict[str, int]:
        sizes = dict.fromkeys(CATEGORIES, 0)
        for item in self.objects:
            sizes[item.category] += item.size_bytes
        return sizes


@dataclass
class CleanupResult:
    """Итог уборки. В режиме без удаления заполняется только список кандидатов."""

    dry_run: bool
    grace: timedelta
    candidates: list[StorageObject] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    kept_recent: list[StorageObject] = field(default_factory=list)
    skipped_unsafe: list[str] = field(default_factory=list)
    removed_directories: list[str] = field(default_factory=list)

    @property
    def deleted_bytes(self) -> int:
        deleted = set(self.deleted)
        return sum(item.size_bytes for item in self.candidates if item.key in deleted)


def _referenced_keys(connection: Connection) -> tuple[set[str], int]:
    rows = connection.execute(
        text("SELECT DISTINCT stored_path FROM import_batch WHERE stored_path IS NOT NULL")
    ).scalars()
    keys = {row for row in rows if row}
    return keys, len(keys)


def _classify(key: str, referenced: set[str], referenced_directories: set[str]) -> str:
    if key in referenced:
        return CATEGORY_REFERENCED
    if key.endswith(_PART_SUFFIX) or _STAGING_FILE.match(key):
        return CATEGORY_STAGING
    directory, separator, name = key.rpartition("/")
    if not separator or not _BATCH_DIRECTORY.match(directory) or name not in MANAGED_FILE_NAMES:
        return CATEGORY_UNKNOWN
    if directory in referenced_directories:
        return CATEGORY_REFERENCED
    return CATEGORY_ORPHAN


def audit_storage(
    connection: Connection,
    storage: LocalFileStorage,
    *,
    now: datetime | None = None,
) -> StorageAudit:
    """Читает хранилище и ссылки БД; ничего не меняет."""
    scanned_at = now or datetime.now(tz=UTC)
    referenced, batches = _referenced_keys(connection)
    referenced_directories = {key.rpartition("/")[0] for key in referenced if "/" in key}
    root = storage.base_dir

    objects: list[StorageObject] = []
    if root.is_dir():
        for directory, _sub, files in os.walk(root, followlinks=False):
            for name in files:
                path = Path(directory) / name
                key = path.relative_to(root).as_posix()
                if path.is_symlink() or not path.is_file():
                    # Ссылки и нестандартные объекты только отмечаются и никогда не удаляются.
                    objects.append(
                        StorageObject(key, CATEGORY_UNKNOWN, 0, datetime.fromtimestamp(0, tz=UTC))
                    )
                    continue
                stat = path.stat()
                objects.append(
                    StorageObject(
                        key=key,
                        category=_classify(key, referenced, referenced_directories),
                        size_bytes=stat.st_size,
                        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                    )
                )

    present = {item.key for item in objects}
    missing = tuple(sorted(key for key in referenced if key not in present))
    return StorageAudit(
        scanned_at=scanned_at,
        storage_root=root,
        objects=tuple(sorted(objects, key=lambda item: item.key)),
        missing_references=missing,
        batches_with_reference=batches,
    )


def _safe_path(storage: LocalFileStorage, key: str) -> Path | None:
    """Путь внутри хранилища или None, если ключ небезопасен."""
    try:
        validate_storage_key(key)
    except StorageKeyError:
        return None
    root = storage.base_dir
    path = root / key
    if path.is_symlink() or not path.is_file():
        return None
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(root.resolve()) or resolved == root.resolve():
        return None
    return path


def _remove_empty_directories(storage: LocalFileStorage, keys: list[str]) -> list[str]:
    """Убирает опустевшие папки батчей; корень хранилища не трогает."""
    root = storage.base_dir.resolve()
    removed: list[str] = []
    directories = {key.rpartition("/")[0] for key in keys if "/" in key}
    for directory in sorted(directories, key=lambda value: value.count("/"), reverse=True):
        current = directory
        while current:
            if not _BATCH_DIRECTORY.match(current) and not re.fullmatch(
                r"[0-9]{4}(/[A-Z][A-Z0-9_]*)?", current
            ):
                break
            path = storage.base_dir / current
            if path.is_symlink() or not path.is_dir():
                break
            resolved = path.resolve()
            if not resolved.is_relative_to(root) or resolved == root or any(path.iterdir()):
                break
            path.rmdir()
            removed.append(current)
            current = current.rpartition("/")[0]
    return removed


def cleanup_storage(
    audit: StorageAudit,
    storage: LocalFileStorage,
    *,
    delete: bool = False,
    grace: timedelta | None = None,
    now: datetime | None = None,
) -> CleanupResult:
    """Удаляет только `orphan` и `staging` старше отсрочки; по умолчанию — сухой прогон."""
    moment = now or audit.scanned_at
    effective_grace = timedelta(hours=DEFAULT_GRACE_HOURS) if grace is None else grace
    result = CleanupResult(dry_run=not delete, grace=effective_grace)

    for item in audit.objects:
        if item.category not in DELETABLE_CATEGORIES:
            continue
        if item.age(moment) < effective_grace:
            result.kept_recent.append(item)
            continue
        result.candidates.append(item)

    if not delete:
        return result

    for item in result.candidates:
        path = _safe_path(storage, item.key)
        if path is None:
            result.skipped_unsafe.append(item.key)
            continue
        storage.delete(item.key)
        result.deleted.append(item.key)

    result.removed_directories = _remove_empty_directories(storage, result.deleted)
    return result
