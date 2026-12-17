"""Аудит и уборка хранилища загрузок: классификация и безопасность удаления (этап 13B)."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.services.imports.application.storage import LocalFileStorage
from app.services.imports.application.storage_audit import (
    CATEGORY_ORPHAN,
    CATEGORY_REFERENCED,
    CATEGORY_STAGING,
    CATEGORY_UNKNOWN,
    StorageAudit,
    StorageObject,
    audit_storage,
    cleanup_storage,
)

NOW = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
GRACE = timedelta(hours=24)
REFERENCED_KEY = "2027/FIN_FACT/" + "a" * 32 + "/original.xlsx"
ORPHAN_KEY = "2027/FIN_FACT/" + "b" * 32 + "/original.xlsx"


class _FakeResult:
    def __init__(self, keys: list[str]) -> None:
        self._keys = keys

    def scalars(self) -> list[str]:
        return self._keys


class _FakeConnection:
    """Подменяет чтение `import_batch.stored_path`: хранилище проверяется без БД."""

    def __init__(self, keys: list[str]) -> None:
        self._keys = keys

    def execute(self, *_args: Any, **_kwargs: Any) -> _FakeResult:
        return _FakeResult(self._keys)


def _write(root: Path, key: str, content: bytes = b"data", *, age_hours: float = 48) -> Path:
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    moment = (NOW - timedelta(hours=age_hours)).timestamp()
    os.utime(path, (moment, moment))
    return path


@pytest.fixture
def storage(tmp_path: Path) -> LocalFileStorage:
    root = tmp_path / "uploads"
    root.mkdir()
    return LocalFileStorage(root)


def test_classification_of_known_and_unknown_objects(storage: LocalFileStorage) -> None:
    root = storage.base_dir
    _write(root, REFERENCED_KEY)
    _write(root, REFERENCED_KEY.replace("original.xlsx", "preview-summary.json"))
    _write(root, REFERENCED_KEY.replace("original.xlsx", "migration-report.md"))
    _write(root, ORPHAN_KEY)
    _write(root, ORPHAN_KEY.replace("original.xlsx", "preview-summary.json"))
    _write(root, "_staging/" + "c" * 32 + ".xlsx")
    _write(root, ORPHAN_KEY + ".part")
    _write(root, "2027/FIN_FACT/notes.txt")
    _write(root, "random-file.bin")

    audit = audit_storage(_FakeConnection([REFERENCED_KEY]), storage, now=NOW)

    categories = {item.key: item.category for item in audit.objects}
    assert categories[REFERENCED_KEY] == CATEGORY_REFERENCED
    assert categories[REFERENCED_KEY.replace("original.xlsx", "preview-summary.json")] == (
        CATEGORY_REFERENCED
    )
    assert categories[REFERENCED_KEY.replace("original.xlsx", "migration-report.md")] == (
        CATEGORY_REFERENCED
    )
    assert categories[ORPHAN_KEY] == CATEGORY_ORPHAN
    assert categories[ORPHAN_KEY.replace("original.xlsx", "preview-summary.json")] == (
        CATEGORY_ORPHAN
    )
    assert categories["_staging/" + "c" * 32 + ".xlsx"] == CATEGORY_STAGING
    assert categories[ORPHAN_KEY + ".part"] == CATEGORY_STAGING
    assert categories["2027/FIN_FACT/notes.txt"] == CATEGORY_UNKNOWN
    assert categories["random-file.bin"] == CATEGORY_UNKNOWN
    assert audit.counts() == {"referenced": 3, "orphan": 2, "staging": 2, "unknown": 2}


def test_missing_referenced_file_is_reported_only(storage: LocalFileStorage) -> None:
    audit = audit_storage(_FakeConnection([REFERENCED_KEY]), storage, now=NOW)

    assert audit.missing_references == (REFERENCED_KEY,)
    assert audit.objects == ()

    result = cleanup_storage(audit, storage, delete=True, grace=GRACE, now=NOW)

    assert result.deleted == []


def test_symlink_is_unknown_and_never_deleted(storage: LocalFileStorage, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    link_path = storage.base_dir / "link.xlsx"
    link_path.symlink_to(outside)

    audit = audit_storage(_FakeConnection([]), storage, now=NOW)

    assert [item.category for item in audit.objects] == [CATEGORY_UNKNOWN]

    result = cleanup_storage(audit, storage, delete=True, grace=GRACE, now=NOW)

    assert result.deleted == []
    assert link_path.is_symlink()
    assert outside.exists()


def test_dry_run_reports_candidates_without_deleting(storage: LocalFileStorage) -> None:
    _write(storage.base_dir, ORPHAN_KEY)
    audit = audit_storage(_FakeConnection([]), storage, now=NOW)

    result = cleanup_storage(audit, storage, grace=GRACE, now=NOW)

    assert result.dry_run is True
    assert [item.key for item in result.candidates] == [ORPHAN_KEY]
    assert result.deleted == []
    assert (storage.base_dir / ORPHAN_KEY).exists()


def test_delete_removes_old_orphans_and_staging_but_keeps_others(
    storage: LocalFileStorage,
) -> None:
    root = storage.base_dir
    _write(root, REFERENCED_KEY)
    _write(root, ORPHAN_KEY)
    _write(root, ORPHAN_KEY.replace("original.xlsx", "preview-summary.json"))
    _write(root, "_staging/" + "c" * 32 + ".xlsx")
    fresh_orphan = "2027/FIN_PLAN/" + "e" * 32 + "/original.xlsx"
    _write(root, fresh_orphan, age_hours=1)
    _write(root, "random-file.bin")

    audit = audit_storage(_FakeConnection([REFERENCED_KEY]), storage, now=NOW)
    result = cleanup_storage(audit, storage, delete=True, grace=GRACE, now=NOW)

    assert sorted(result.deleted) == sorted(
        [
            ORPHAN_KEY,
            ORPHAN_KEY.replace("original.xlsx", "preview-summary.json"),
            "_staging/" + "c" * 32 + ".xlsx",
        ]
    )
    assert [item.key for item in result.kept_recent] == [fresh_orphan]
    assert (root / REFERENCED_KEY).exists()
    assert (root / fresh_orphan).exists()
    assert (root / "random-file.bin").exists()
    assert not (root / ORPHAN_KEY).exists()
    # Опустевшие папки батча убираются, корень хранилища остаётся.
    assert not (root / ORPHAN_KEY).parent.exists()
    assert root.is_dir()
    assert result.deleted_bytes > 0


def test_grace_boundary_keeps_files_younger_than_grace(storage: LocalFileStorage) -> None:
    root = storage.base_dir
    _write(root, ORPHAN_KEY, age_hours=24)
    younger = "2027/FIN_FACT/" + "f" * 32 + "/original.xlsx"
    _write(root, younger, age_hours=23.5)

    audit = audit_storage(_FakeConnection([]), storage, now=NOW)
    result = cleanup_storage(audit, storage, delete=True, grace=GRACE, now=NOW)

    assert result.deleted == [ORPHAN_KEY]
    assert [item.key for item in result.kept_recent] == [younger]


@pytest.mark.parametrize(
    "key",
    ["../outside.xlsx", "/etc/passwd", "2027/../../etc/passwd", "", "a" * 500],
)
def test_unsafe_keys_are_never_deleted(storage: LocalFileStorage, key: str) -> None:
    audit = StorageAudit(
        scanned_at=NOW,
        storage_root=storage.base_dir,
        objects=(StorageObject(key, CATEGORY_ORPHAN, 10, NOW - timedelta(days=7)),),
    )

    result = cleanup_storage(audit, storage, delete=True, grace=GRACE, now=NOW)

    assert result.deleted == []
    assert result.skipped_unsafe == [key]


def test_storage_root_itself_is_not_removed(storage: LocalFileStorage) -> None:
    audit = StorageAudit(
        scanned_at=NOW,
        storage_root=storage.base_dir,
        objects=(StorageObject(".", CATEGORY_ORPHAN, 0, NOW - timedelta(days=7)),),
    )

    result = cleanup_storage(audit, storage, delete=True, grace=GRACE, now=NOW)

    assert result.deleted == []
    assert storage.base_dir.is_dir()
