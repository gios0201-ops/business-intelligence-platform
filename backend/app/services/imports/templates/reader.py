"""Низкоуровневое чтение XLSX: проверки файла, служебный лист `_META`, строки данных.

Книга открывается с `data_only=False`: нужны сами формулы, потому что формула в
пользовательской ячейке данных запрещена. Кешированные значения не используются.
"""

import logging
import xml.etree.ElementTree as ElementTree
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO, Final

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.workbook import Workbook
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.worksheet import Worksheet

from app.services.imports import errors
from app.services.imports.templates import spec

logger = logging.getLogger(__name__)

# Признак книги с макросами: .xlsm/.xltm хранят проект VBA отдельным элементом архива.
_VBA_ENTRY: Final = "vbaProject.bin"
# `_META` — служебный лист с фиксированным набором параметров: он не может быть длинным.
# Это не ограничение объёма данных пользователя, поэтому с `IMPORT_MAX_ROWS` не спорит.
META_MAX_ROW: Final = 64


class WorkbookReadError(Exception):
    """Файл невозможно прочитать как шаблон: дальнейший разбор бессмысленен."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class CellValue:
    """Значение ячейки вместе с признаками, важными для валидации."""

    value: Any
    is_formula: bool = False
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class SheetRow:
    """Строка листа: номер в Excel и значения по ключам колонок спецификации."""

    number: int
    cells: Mapping[str, CellValue]

    @property
    def is_blank(self) -> bool:
        return all(
            cell.value is None or (isinstance(cell.value, str) and not cell.value.strip())
            for cell in self.cells.values()
        )


def _to_bytes(source: bytes | bytearray | str | Path | BinaryIO) -> bytes:
    if isinstance(source, bytes | bytearray):
        return bytes(source)
    if isinstance(source, str | Path):
        return Path(source).read_bytes()
    return source.read()


# Ограничения безопасности при прямом чтении книги (эшелонированная защита).
DEFAULT_MAX_ENTRIES: Final = 512
DEFAULT_MAX_UNCOMPRESSED_BYTES: Final = 150 * 1024 * 1024  # 150 МБ
_ENCRYPTED_FLAG: Final = 0x1


def _is_unsafe_entry_name(name: str) -> bool:
    """Имя элемента архива, которому нельзя доверять как относительному пути."""
    if not name or name.startswith("/") or name.startswith("\\"):
        return True
    if "\\" in name or "\x00" in name:
        return True
    if len(name) > 1 and name[1] == ":":  # путь с буквой диска Windows
        return True
    return any(part in ("..", ".") for part in name.split("/"))


def open_workbook(
    source: bytes | bytearray | str | Path | BinaryIO,
    *,
    data_only: bool = False,
    max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
    max_entries: int = DEFAULT_MAX_ENTRIES,
) -> Workbook:
    """Открывает .xlsx, отклоняя не-XLSX, книги с макросами и потенциально опасные архивы."""
    payload = _to_bytes(source)
    buffer = BytesIO(payload)
    if not zipfile.is_zipfile(buffer):
        raise WorkbookReadError(
            errors.FILE_NOT_XLSX, "ожидается файл .xlsx; форматы .xls и .csv не поддерживаются"
        )
    buffer.seek(0)
    with zipfile.ZipFile(buffer) as archive:
        entries = archive.infolist()
        if len(entries) > max_entries:
            raise WorkbookReadError(
                errors.XLSX_TOO_LARGE_UNCOMPRESSED,
                f"в книге больше {max_entries} внутренних элементов",
            )
        total_uncompressed = 0
        for entry in entries:
            if entry.flag_bits & _ENCRYPTED_FLAG:
                raise WorkbookReadError(
                    errors.ENCRYPTED_XLSX,
                    "книга защищена паролем: снимите шифрование и загрузите файл заново",
                )
            if _is_unsafe_entry_name(entry.filename):
                raise WorkbookReadError(
                    errors.UNSAFE_ARCHIVE_ENTRY,
                    "структура файла повреждена или подделана: недопустимое имя элемента",
                )
            if entry.filename.rsplit("/", 1)[-1] == _VBA_ENTRY:
                raise WorkbookReadError(
                    errors.MACRO_NOT_ALLOWED, "книги с макросами не принимаются"
                )
            total_uncompressed += entry.file_size
            if total_uncompressed > max_uncompressed_bytes:
                limit_mb = max_uncompressed_bytes // (1024 * 1024)
                raise WorkbookReadError(
                    errors.XLSX_TOO_LARGE_UNCOMPRESSED,
                    f"распакованный размер книги превышает {limit_mb} МБ",
                )

    buffer.seek(0)
    try:
        return load_workbook(buffer, data_only=data_only, keep_links=False)
    except (
        InvalidFileException,
        zipfile.BadZipFile,
        # Повреждённый или обрезанный XML внутри корректного архива: `ParseError` наследует
        # `SyntaxError`, поэтому в `ValueError` не попадает и без явного перечисления
        # выходил бы наружу как внутренняя ошибка сервера.
        ElementTree.ParseError,
        # Элемент архива сжат методом, которого нет в этой сборке Python (например Deflate64).
        NotImplementedError,
        EOFError,
        KeyError,
        ValueError,
    ) as exc:
        # Наружу — устойчивый текст без внутренних подробностей; чем именно не понравился
        # файл, видит оператор в журнале. Это ожидаемый исход для присланного файла, а не
        # сбой, поэтому уровень INFO и без трассировки.
        logger.info("workbook is unreadable: %s", type(exc).__name__)
        raise WorkbookReadError(
            errors.FILE_UNREADABLE,
            "файл не читается как книга Excel: возможно, он повреждён — "
            "пересохраните его из Excel и загрузите заново",
        ) from exc


def cell_value(cell: Any) -> CellValue:
    """Значение ячейки с отметками «формула» и «ошибка Excel»."""
    value = cell.value
    is_formula = cell.data_type == "f" or isinstance(value, ArrayFormula)
    if isinstance(value, str) and value.startswith("="):
        is_formula = True
    return CellValue(value=value, is_formula=is_formula, is_error=cell.data_type == "e")


def read_meta(workbook: Workbook) -> dict[str, Any]:
    """Читает скрытый лист `_META` как пары «параметр → значение»."""
    if spec.META_SHEET not in workbook.sheetnames:
        raise WorkbookReadError(
            errors.MISSING_META,
            f"в файле нет служебного листа {spec.META_SHEET}; используйте актуальный шаблон",
        )
    sheet = workbook[spec.META_SHEET]
    if sheet.max_row > META_MAX_ROW:
        raise WorkbookReadError(
            errors.INVALID_META,
            f"лист {spec.META_SHEET} длиннее {META_MAX_ROW} строк: используйте актуальный шаблон",
        )
    meta: dict[str, Any] = {}
    for row in sheet.iter_rows(min_col=1, max_col=2, max_row=META_MAX_ROW):
        key_cell, value_cell = (cell_value(cell) for cell in row[:2])
        if key_cell.is_formula or value_cell.is_formula:
            raise WorkbookReadError(errors.INVALID_META, f"лист {spec.META_SHEET} содержит формулы")
        if not isinstance(key_cell.value, str):
            continue
        key = key_cell.value.strip()
        if key in spec.META_KEYS:
            meta[key] = value_cell.value

    missing = [key for key in spec.META_KEYS if key not in meta]
    if missing:
        raise WorkbookReadError(
            errors.INVALID_META,
            f"в листе {spec.META_SHEET} нет обязательных параметров: {', '.join(missing)}",
        )
    return meta


def read_header(sheet: Worksheet) -> list[tuple[int, str]]:
    """Заголовки первой строки: пары «номер колонки, заголовок» для непустых ячеек."""
    header: list[tuple[int, str]] = []
    for cell in sheet[1]:
        value = cell.value
        if value is None:
            continue
        title = value.strip() if isinstance(value, str) else str(value)
        if title:
            header.append((cell.column, title))
    return header


def iter_rows(sheet: Worksheet, columns: Mapping[str, int], *, max_row: int) -> Iterator[SheetRow]:
    """Строки данных (со второй) со значениями только нужных колонок.

    `max_row` обязателен: openpyxl достраивает недостающие ячейки до последней строки листа,
    поэтому обход без верхней границы превращает одну ячейку в далёкой строке в миллионы
    объектов. Границу вычисляет вызывающий по `IMPORT_MAX_ROWS`; строки ниже неё сюда не
    доходят — такой файл отклоняется раньше, а не разбирается частично.
    """
    if not columns:
        return
    max_column = max(columns.values())
    for row in sheet.iter_rows(min_row=2, min_col=1, max_col=max_column, max_row=max_row):
        by_index = {cell.column: cell for cell in row}
        cells = {
            key: cell_value(by_index[index]) for key, index in columns.items() if index in by_index
        }
        yield SheetRow(number=row[0].row, cells=cells)
