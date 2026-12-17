"""Тесты безопасности модуля чтения XLSX-шаблонов (Zip Bomb, Zip Slip, Encryption)."""

import zipfile
from io import BytesIO

import pytest

from app.services.imports import errors
from app.services.imports.templates.reader import WorkbookReadError, open_workbook


def _create_minimal_xlsx(extra_files: dict[str, bytes] | None = None) -> bytes:
    """Создаёт валидный с точки зрения ZIP архив с базовыми файлами Office Open XML."""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            b"<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'></Types>",
        )
        zf.writestr(
            "_rels/.rels",
            b"<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'></Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            b"<workbook xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><sheets></sheets></workbook>",
        )
        if extra_files:
            for name, content in extra_files.items():
                zf.writestr(name, content)
    return buffer.getvalue()


def test_open_workbook_rejects_unsafe_entry_name_traversal() -> None:
    """Элементы архива с выходом за границы пути (Zip Slip) должны немедленно отклоняться."""
    bad_payload = _create_minimal_xlsx({"../evil.xml": b"evil content"})
    with pytest.raises(WorkbookReadError) as exc_info:
        open_workbook(bad_payload)
    assert exc_info.value.code == errors.UNSAFE_ARCHIVE_ENTRY


def test_open_workbook_rejects_excessive_uncompressed_size() -> None:
    """Архивы, распакованный размер которых превышает лимит, отклоняются (защита от Zip Bomb)."""
    # 5 МБ полезной нагрузки при лимите 2 МБ
    large_payload = _create_minimal_xlsx({"xl/huge.xml": b"0" * (5 * 1024 * 1024)})
    with pytest.raises(WorkbookReadError) as exc_info:
        open_workbook(large_payload, max_uncompressed_bytes=2 * 1024 * 1024)
    assert exc_info.value.code == errors.XLSX_TOO_LARGE_UNCOMPRESSED


def test_open_workbook_rejects_too_many_entries() -> None:
    """Архивы с аномальным количеством внутренних файлов отклоняются."""
    extra = {f"xl/part_{i}.xml": b"test" for i in range(15)}
    payload = _create_minimal_xlsx(extra)
    with pytest.raises(WorkbookReadError) as exc_info:
        open_workbook(payload, max_entries=10)
    assert exc_info.value.code == errors.XLSX_TOO_LARGE_UNCOMPRESSED


def _mark_encrypted(payload: bytes) -> bytes:
    data = bytearray(payload)
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        index = data.find(signature)
        while index != -1:
            data[index + offset] |= 0x1
            index = data.find(signature, index + 4)
    return bytes(data)


def test_open_workbook_rejects_encrypted_xlsx() -> None:
    """Зашифрованные паролем архивы отклоняются с кодом ENCRYPTED_XLSX."""
    payload = _mark_encrypted(_create_minimal_xlsx())
    with pytest.raises(WorkbookReadError) as exc_info:
        open_workbook(payload)
    assert exc_info.value.code == errors.ENCRYPTED_XLSX


def test_open_workbook_supports_data_only() -> None:
    """open_workbook поддерживает флаг data_only для чтения вычисленных значений."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "=1+1"
    buf = BytesIO()
    wb.save(buf)
    payload = buf.getvalue()

    book_with_formulas = open_workbook(payload, data_only=False)
    assert book_with_formulas.active["A1"].value == "=1+1"

    book_data_only = open_workbook(payload, data_only=True)
    assert book_data_only is not None
