# Modified for the Nova BI demo edition. See NOTICE.
"""Генерация XLSX-шаблонов.

Справочники приходят из слоя репозитория (`references.load_reference_data`) — второго
списка категорий в коде нет. В файле не создаётся ни одной формулы: ячейки шаблона
должны содержать только значения.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from io import BytesIO
from typing import Final

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from app.services.imports.references import ReferenceData, ReferenceSet
from app.services.imports.templates import spec

# Число строк, для которых заранее заданы форматы и выпадающие списки. Значение общее с
# разбором: он обязан допускать размеченные строки даже в пустом шаблоне.
DATA_ROWS: Final = spec.DATA_ROWS

_HEADER_FILL: Final = PatternFill("solid", fgColor="FFE8EEF7")
_HEADER_FONT: Final = Font(bold=True)
_HEADER_BORDER: Final = Border(bottom=Side(style="thin", color="FF9BB0CC"))
_HEADER_ALIGNMENT: Final = Alignment(vertical="center", wrap_text=True)
_COMMENT_AUTHOR: Final = "Nova BI"

_NUMBER_FORMATS: Final = {
    spec.KIND_DATE: "DD.MM.YYYY",
    spec.KIND_PERIOD: "MM.YYYY",
    spec.KIND_YEAR: "0",
    spec.KIND_MONEY: "#,##0.00",
    spec.KIND_COUNT: "0",
    spec.KIND_TEXT: "@",
}

_REFERENCE_HEADERS: Final = ("Код", "Название")

# Лист со списком месяцев для колонок «Период»: значения вида «01.2026» принимает конвертер.
_PERIOD_SHEET: Final = "_REF_PERIOD"

# Источник списка — именованный диапазон, а не прямая ссылка на скрытый лист: так выпадающий
# список работает и в старых версиях Excel, и в LibreOffice.
_DEFINED_NAME_PREFIX: Final = "BI_REF_"

# Подсказки при вводе: Excel показывает их при выборе ячейки.
_PROMPTS: Final = {
    spec.KIND_DATE: "Выберите дату операции. Формат — дд.мм.гггг.",
    spec.KIND_PERIOD: "Выберите месяц из списка или введите любую дату этого месяца.",
    spec.KIND_YEAR: "Год числом, например 2026.",
    spec.KIND_MONEY: "Сумма в млн ₽, например 1,5. Разделитель — запятая.",
    spec.KIND_COUNT: "Целое число не меньше нуля. Пусто — значение не предоставлено.",
    spec.KIND_REFERENCE: "Выберите значение из выпадающего списка.",
    spec.KIND_SHIFT: "Выберите месяц, к которому относится операция.",
}


def _defined_name(kind: str) -> str:
    return f"{_DEFINED_NAME_PREFIX}{kind.upper()}"


def _with_prompt(validation: DataValidation, column: spec.ColumnSpec) -> DataValidation:
    prompt = _PROMPTS.get(column.kind)
    if prompt:
        validation.showInputMessage = True
        validation.promptTitle = column.title[:32]
        validation.prompt = f"{prompt} {column.hint}" if column.hint else prompt
    return validation


def _write_header(sheet: Worksheet, columns: Sequence[spec.ColumnSpec]) -> None:
    for index, column in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=index, value=column.title)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.border = _HEADER_BORDER
        cell.alignment = _HEADER_ALIGNMENT
        if column.hint:
            cell.comment = Comment(column.hint, _COMMENT_AUTHOR)
        letter = get_column_letter(index)
        sheet.column_dimensions[letter].width = column.width
        number_format = _NUMBER_FORMATS.get(column.kind)
        if number_format:
            for row in range(2, DATA_ROWS + 2):
                sheet.cell(row=row, column=index).number_format = number_format
    sheet.row_dimensions[1].height = 30
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"


def _reference_validation(
    defined_name: str, items_count: int, *, title: str
) -> DataValidation | None:
    if items_count == 0:
        return None
    validation = DataValidation(
        type="list",
        formula1=defined_name,
        allow_blank=True,
        showErrorMessage=True,
        # Предупреждение, а не запрет: список — подсказка, проверку всё равно выполняет сервер.
        errorStyle="warning",
        errorTitle="Значение вне справочника",
        error=f"Выберите значение из списка «{title}» или проверьте написание.",
    )
    validation.hide_drop_down = False
    return validation


def _column_validation(column: spec.ColumnSpec, references: ReferenceData) -> DataValidation | None:
    if column.kind == spec.KIND_REFERENCE and column.reference is not None:
        reference_set = references.set_for(column.reference)
        return _reference_validation(
            _defined_name(column.reference),
            len(reference_set.active_items),
            title=column.title,
        )
    if column.kind == spec.KIND_PERIOD:
        return _reference_validation(
            _defined_name("period"), len(references.period_ids), title=column.title
        )
    if column.kind == spec.KIND_SHIFT:
        labels = ",".join(spec.SHIFT_LABELS)
        return DataValidation(
            type="list",
            formula1=f'"{labels}"',
            allow_blank=True,
            showErrorMessage=True,
            errorStyle="warning",
            errorTitle="Недопустимое значение",
            error="Выберите месяц, к которому относится операция.",
        )
    if column.kind == spec.KIND_DATE:
        return DataValidation(
            type="date",
            operator="between",
            formula1="DATE(2000,1,1)",
            formula2="DATE(2100,12,31)",
            allow_blank=True,
            showErrorMessage=True,
            errorStyle="warning",
            errorTitle="Недопустимая дата",
            error="Введите дату в формате дд.мм.гггг.",
        )
    if column.kind == spec.KIND_YEAR:
        return DataValidation(
            type="whole",
            operator="between",
            formula1="2000",
            formula2="2100",
            allow_blank=True,
            showErrorMessage=True,
            errorStyle="warning",
            errorTitle="Недопустимый год",
            error="Введите год числом, например 2026.",
        )
    if column.kind == spec.KIND_COUNT:
        return DataValidation(
            type="whole",
            operator="greaterThanOrEqual",
            formula1="0",
            allow_blank=True,
            showErrorMessage=True,
            errorStyle="warning",
            errorTitle="Недопустимое значение",
            error="Численность — целое неотрицательное число.",
        )
    return None


def _add_validations(
    sheet: Worksheet, columns: Sequence[spec.ColumnSpec], references: ReferenceData
) -> None:
    for index, column in enumerate(columns, start=1):
        validation = _column_validation(column, references)
        if validation is None:
            continue
        sheet.add_data_validation(_with_prompt(validation, column))
        letter = get_column_letter(index)
        validation.add(f"{letter}2:{letter}{DATA_ROWS + 1}")


def _register_list_source(workbook: Workbook, sheet_title: str, kind: str, rows: int) -> None:
    """Именованный диапазон значений справочника — источник выпадающего списка."""
    if rows == 0:
        return
    reference = f"'{sheet_title}'!$B$2:$B${rows + 1}"
    workbook.defined_names[_defined_name(kind)] = DefinedName(
        _defined_name(kind), attr_text=reference
    )


def _write_reference_sheet(workbook: Workbook, kind: str, reference_set: ReferenceSet) -> None:
    title = spec.reference_sheet_name(kind)
    sheet = workbook.create_sheet(title)
    sheet.append(list(_REFERENCE_HEADERS))
    for item in reference_set.active_items:
        sheet.append([item.code, item.name])
    sheet.column_dimensions["A"].width = 24
    sheet.column_dimensions["B"].width = 48
    sheet.sheet_state = "hidden"
    _register_list_source(workbook, title, kind, len(reference_set.active_items))


def _write_period_sheet(workbook: Workbook, references: ReferenceData) -> None:
    """Список месяцев календаря: код `202601` и подпись `01.2026` для выпадающего списка."""
    sheet = workbook.create_sheet(_PERIOD_SHEET)
    sheet.append(list(_REFERENCE_HEADERS))
    periods = sorted(references.period_ids)
    for period_id in periods:
        sheet.append([str(period_id), f"{period_id % 100:02d}.{period_id // 100}"])
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 16
    sheet.sheet_state = "hidden"
    _register_list_source(workbook, _PERIOD_SHEET, "period", len(periods))


def _write_meta(
    workbook: Workbook, template: spec.TemplateSpec, generated_at: datetime, version: int
) -> None:
    sheet = workbook.create_sheet(spec.META_SHEET)
    sheet.append(["Параметр", "Значение"])
    rows: Sequence[tuple[str, object]] = (
        (spec.META_KEY_TEMPLATE_VERSION, version),
        (spec.META_KEY_DATASET_TYPE, template.dataset_type),
        (spec.META_KEY_UNIT, template.unit),
        (spec.META_KEY_GENERATED_AT, generated_at.astimezone(UTC).isoformat()),
    )
    for key, value in rows:
        sheet.append([key, value])
    sheet.column_dimensions["A"].width = 20
    sheet.column_dimensions["B"].width = 36
    sheet.sheet_state = "hidden"


def build_workbook(
    template: spec.TemplateSpec,
    references: ReferenceData,
    *,
    generated_at: datetime | None = None,
    version: int | None = None,
) -> Workbook:
    """Собирает книгу шаблона: листы данных, скрытые справочники и `_META`.

    `version` — поддерживаемая версия шаблона; по умолчанию текущая. Прежняя версия нужна
    там, где надо воспроизвести файл, который пользователь мог получить раньше (D142, D145).
    """
    if version is None:
        version = template.version
    elif version not in template.supported_versions:
        raise ValueError(f"версия {version} шаблона {template.dataset_type} не поддерживается")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = template.sheet_title
    # Состав колонок — свойство версии файла (D142, D145).
    columns = template.columns_for(version)
    _write_header(sheet, columns)
    data_sheets = [(sheet, columns)]
    for extra in template.extra_sheets:
        extra_sheet = workbook.create_sheet(extra.sheet_title)
        _write_header(extra_sheet, extra.columns)
        data_sheets.append((extra_sheet, extra.columns))

    for kind in template.reference_kinds:
        _write_reference_sheet(workbook, kind, references.set_for(kind))
    if any(column.kind == spec.KIND_PERIOD for _, columns in data_sheets for column in columns):
        _write_period_sheet(workbook, references)
    for data_sheet, columns in data_sheets:
        _add_validations(data_sheet, columns, references)
    _write_meta(workbook, template, generated_at or datetime.now(UTC), version)
    return workbook


def render_template(
    dataset_type: str,
    references: ReferenceData,
    *,
    generated_at: datetime | None = None,
    version: int | None = None,
) -> bytes:
    """Готовый файл шаблона для набора данных; по умолчанию — текущей версии."""
    template = spec.get_template(dataset_type)
    workbook = build_workbook(template, references, generated_at=generated_at, version=version)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def template_file_name(dataset_type: str) -> str:
    """Имя файла шаблона. Набор данных определяется по `_META`, а не по имени файла."""
    return f"nova_bi_{dataset_type.lower()}_v{spec.get_template(dataset_type).version}.xlsx"
