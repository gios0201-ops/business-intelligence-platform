"""Проверки файла до разбора: размер, структура архива, «zip-бомба», форма листов."""

import time
import zipfile
from io import BytesIO

import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from app.services.imports import errors
from app.services.imports.application.safety import (
    MAX_TEMPLATE_COLUMNS,
    SERVICE_SHEET_COLUMNS,
    SafetyLimits,
    check_file,
    max_sheet_row,
    max_workbook_cells,
)
from app.services.imports.references import ReferenceData
from app.services.imports.templates import generator, spec
from app.services.imports.templates.reader import WorkbookReadError

# Deflate64: метод сжатия, который встречается у архиваторов Windows и не поддерживается
# стандартной библиотекой Python.
_DEFLATE64 = 9

LIMITS = SafetyLimits(
    max_file_size_bytes=1024 * 1024,
    max_uncompressed_size_bytes=4 * 1024 * 1024,
    max_rows=1000,
)


def expect_rejection(code: str, payload: bytes, limits: SafetyLimits = LIMITS) -> None:
    with pytest.raises(WorkbookReadError) as exc_info:
        check_file(payload, limits)
    assert exc_info.value.code == code


def _mark_encrypted(payload: bytes) -> bytes:
    """Ставит бит шифрования в заголовках архива.

    zipfile перезаписывает поле флагов при записи, поэтому бит проставляется в готовых
    байтах: в локальном заголовке (смещение 6) и в центральном каталоге (смещение 8).
    """
    data = bytearray(payload)
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        index = data.find(signature)
        while index != -1:
            data[index + offset] |= 0x1
            index = data.find(signature, index + 4)
    return bytes(data)


def _set_compression_method(payload: bytes, method: int) -> bytes:
    """Подменяет метод сжатия в заголовках архива.

    Записать такой элемент через `zipfile` нельзя — библиотека сама откажется, — поэтому
    поле правится в готовых байтах: в локальном заголовке (смещение 8) и в центральном
    каталоге (смещение 10).
    """
    data = bytearray(payload)
    for signature, offset in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
        index = data.find(signature)
        while index != -1:
            data[index + offset : index + offset + 2] = method.to_bytes(2, "little")
            index = data.find(signature, index + 4)
    return bytes(data)


def zip_with(entries: list[tuple[str, bytes]], *, encrypted: bool = False) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name)
            # ZipInfo по умолчанию ZIP_STORED и не наследует режим сжатия у ZipFile.
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    payload = buffer.getvalue()
    return _mark_encrypted(payload) if encrypted else payload


def test_generated_template_passes(references: ReferenceData) -> None:
    check_file(generator.render_template("FIN_FACT", references), LIMITS)


def test_oversized_compressed_file_is_rejected() -> None:
    payload = b"x" * (LIMITS.max_file_size_bytes + 1)
    expect_rejection(errors.FILE_TOO_LARGE, payload)


def test_non_zip_payload_is_rejected() -> None:
    expect_rejection(errors.FILE_NOT_XLSX, b"plain text, not a workbook")


def test_oversized_uncompressed_content_is_rejected() -> None:
    """Хорошо сжимаемый файл не должен превращаться в гигабайты при разборе."""
    payload = zip_with([("xl/worksheets/sheet1.xml", b"0" * (8 * 1024 * 1024))])
    assert len(payload) < LIMITS.max_file_size_bytes
    expect_rejection(errors.XLSX_TOO_LARGE_UNCOMPRESSED, payload)


def test_too_many_entries_is_rejected() -> None:
    payload = zip_with([(f"xl/part{index}.xml", b"x") for index in range(600)])
    expect_rejection(errors.XLSX_TOO_LARGE_UNCOMPRESSED, payload)


@pytest.mark.parametrize(
    "name",
    ["../escape.xml", "/absolute.xml", "a/../../escape.xml", "C:/windows.xml"],
)
def test_unsafe_entry_names_are_rejected(name: str) -> None:
    expect_rejection(errors.UNSAFE_ARCHIVE_ENTRY, zip_with([(name, b"x")]))


def test_encrypted_archive_is_rejected() -> None:
    expect_rejection(errors.ENCRYPTED_XLSX, zip_with([("xl/workbook.xml", b"x")], encrypted=True))


def test_macro_project_is_rejected() -> None:
    expect_rejection(errors.MACRO_NOT_ALLOWED, zip_with([("xl/vbaProject.bin", b"\x00")]))


def _far_cell_workbook(references: ReferenceData, row: int, column: int = 1) -> bytes:
    """Маленький файл с одиночной ячейкой в далёкой строке или колонке."""
    payload = generator.render_template("FIN_FACT", references)
    workbook = load_workbook(BytesIO(payload))
    workbook["Финансовый факт"].cell(row=row, column=column, value=" ")
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("row", [2000, 200_000, 1_048_576])
def test_sheet_with_content_below_limit_is_rejected(references: ReferenceData, row: int) -> None:
    """Разрежённый лист отклоняется по XML — до того, как openpyxl создаст ячейки."""
    payload = _far_cell_workbook(references, row)
    assert len(payload) < 64 * 1024, "файл-ловушка остаётся маленьким"
    started = time.monotonic()
    expect_rejection(errors.TOO_MANY_ROWS, payload)
    assert time.monotonic() - started < 5.0


def test_sheet_within_limit_passes(references: ReferenceData) -> None:
    """Граница считается от IMPORT_MAX_ROWS: строка ровно на ней ещё допустима."""
    payload = _far_cell_workbook(references, max_sheet_row(LIMITS))
    check_file(payload, LIMITS)


def test_unsupported_compression_method_is_rejected() -> None:
    """Элемент, сжатый методом, которого нет в этой сборке Python, — не 500."""
    payload = _set_compression_method(
        zip_with([("xl/worksheets/sheet1.xml", b"<worksheet/>")]), _DEFLATE64
    )
    expect_rejection(errors.FILE_UNREADABLE, payload)


def test_unparsable_sheet_xml_is_left_to_the_workbook_reader() -> None:
    """Проверка формы не подменяет собой чтение книги: битый XML отклоняет reader."""
    payload = zip_with([("xl/worksheets/sheet1.xml", b"<worksheet><sheetData><row")])
    check_file(payload, LIMITS)


def test_limits_come_from_configuration() -> None:
    generous = SafetyLimits(
        max_file_size_bytes=64 * 1024 * 1024,
        max_uncompressed_size_bytes=256 * 1024 * 1024,
        max_rows=10,
    )
    payload = zip_with([("xl/worksheets/sheet1.xml", b"0" * (8 * 1024 * 1024))])
    check_file(payload, generous)


# --- ширина и плотность книги -------------------------------------------------

# Границы, совпадающие с production по умолчанию.
PRODUCTION_LIKE = SafetyLimits(
    max_file_size_bytes=25 * 1024 * 1024,
    max_uncompressed_size_bytes=150 * 1024 * 1024,
    max_rows=50_000,
)


def _sheet_xml(rows: int, columns: int, *, first_row: int = 1) -> bytes:
    """Лист с заданным числом заполненных ячеек, без openpyxl."""
    parts = ["<worksheet><sheetData>"]
    for offset in range(rows):
        number = first_row + offset
        cells = "".join(
            f'<c r="{get_column_letter(column)}{number}"><v>1</v></c>'
            for column in range(1, columns + 1)
        )
        parts.append(f'<row r="{number}">{cells}</row>')
    parts.append("</sheetData></worksheet>")
    return "".join(parts).encode()


def test_cell_beyond_the_widest_template_is_rejected(references: ReferenceData) -> None:
    """Ячейка в далёкой колонке отклоняется, а не игнорируется молча."""
    payload = _far_cell_workbook(references, row=2, column=16_384)
    assert len(payload) < 64 * 1024
    started = time.monotonic()
    expect_rejection(errors.UNKNOWN_COLUMN, payload)
    assert time.monotonic() - started < 5.0


def test_first_column_past_the_limit_is_rejected() -> None:
    """Граница — самый широкий лист шаблонов; следующая колонка уже лишняя."""
    payload = zip_with([("xl/worksheets/sheet1.xml", _sheet_xml(1, MAX_TEMPLATE_COLUMNS + 1))])
    expect_rejection(errors.UNKNOWN_COLUMN, payload, PRODUCTION_LIKE)


def test_widest_allowed_sheet_passes() -> None:
    payload = zip_with([("xl/worksheets/sheet1.xml", _sheet_xml(1, MAX_TEMPLATE_COLUMNS))])
    check_file(payload, PRODUCTION_LIKE)


def test_full_size_sheet_passes_structural_preflight() -> None:
    """50 000 строк × 6 колонок — легальный предельный файл FIN_FACT."""
    payload = zip_with([("xl/worksheets/sheet1.xml", _sheet_xml(50_000, 6))])
    started = time.monotonic()
    check_file(payload, PRODUCTION_LIKE)
    assert time.monotonic() - started < 30.0


def test_many_sheets_cannot_exceed_the_workbook_cell_budget() -> None:
    """Границы одного листа не ограничивают книгу: нужен общий счёт ячеек."""
    limits = SafetyLimits(
        max_file_size_bytes=25 * 1024 * 1024,
        max_uncompressed_size_bytes=150 * 1024 * 1024,
        max_rows=100,
    )
    budget = max_workbook_cells(limits)
    sheet = _sheet_xml(100, MAX_TEMPLATE_COLUMNS)
    per_sheet = 100 * MAX_TEMPLATE_COLUMNS
    sheets = budget // per_sheet + 2
    payload = zip_with(
        [(f"xl/worksheets/sheet{index}.xml", sheet) for index in range(1, sheets + 1)]
    )
    expect_rejection(errors.XLSX_TOO_LARGE_UNCOMPRESSED, payload, limits)


def test_service_sheets_keep_their_own_narrow_bound(references: ReferenceData) -> None:
    """`_REF_*` и `_META` проверяются по своему контракту, а не по границе листа данных."""
    payload = generator.render_template("FIN_FACT", references)
    workbook = load_workbook(BytesIO(payload))
    reference_sheet = next(
        name for name in workbook.sheetnames if name.startswith(spec.REFERENCE_SHEET_PREFIX)
    )
    workbook[reference_sheet].cell(row=2, column=SERVICE_SHEET_COLUMNS + 1, value="лишнее")
    buffer = BytesIO()
    workbook.save(buffer)
    expect_rejection(errors.UNKNOWN_COLUMN, buffer.getvalue(), PRODUCTION_LIKE)


@pytest.mark.parametrize("dataset_type", sorted(spec.TEMPLATES))
def test_every_generated_template_passes_preflight(
    dataset_type: str, references: ReferenceData
) -> None:
    """Все семь штатных шаблонов проходят проверку формы без правок."""
    check_file(generator.render_template(dataset_type, references), PRODUCTION_LIKE)
