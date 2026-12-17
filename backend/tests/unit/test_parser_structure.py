"""Разбор файла: формат, `_META`, структура листа и защита от подмены шаблона."""

import time
import zipfile
from datetime import date
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from app.services.imports import errors
from app.services.imports.references import ReferenceData
from app.services.imports.templates import reader, spec
from app.services.imports.templates.parser import parse_workbook
from tests.unit.conftest import NAME_ADVANCE, MakeWorkbook, add_zip_entry

VALID_FACT_ROW = {
    "operation_date": date(2026, 3, 15),
    "category": NAME_ADVANCE,
    "amount": 1.5,
    "shift": spec.SHIFT_CURRENT,
}


def codes(result) -> set[str]:
    return result.validation.codes()


def test_plain_file_is_rejected(references: ReferenceData) -> None:
    result = parse_workbook(b"not a workbook", references=references)
    assert codes(result) == {errors.FILE_NOT_XLSX}
    assert not result.is_valid


def test_zip_without_workbook_is_rejected(references: ReferenceData) -> None:
    result = parse_workbook(
        add_zip_entry(BytesIO().getvalue() or _empty_zip(), "readme.txt", b"hello"),
        references=references,
    )
    assert codes(result) == {errors.FILE_UNREADABLE}


def _empty_zip() -> bytes:
    import zipfile

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w"):
        pass
    return buffer.getvalue()


def test_workbook_with_macros_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = add_zip_entry(
        make_workbook("FIN_FACT", [VALID_FACT_ROW]), "xl/vbaProject.bin", b"\x00"
    )
    result = parse_workbook(payload, references=references)
    assert codes(result) == {errors.MACRO_NOT_ALLOWED}


def test_missing_meta_sheet_is_rejected(references: ReferenceData) -> None:
    workbook = Workbook()
    workbook.active.title = spec.FIN_FACT.sheet_title
    buffer = BytesIO()
    workbook.save(buffer)
    result = parse_workbook(buffer.getvalue(), references=references)
    assert codes(result) == {errors.MISSING_META}


def test_damaged_meta_is_rejected(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    def drop_unit(workbook) -> None:
        sheet = workbook[spec.META_SHEET]
        for row in sheet.iter_rows(min_col=1, max_col=1):
            if row[0].value == spec.META_KEY_UNIT:
                row[0].value = None

    payload = make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=drop_unit)
    result = parse_workbook(payload, references=references)
    assert codes(result) == {errors.INVALID_META}


def _set_meta(workbook, key: str, value) -> None:
    sheet = workbook[spec.META_SHEET]
    for row in sheet.iter_rows(min_col=1, max_col=2):
        if row[0].value == key:
            row[1].value = value


def test_unknown_dataset_type_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = make_workbook(
        "FIN_FACT",
        [VALID_FACT_ROW],
        mutate=lambda wb: _set_meta(wb, spec.META_KEY_DATASET_TYPE, "SOMETHING_ELSE"),
    )
    result = parse_workbook(payload, references=references)
    assert codes(result) == {errors.UNKNOWN_DATASET_TYPE}
    assert result.dataset_type is None


def test_unsupported_template_version_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = make_workbook(
        "FIN_FACT",
        [VALID_FACT_ROW],
        mutate=lambda wb: _set_meta(wb, spec.META_KEY_TEMPLATE_VERSION, 3),
    )
    result = parse_workbook(payload, references=references)
    assert codes(result) == {errors.INVALID_TEMPLATE_VERSION}


def test_previous_fin_fact_version_is_still_accepted(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Файл версии 1 колонки «Группа» не содержит и грузится как раньше (D142)."""

    def to_version_one(workbook: Any) -> None:
        sheet = workbook[spec.FIN_FACT.sheet_title]
        sheet.delete_cols(spec.FIN_FACT.column_titles.index("Группа") + 1)
        _set_meta(workbook, spec.META_KEY_TEMPLATE_VERSION, 1)

    payload = make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=to_version_one)
    result = parse_workbook(payload, references=references)

    assert result.is_valid, codes(result)
    assert result.template_version == 1
    assert result.rows_valid == 1


def test_unit_mismatch_is_rejected(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    payload = make_workbook(
        "FIN_FACT",
        [VALID_FACT_ROW],
        mutate=lambda wb: _set_meta(wb, spec.META_KEY_UNIT, "RUB"),
    )
    result = parse_workbook(payload, references=references)
    assert codes(result) == {errors.INVALID_UNIT}


def test_dataset_type_comes_from_meta_not_from_expectation(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = make_workbook("FIN_FACT", [VALID_FACT_ROW])
    result = parse_workbook(payload, references=references, expected_dataset_type="HEADCOUNT_FACT")
    assert codes(result) == {errors.DATASET_TYPE_MISMATCH}
    assert result.dataset_type == "FIN_FACT"


def test_renamed_sheet_is_rejected(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    def rename(workbook) -> None:
        workbook[spec.FIN_FACT.sheet_title].title = "Данные"

    result = parse_workbook(
        make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=rename), references=references
    )
    assert codes(result) == {errors.MISSING_SHEET}


def test_missing_required_column_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    def drop_header(workbook) -> None:
        workbook[spec.FIN_FACT.sheet_title].cell(row=1, column=2).value = None

    result = parse_workbook(
        make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=drop_header), references=references
    )
    assert errors.MISSING_COLUMN in codes(result)
    assert result.records == []


def test_unknown_column_is_reported(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    def add_header(workbook) -> None:
        sheet = workbook[spec.FIN_FACT.sheet_title]
        sheet.cell(row=1, column=len(spec.FIN_FACT.columns) + 1).value = "Мой комментарий"

    result = parse_workbook(
        make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=add_header), references=references
    )
    assert errors.UNKNOWN_COLUMN in codes(result)


def test_duplicate_column_is_reported(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    def duplicate_header(workbook) -> None:
        sheet = workbook[spec.FIN_FACT.sheet_title]
        sheet.cell(row=1, column=len(spec.FIN_FACT.columns) + 1).value = "Категория"

    result = parse_workbook(
        make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=duplicate_header),
        references=references,
    )
    assert errors.DUPLICATE_COLUMN in codes(result)


def test_file_without_data_rows_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse_workbook(make_workbook("FIN_FACT"), references=references)
    assert codes(result) == {errors.EMPTY_DATA}
    assert result.rows_total == 0


def test_empty_rows_between_data_are_skipped(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = make_workbook("FIN_FACT", [VALID_FACT_ROW])
    workbook = load_workbook(BytesIO(payload))
    sheet = workbook[spec.FIN_FACT.sheet_title]
    # Копируется уже заполненная строка: состав колонок задаёт шаблон, а не тест.
    for index in range(1, len(spec.FIN_FACT.columns) + 1):
        sheet.cell(row=5, column=index, value=sheet.cell(row=2, column=index).value)
    buffer = BytesIO()
    workbook.save(buffer)

    result = parse_workbook(buffer.getvalue(), references=references)
    assert result.rows_total == 2
    assert result.rows_ignored_empty >= 2
    assert result.rows_valid == 2


@pytest.mark.parametrize("dataset_type", sorted(spec.TEMPLATES))
def test_generated_template_is_recognised(
    dataset_type: str, make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Пустой сгенерированный шаблон распознаётся: единственная претензия — нет строк."""
    result = parse_workbook(
        make_workbook(dataset_type),
        references=references,
        expected_dataset_type=dataset_type,
        # Лимитам год загрузки задаёт пользователь (D145); остальные наборы его игнорируют.
        upload_year=2026,
    )
    assert result.dataset_type == dataset_type
    assert result.template_version == spec.get_template(dataset_type).version
    assert codes(result) == {errors.EMPTY_DATA}


# --- устойчивость приёма файла ------------------------------------------------


def _replace_zip_entry(payload: bytes, name: str, content: bytes) -> bytes:
    """Заменяет содержимое элемента архива, сохраняя остальные."""
    target = BytesIO()
    with (
        zipfile.ZipFile(BytesIO(payload)) as source,
        zipfile.ZipFile(target, "w") as destination,
    ):
        for item in source.infolist():
            data = content if item.filename == name else source.read(item.filename)
            destination.writestr(item.filename, data)
    return target.getvalue()


def test_truncated_workbook_xml_is_a_file_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Корректный ZIP с обрезанным XML внутри — понятный отказ, а не ошибка сервера."""
    payload = _replace_zip_entry(
        make_workbook("FIN_FACT", [VALID_FACT_ROW]),
        "xl/workbook.xml",
        b'<?xml version="1.0"?><workbook><sheets><sheet name="',
    )
    result = parse_workbook(payload, references=references)
    assert codes(result) == {errors.FILE_UNREADABLE}
    assert not result.is_valid


def test_unreadable_file_message_has_no_internal_details(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Пользователю — что делать с файлом, а не имя класса исключения."""
    payload = _replace_zip_entry(
        make_workbook("FIN_FACT", [VALID_FACT_ROW]), "xl/workbook.xml", b"<workbook"
    )
    message = parse_workbook(payload, references=references).validation.issues[0].message
    assert "ParseError" not in message
    assert "Traceback" not in message
    assert "пересохраните" in message


def test_far_cell_stops_parsing_with_a_row_limit_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Вторая линия защиты: разбор напрямую, без `safety.check_file`, тоже ограничен.

    Лист не обходится до последней строки Excel — иначе openpyxl достроил бы миллионы
    пустых ячеек. Содержимое ниже границы не игнорируется: файл отклоняется.
    """

    def mutate(workbook: object) -> None:
        workbook[spec.FIN_FACT.sheet_title].cell(row=1_048_576, column=1, value=" ")  # type: ignore[index]

    payload = make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=mutate)
    started = time.monotonic()
    result = parse_workbook(payload, references=references, max_rows=50_000)
    assert time.monotonic() - started < 5.0
    assert codes(result) == {errors.TOO_MANY_ROWS}
    assert result.records == []


def test_generated_template_with_data_parses_within_the_row_limit(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Обычный шаблон не задет границей: генератор заранее размечает DATA_ROWS строк."""
    payload = make_workbook("FIN_FACT", [VALID_FACT_ROW])
    result = parse_workbook(payload, references=references, max_rows=50_000)
    assert result.is_valid, result.validation.errors
    assert result.rows_valid == 1


def test_meta_sheet_longer_than_contract_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """`_META` — служебный лист фиксированного размера; длинный лист не обходится целиком."""

    def mutate(workbook: object) -> None:
        workbook[spec.META_SHEET].cell(row=reader.META_MAX_ROW + 1, column=1, value="x")  # type: ignore[index]

    result = parse_workbook(
        make_workbook("FIN_FACT", [VALID_FACT_ROW], mutate=mutate), references=references
    )
    assert codes(result) == {errors.INVALID_META}
