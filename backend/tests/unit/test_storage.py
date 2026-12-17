"""Хранилище оригиналов: построение ключей и защита от выхода за каталог."""

from pathlib import Path

import pytest

from app.services.imports.application.storage import (
    LocalFileStorage,
    StorageKeyError,
    build_staging_key,
    build_storage_key,
    new_batch_uuid,
    validate_storage_key,
)


def test_storage_key_is_built_from_generated_identifiers() -> None:
    key = build_storage_key(2026, "FIN_FACT", "0123456789abcdef")
    assert key == "2026/FIN_FACT/0123456789abcdef/original.xlsx"
    assert build_staging_key("abc") == "_staging/abc.xlsx"


def test_batch_uuid_is_unique_and_safe() -> None:
    first, second = new_batch_uuid(), new_batch_uuid()
    assert first != second
    assert validate_storage_key(f"2026/FIN_FACT/{first}/original.xlsx")


@pytest.mark.parametrize(
    "key",
    [
        "",
        "/etc/passwd",
        "../secrets.xlsx",
        "2026/../../etc/passwd",
        "2026/./original.xlsx",
        "C:/windows/system32",
        "2026\\FIN_FACT\\original.xlsx",
        "2026/FIN_FACT/orig\x00inal.xlsx",
        "a" * 500,
    ],
)
def test_unsafe_keys_are_rejected(key: str) -> None:
    with pytest.raises(StorageKeyError):
        validate_storage_key(key)


def test_original_file_name_never_becomes_a_path() -> None:
    """Имя файла пользователя в ключ не попадает: ключ строится только приложением."""
    key = build_storage_key(2026, "FIN_FACT", new_batch_uuid())
    assert key.endswith("/original.xlsx")
    assert "../" not in key


def test_stage_finalize_read_and_delete(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    staging = build_staging_key("batch1")
    final = build_storage_key(2026, "FIN_FACT", "batch1")

    storage.stage(staging, b"payload")
    assert storage.exists(staging)

    storage.finalize(staging, final)
    assert not storage.exists(staging)
    assert storage.exists(final)
    assert storage.read(final) == b"payload"

    storage.delete(final)
    assert not storage.exists(final)
    # Повторное удаление не считается ошибкой.
    storage.delete(final)


def test_traversal_outside_base_directory_is_impossible(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "uploads")
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")

    for key in ("../outside.txt", "..%2Foutside.txt", "/tmp/outside.txt"):
        with pytest.raises(StorageKeyError):
            storage.read(key)
    assert outside.read_bytes() == b"secret"


def test_symlink_out_of_storage_is_rejected(tmp_path: Path) -> None:
    base = tmp_path / "uploads"
    base.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.xlsx").write_bytes(b"secret")
    (base / "link").symlink_to(outside)

    storage = LocalFileStorage(base)
    # Ключ выглядит безопасным, но ведёт по символической ссылке за пределы хранилища.
    with pytest.raises(StorageKeyError):
        storage.read("link/secret.xlsx")
