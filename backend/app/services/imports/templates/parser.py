"""Разбор загруженного шаблона: структура, значения, справочники, правила набора.

Выпадающие списки Excel — только подсказка пользователю; здесь всё проверяется заново.
Набор данных определяется исключительно листом `_META`, а не именем файла.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Final

from openpyxl.workbook import Workbook

from app.services.imports import errors
from app.services.imports.references import KIND_TITLES, ReferenceData
from app.services.imports.templates import converters, reader, spec
from app.services.imports.templates.normalization import (
    build_record,
    build_sheet_record,
    check_deprecated_as_of_date,
    check_duplicates,
    check_gge_coverage,
    check_plan_levels,
    check_single_as_of_date,
    check_upload_year,
)
from app.services.imports.templates.records import ImportRecord
from app.services.imports.validation import ValidationResult

TemplateSource = bytes | bytearray | str | Path | BinaryIO

# Первая строка листа — заголовок, данные идут ниже.
HEADER_ROWS: Final = 1


@dataclass(slots=True)
class ParseResult:
    """Результат разбора файла: нормализованные записи и отчёт о проблемах."""

    validation: ValidationResult = field(default_factory=ValidationResult)
    dataset_type: str | None = None
    template_version: int | None = None
    unit: str | None = None
    sheet_title: str | None = None
    records: list[ImportRecord] = field(default_factory=list)
    rows_total: int = 0
    rows_ignored_empty: int = 0
    rows_valid: int = 0
    rows_rejected: int = 0

    @property
    def is_valid(self) -> bool:
        return not self.validation.has_errors


def _read_meta_values(
    workbook: Workbook, result: ParseResult, *, expected_dataset_type: str | None
) -> spec.TemplateSpec | None:
    try:
        meta = reader.read_meta(workbook)
    except reader.WorkbookReadError as exc:
        result.validation.add(exc.code, exc.message)
        return None

    dataset_type = meta[spec.META_KEY_DATASET_TYPE]
    if not isinstance(dataset_type, str) or dataset_type not in spec.TEMPLATES:
        result.validation.add(
            errors.UNKNOWN_DATASET_TYPE,
            "в файле указан неизвестный набор данных",
            raw_value=dataset_type,
        )
        return None
    result.dataset_type = dataset_type

    if expected_dataset_type is not None and dataset_type != expected_dataset_type:
        result.validation.add(
            errors.DATASET_TYPE_MISMATCH,
            f"файл относится к набору {dataset_type}, ожидался {expected_dataset_type}",
            raw_value=dataset_type,
        )
        return None

    template = spec.get_template(dataset_type)
    raw_version = meta[spec.META_KEY_TEMPLATE_VERSION]
    try:
        version = int(raw_version)
    except (TypeError, ValueError):
        version = -1
    if version not in template.supported_versions:
        result.validation.add(
            errors.INVALID_TEMPLATE_VERSION,
            f"версия шаблона не поддерживается; скачайте шаблон версии {template.version}",
            raw_value=raw_version,
        )
        return None
    result.template_version = version

    unit = meta[spec.META_KEY_UNIT]
    if unit != template.unit:
        result.validation.add(
            errors.INVALID_UNIT,
            f"единица измерения в файле не совпадает с ожидаемой ({template.unit})",
            raw_value=unit,
        )
        return None
    result.unit = template.unit
    result.sheet_title = template.sheet_title
    return template


def _map_columns(
    workbook: Workbook,
    sheet_title: str,
    columns_spec: Sequence[spec.ColumnSpec],
    result: ParseResult,
) -> dict[str, int] | None:
    if sheet_title not in workbook.sheetnames:
        result.validation.add(
            errors.MISSING_SHEET,
            f"в файле нет листа «{sheet_title}»",
        )
        return None

    header = reader.read_header(workbook[sheet_title])
    index_by_title: dict[str, int] = {}
    known_titles = {title for column in columns_spec for title in column.accepted_titles}
    for index, title in header:
        if title in index_by_title:
            result.validation.add(
                errors.DUPLICATE_COLUMN,
                f"колонка «{title}» встречается в заголовке несколько раз",
                sheet=sheet_title,
                row=1,
                column=title,
            )
            continue
        index_by_title[title] = index
        if title not in known_titles:
            result.validation.add(
                errors.UNKNOWN_COLUMN,
                f"лишняя колонка «{title}»: шаблон изменён",
                sheet=sheet_title,
                row=1,
                column=title,
            )

    columns: dict[str, int] = {}
    missing = False
    for column in columns_spec:
        # Колонка узнаётся по текущему названию или по прежнему (D163): файл, скачанный до
        # переименования, остаётся валидным.
        present = [title for title in column.accepted_titles if title in index_by_title]
        if len(present) > 1:
            # Текущее и прежнее название в одном файле — две колонки под один смысл. Взять
            # первую и промолчать нельзя: данные второй потерялись бы незаметно.
            result.validation.add(
                errors.DUPLICATE_COLUMN,
                "колонка задана дважды: " + " и ".join(f"«{title}»" for title in present),
                sheet=sheet_title,
                row=1,
                column=column.title,
            )
            missing = True
            continue
        col_index = index_by_title[present[0]] if present else None
        if col_index is None:
            result.validation.add(
                errors.MISSING_COLUMN,
                f"нет обязательной колонки «{column.title}»",
                sheet=sheet_title,
                row=1,
                column=column.title,
            )
            missing = True
            continue
        columns[column.key] = col_index
    return None if missing else columns


def _reference_message(error_code: str, title: str) -> str:
    if error_code.startswith("AMBIGUOUS_"):
        return (
            f"в справочнике «{title}» несколько записей с таким названием: "
            "однозначное сопоставление невозможно"
        )
    if error_code.startswith("INACTIVE_"):
        return f"запись справочника «{title}» неактивна"
    return f"значение отсутствует в справочнике «{title}»"


def _convert_cell(
    column: spec.ColumnSpec,
    cell: reader.CellValue,
    *,
    row_no: int,
    sheet: str,
    references: ReferenceData,
    result: ValidationResult,
) -> Any:
    """Преобразует одну непустую ячейку; `None` — значение отклонено."""
    if column.kind == spec.KIND_REFERENCE and column.reference is not None:
        if not isinstance(cell.value, str):
            result.add(
                errors.INVALID_TEXT,
                f"ожидается название ({KIND_TITLES[column.reference]}) текстом",
                sheet=sheet,
                row=row_no,
                column=column.title,
                raw_value=cell.value,
            )
            return None
        item, error_code = references.set_for(column.reference).lookup(cell.value)
        if error_code is not None:
            result.add(
                error_code,
                _reference_message(error_code, KIND_TITLES[column.reference]),
                sheet=sheet,
                row=row_no,
                column=column.title,
                raw_value=cell.value,
            )
            return None
        return item

    convert = converters.CONVERTERS[column.kind]
    try:
        return convert(cell.value)
    except converters.CellValueError as exc:
        result.add(
            exc.code,
            exc.message,
            sheet=sheet,
            row=row_no,
            column=column.title,
            raw_value=cell.value,
        )
        return None


def _parse_row(
    row: reader.SheetRow,
    sheet: str,
    columns_spec: Sequence[spec.ColumnSpec],
    *,
    references: ReferenceData,
    result: ValidationResult,
) -> dict[str, Any] | None:
    """Значения строки по ключам колонок; `None` — в строке есть ошибки."""
    values: dict[str, Any] = {}
    ok = True
    for column in columns_spec:
        cell = row.cells.get(column.key)
        if cell is None:
            continue
        if cell.is_formula:
            result.add(
                errors.FORMULA_NOT_ALLOWED,
                "формулы в ячейках данных не допускаются: вставьте значение",
                sheet=sheet,
                row=row.number,
                column=column.title,
                raw_value=cell.value,
            )
            ok = False
            continue
        if cell.is_error:
            result.add(
                errors.EXCEL_ERROR_VALUE,
                "ячейка содержит значение-ошибку Excel",
                sheet=sheet,
                row=row.number,
                column=column.title,
                raw_value=cell.value,
            )
            ok = False
            continue
        if converters.is_blank(cell.value):
            if column.required:
                result.add(
                    errors.PARTIAL_ROW,
                    f"строка заполнена частично: нет значения в колонке «{column.title}»",
                    sheet=sheet,
                    row=row.number,
                    column=column.title,
                )
                ok = False
            values[column.key] = None
            continue

        value = _convert_cell(
            column,
            cell,
            row_no=row.number,
            sheet=sheet,
            references=references,
            result=result,
        )
        if value is None:
            ok = False
            continue
        values[column.key] = value
    return values if ok else None


RecordBuilder = Callable[[dict[str, Any], int], ImportRecord | None]


@dataclass(slots=True)
class _ParsedSheet:
    """Строки одного листа: записи, число строк данных и признак обрезки по лимиту."""

    records: list[ImportRecord]
    rows: int
    truncated: bool


def _parse_sheet(
    workbook: Workbook,
    *,
    sheet_title: str,
    columns_spec: Sequence[spec.ColumnSpec],
    references: ReferenceData,
    max_rows: int | None,
    result: ParseResult,
    build: RecordBuilder,
) -> _ParsedSheet | None:
    """Разбирает строки одного листа; `None` — лист не разобран (нет листа, колонок, лишние строки).

    Счётчики строк `result` общие для всех листов файла: лимит `max_rows` и `rows_valid`
    относятся к файлу, а не к листу.
    """
    columns = _map_columns(workbook, sheet_title, columns_spec, result)
    if columns is None:
        return None

    sheet = workbook[sheet_title]
    # Вторая линия защиты от разрежённого листа: `safety.check_file` отклоняет такую
    # книгу ещё до openpyxl, но разбор вызывается и напрямую (CLI, тесты), а обход
    # листа без верхней границы стоит памяти пропорционально номеру последней строки.
    # Размеченные генератором строки есть и в пустом шаблоне, поэтому граница не может
    # быть ниже них — иначе корректный файл с несколькими строками данных отклонялся бы.
    row_limit = sheet.max_row if max_rows is None else HEADER_ROWS + max(max_rows, spec.DATA_ROWS)
    if sheet.max_row > row_limit:
        result.validation.add(
            errors.TOO_MANY_ROWS,
            f"на листе «{sheet_title}» есть содержимое ниже строки {row_limit}: "
            "удалите лишние строки под данными и сохраните файл заново",
            sheet=sheet_title,
            row=sheet.max_row,
        )
        return None

    parsed = _ParsedSheet(records=[], rows=0, truncated=False)
    # Пустыми считаются только строки между данными. Хвост листа не учитывается:
    # генератор заранее форматирует DATA_ROWS строк, и это не данные пользователя.
    pending_blank = 0
    for row in reader.iter_rows(sheet, columns, max_row=row_limit):
        if row.is_blank:
            pending_blank += 1
            continue
        result.rows_ignored_empty += pending_blank
        pending_blank = 0
        result.rows_total += 1
        if max_rows is not None and result.rows_total > max_rows:
            result.validation.add(
                errors.TOO_MANY_ROWS,
                f"в файле больше {max_rows} строк данных: разделите загрузку",
                sheet=sheet_title,
                row=row.number,
            )
            result.rows_total -= 1
            parsed.truncated = True
            break
        parsed.rows += 1
        values = _parse_row(
            row, sheet_title, columns_spec, references=references, result=result.validation
        )
        record = None if values is None else build(values, row.number)
        if record is None:
            result.rows_rejected += 1
            continue
        parsed.records.append(record)
    return parsed


def parse_workbook(
    source: TemplateSource,
    *,
    references: ReferenceData,
    expected_dataset_type: str | None = None,
    max_rows: int | None = None,
    upload_year: int | None = None,
) -> ParseResult:
    """Разбирает и проверяет файл шаблона. Ничего не записывает в БД.

    `max_rows` ограничивает число бизнес-строк всех листов файла: при превышении разбор
    прекращается с ошибкой `TOO_MANY_ROWS`, чтобы не тратить память на заведомо
    неприемлемый файл.

    `upload_year` — год, выбранный пользователем при загрузке лимитов (D145). Для шаблона
    без «Даты актуальности» он обязателен: без него неизвестно, какой год замещает загрузка.
    """
    result = ParseResult()
    try:
        workbook = reader.open_workbook(source)
    except reader.WorkbookReadError as exc:
        result.validation.add(exc.code, exc.message)
        return result

    extras: list[tuple[spec.SheetSpec, _ParsedSheet]] = []
    try:
        found = _read_meta_values(workbook, result, expected_dataset_type=expected_dataset_type)
        if found is None:
            return result
        template: spec.TemplateSpec = found
        if not check_upload_year(template, result.template_version, upload_year, result.validation):
            return result

        def build_main(values: dict[str, Any], row_no: int) -> ImportRecord | None:
            return build_record(
                template,
                values,
                row_no=row_no,
                sheet=template.sheet_title,
                references=references,
                result=result.validation,
                upload_year=upload_year,
            )

        main = _parse_sheet(
            workbook,
            sheet_title=template.sheet_title,
            # Состав колонок берётся по версии файла: у прежней версии новых колонок нет (D142).
            columns_spec=template.columns_for(result.template_version),
            references=references,
            max_rows=max_rows,
            result=result,
            build=build_main,
        )
        if main is None:
            return result
        if main.truncated:
            # Набор строк неполон: проверки уровня файла на нём не имеют смысла.
            result.records = list(main.records)
            result.rows_valid = len(result.records)
            return result

        sheets_ok = True
        for sheet_spec in template.extra_sheets:

            def build_extra(
                values: dict[str, Any], row_no: int, sheet_spec: spec.SheetSpec = sheet_spec
            ) -> ImportRecord | None:
                return build_sheet_record(
                    template,
                    sheet_spec,
                    values,
                    row_no=row_no,
                    references=references,
                    result=result.validation,
                )

            parsed = _parse_sheet(
                workbook,
                sheet_title=sheet_spec.sheet_title,
                columns_spec=sheet_spec.columns,
                references=references,
                max_rows=max_rows,
                result=result,
                build=build_extra,
            )
            if parsed is None:
                sheets_ok = False
                continue
            extras.append((sheet_spec, parsed))
            if parsed.truncated:
                break
    finally:
        workbook.close()

    records = [*main.records, *(record for _, parsed in extras for record in parsed.records)]
    result.records = records
    result.rows_valid = len(records)
    if not sheets_ok or any(parsed.truncated for _, parsed in extras):
        return result
    if main.rows == 0:
        result.validation.add(
            errors.EMPTY_DATA,
            f"на листе «{template.sheet_title}» нет заполненных строк",
            sheet=template.sheet_title,
        )
        return result
    for sheet_spec, parsed in extras:
        if sheet_spec.requires_rows and parsed.rows == 0:
            result.validation.add(
                errors.EMPTY_DATA,
                f"на листе «{sheet_spec.sheet_title}» нет заполненных строк",
                sheet=sheet_spec.sheet_title,
            )

    sheet = template.sheet_title
    check_duplicates(template, main.records, sheet=sheet, result=result.validation)
    for sheet_spec, parsed in extras:
        check_duplicates(
            sheet_spec, parsed.records, sheet=sheet_spec.sheet_title, result=result.validation
        )
    check_plan_levels(template, main.records, sheet=sheet, result=result.validation)
    check_single_as_of_date(template, main.records, sheet=sheet, result=result.validation)
    check_deprecated_as_of_date(template, result.template_version, result=result.validation)
    check_gge_coverage(template, records, references=references, result=result.validation)
    return result


def parse_template_file(
    path: str | Path,
    *,
    references: ReferenceData,
    expected_dataset_type: str | None = None,
) -> ParseResult:
    """Удобная обёртка для разбора файла с диска (тесты, CLI будущего этапа)."""
    return parse_workbook(
        Path(path), references=references, expected_dataset_type=expected_dataset_type
    )


def issues_by_code(result: ParseResult) -> Mapping[str, int]:
    """Сводка отчёта: код ошибки → количество."""
    counts: dict[str, int] = {}
    for issue in result.validation:
        counts[issue.code] = counts.get(issue.code, 0) + 1
    return counts
