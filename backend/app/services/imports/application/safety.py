"""Проверки безопасности файла до его разбора.

Задача слоя — не дать openpyxl прикоснуться к недоверенному файлу, пока не проверены
размер, структура архива, признаки «zip-бомбы» и форма листов. Архив никогда не
распаковывается на файловую систему: имена элементов не используются как пути.

Форма листа проверяется здесь, а не после открытия книги, потому что openpyxl создаёт
объекты ячеек уже при разборе XML: к моменту, когда книга открыта, память выделена и
ограничивать нечего. Проверяются три величины, и вместе они дают конечный потолок числа
ячеек, которые книга вообще способна заставить создать: номер строки, номер колонки и
общее количество заполненных ячеек.
"""

import xml.etree.ElementTree as ElementTree
import zipfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from io import BytesIO
from typing import Final

from openpyxl.utils import get_column_letter

from app.services.imports import errors
from app.services.imports.templates import spec
from app.services.imports.templates.reader import WorkbookReadError

# Признак зашифрованного элемента архива в общем поле флагов ZIP.
_ENCRYPTED_FLAG: Final = 0x1
# Книга Excel состоит из десятков элементов; тысячи — признак подготовленного файла.
DEFAULT_MAX_ENTRIES: Final = 512
_VBA_ENTRY: Final = "vbaProject.bin"
# Листы книги в архиве; `xl/worksheets/_rels/...` сюда не попадает — там нет строк.
_WORKSHEET_PREFIX: Final = "xl/worksheets/"
_WORKBOOK_PART: Final = "xl/workbook.xml"
_WORKBOOK_RELS_PART: Final = "xl/_rels/workbook.xml.rels"
# Первая строка листа — заголовок, ниже идут данные.
_HEADER_ROWS: Final = 1

# Самый широкий лист шаблонов задаёт границу для листа с данными. Набор данных на этом шаге
# ещё неизвестен (он объявлен в `_META`, который читает уже openpyxl), поэтому граница общая
# для всех бизнес-листов, включая дополнительные; точную проверку по колонкам своего листа
# делает разбор.
MAX_TEMPLATE_COLUMNS: Final = max(
    len(columns)
    for template in spec.TEMPLATES.values()
    for columns in (template.columns, *(sheet.columns for sheet in template.extra_sheets))
)
# Служебные листы генератора — две колонки: «Код»/«Название» и «Параметр»/«Значение».
SERVICE_SHEET_COLUMNS: Final = 2
# Запас на служебные листы при подсчёте ячеек: справочники и календарь целиком.
SERVICE_SHEET_CELLS: Final = 20_000
# Последняя колонка Excel (XFD): дальше номера не растут.
_MAX_EXCEL_COLUMN: Final = 16_384


@dataclass(frozen=True, slots=True)
class SafetyLimits:
    """Ограничения приёма файла; значения приходят из настроек приложения."""

    max_file_size_bytes: int
    max_uncompressed_size_bytes: int
    max_rows: int
    max_entries: int = DEFAULT_MAX_ENTRIES


def _reject(code: str, message: str) -> WorkbookReadError:
    return WorkbookReadError(code, message)


def _is_unsafe_entry_name(name: str) -> bool:
    """Имя элемента архива, которому нельзя доверять как относительному пути."""
    if not name or name.startswith("/") or name.startswith("\\"):
        return True
    if "\\" in name or "\x00" in name:
        return True
    if len(name) > 1 and name[1] == ":":  # путь с буквой диска Windows
        return True
    return any(part in ("..", ".") for part in name.split("/"))


def _check_entries(entries: Iterable[zipfile.ZipInfo], limits: SafetyLimits) -> None:
    total_uncompressed = 0
    count = 0
    for entry in entries:
        count += 1
        if count > limits.max_entries:
            raise _reject(
                errors.XLSX_TOO_LARGE_UNCOMPRESSED,
                f"в книге больше {limits.max_entries} внутренних элементов",
            )
        if entry.flag_bits & _ENCRYPTED_FLAG:
            raise _reject(
                errors.ENCRYPTED_XLSX,
                "книга защищена паролем: снимите шифрование и загрузите файл заново",
            )
        if _is_unsafe_entry_name(entry.filename):
            raise _reject(
                errors.UNSAFE_ARCHIVE_ENTRY,
                "структура файла повреждена или подделана: недопустимое имя элемента",
            )
        if entry.filename.rsplit("/", 1)[-1] == _VBA_ENTRY:
            raise _reject(errors.MACRO_NOT_ALLOWED, "книги с макросами не принимаются")
        total_uncompressed += entry.file_size
        if total_uncompressed > limits.max_uncompressed_size_bytes:
            limit_mb = limits.max_uncompressed_size_bytes // (1024 * 1024)
            raise _reject(
                errors.XLSX_TOO_LARGE_UNCOMPRESSED,
                f"распакованный размер книги превышает {limit_mb} МБ",
            )


def max_sheet_row(limits: SafetyLimits) -> int:
    """Наибольший номер строки, который может занимать корректный шаблон.

    Отдельного ограничения не вводится: граница выводится из `IMPORT_MAX_ROWS` — заголовок
    плюс разрешённое число строк данных. Ниже размеченных генератором строк граница не
    опускается: они есть на листе даже в пустом шаблоне.
    """
    return _HEADER_ROWS + max(limits.max_rows, spec.DATA_ROWS)


def max_workbook_cells(limits: SafetyLimits) -> int:
    """Потолок числа заполненных ячеек во всей книге.

    Границы строки и колонки ограничивают один лист, но число листов книгой не задано,
    поэтому нужен общий счёт: иначе десяток листов предельного размера снова дал бы
    миллионы объектов. Величина выводится из тех же границ — полный лист данных плюс запас
    на служебные листы, — а не задаётся отдельной настройкой.
    """
    return max_sheet_row(limits) * MAX_TEMPLATE_COLUMNS + SERVICE_SHEET_CELLS


def _local_name(tag: str) -> str:
    """Имя тега без пространства имён: `{...}row` → `row`."""
    return tag.rsplit("}", 1)[-1]


def _column_index(reference: str | None, previous: int) -> int:
    """Номер колонки из ссылки ячейки вида `XFD1048576`.

    Без ссылки ячейка идёт следующей по порядку — это допускает формат. Буквы считаются
    только латинские: любой другой символ обрывает буквенную часть, поэтому подделанная
    ссылка не может дать ни исключения, ни бесконечного роста номера.
    """
    if not reference:
        return previous + 1
    index = 0
    for char in reference:
        position = ord(char.upper()) - 64
        if not 1 <= position <= 26:
            break
        index = index * 26 + position
        if index > _MAX_EXCEL_COLUMN:
            return _MAX_EXCEL_COLUMN
    return index or previous + 1


def _service_sheet(title: str) -> bool:
    """Служебный лист генератора: `_META` и справочники `_REF_*`."""
    return title == spec.META_SHEET or title.startswith(spec.REFERENCE_SHEET_PREFIX)


def _sheet_titles(archive: zipfile.ZipFile) -> Mapping[str, str]:
    """Соответствие «элемент архива → название листа» из `workbook.xml` и его связей.

    Нужно, чтобы служебные листы проверялись по своему контракту, а не по границе листа
    данных. Если разметку прочитать не удалось, возвращается пустое соответствие: тогда ко
    всем листам применяется граница листа данных — она шире, поэтому штатный файл не
    пострадает, а книга без `workbook.xml` всё равно будет отклонена при открытии.
    """
    names = set(archive.namelist())
    if _WORKBOOK_PART not in names or _WORKBOOK_RELS_PART not in names:
        return {}
    try:
        with archive.open(_WORKBOOK_RELS_PART) as stream:
            targets = {
                element.get("Id"): element.get("Target", "")
                for element in ElementTree.parse(stream).getroot()
                if _local_name(element.tag) == "Relationship"
            }
        with archive.open(_WORKBOOK_PART) as stream:
            root = ElementTree.parse(stream).getroot()
    except (ElementTree.ParseError, NotImplementedError, zipfile.BadZipFile, EOFError):
        return {}

    titles: dict[str, str] = {}
    for element in root.iter():
        if _local_name(element.tag) != "sheet":
            continue
        title = element.get("name")
        relation = next(
            (value for key, value in element.attrib.items() if _local_name(key) == "id"), None
        )
        target = targets.get(relation or "")
        if title is None or not target:
            continue
        part = target.lstrip("/") if target.startswith("/") else f"xl/{target.lstrip('./')}"
        titles[part] = title
    return titles


def _check_sheet_shape(
    archive: zipfile.ZipFile,
    name: str,
    limits: SafetyLimits,
    *,
    max_column: int,
    cells_left: int,
) -> int:
    """Проверяет форму одного листа; возвращает число встреченных ячеек.

    XML читается потоком: разобранные строки сразу удаляются из дерева, а на первом же
    нарушении разбор прекращается. Поэтому ни объём книги, ни номер последней строки, ни
    число ячеек не превращаются в потребление памяти — в отличие от обхода листа средствами
    openpyxl, который создаёт объект на каждую ячейку и достраивает пустые до конца листа.
    """
    row_limit = max_sheet_row(limits)
    number = 0
    column = 0
    cells = 0
    container: ElementTree.Element | None = None
    try:
        with archive.open(name) as stream:
            for event, element in ElementTree.iterparse(stream, events=("start", "end")):
                tag = _local_name(element.tag)
                if event == "start":
                    if tag == "sheetData":
                        container = element
                    elif tag == "row":
                        raw = element.get("r")
                        # Номер строки необязателен: без него строки идут подряд.
                        number = int(raw) if raw is not None and raw.isdigit() else number + 1
                        column = 0
                        if number > row_limit:
                            raise _reject(
                                errors.TOO_MANY_ROWS,
                                f"в книге есть строки ниже строки {row_limit}: удалите лишние "
                                "строки под данными и сохраните файл заново",
                            )
                    elif tag == "c":
                        column = _column_index(element.get("r"), column)
                        cells += 1
                        if column > max_column:
                            raise _reject(
                                errors.UNKNOWN_COLUMN,
                                f"в книге есть заполненные ячейки правее колонки "
                                f"{get_column_letter(max_column)} (найдена "
                                f"{get_column_letter(column)}): шаблон изменён — удалите "
                                "лишние колонки и сохраните файл заново",
                            )
                        if cells > cells_left:
                            raise _reject(
                                errors.XLSX_TOO_LARGE_UNCOMPRESSED,
                                "в книге слишком много заполненных ячеек: "
                                f"допустимо не больше {max_workbook_cells(limits)}",
                            )
                elif event == "end" and tag == "row" and container is not None:
                    container.clear()
    except ElementTree.ParseError:
        # Лист не разбирается как XML: форму определить нечем, и файл всё равно будет
        # отклонён при открытии книги (FILE_UNREADABLE).
        return cells
    except NotImplementedError as exc:
        raise _reject(
            errors.FILE_UNREADABLE,
            "в книге используется неподдерживаемый метод сжатия: пересохраните файл из Excel",
        ) from exc
    except (zipfile.BadZipFile, EOFError) as exc:
        raise _reject(errors.FILE_UNREADABLE, "архив книги повреждён") from exc
    return cells


def check_file(payload: bytes, limits: SafetyLimits) -> None:
    """Проверяет файл до разбора. Поднимает `WorkbookReadError` с кодом ошибки."""
    if len(payload) > limits.max_file_size_bytes:
        limit_mb = limits.max_file_size_bytes // (1024 * 1024)
        raise _reject(errors.FILE_TOO_LARGE, f"файл больше {limit_mb} МБ")

    buffer = BytesIO(payload)
    if not zipfile.is_zipfile(buffer):
        raise _reject(
            errors.FILE_NOT_XLSX,
            "ожидается файл .xlsx; форматы .xls и .csv не поддерживаются",
        )

    buffer.seek(0)
    try:
        with zipfile.ZipFile(buffer) as archive:
            _check_entries(archive.infolist(), limits)
            titles = _sheet_titles(archive)
            budget = max_workbook_cells(limits)
            for name in archive.namelist():
                if not (name.startswith(_WORKSHEET_PREFIX) and name.endswith(".xml")):
                    continue
                title = titles.get(name)
                max_column = (
                    SERVICE_SHEET_COLUMNS
                    if title is not None and _service_sheet(title)
                    else MAX_TEMPLATE_COLUMNS
                )
                budget -= _check_sheet_shape(
                    archive, name, limits, max_column=max_column, cells_left=budget
                )
    except zipfile.BadZipFile as exc:
        raise _reject(errors.FILE_UNREADABLE, "архив книги повреждён") from exc
