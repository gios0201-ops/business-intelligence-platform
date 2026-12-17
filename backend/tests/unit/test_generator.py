# Modified for the Nova BI demo edition. See NOTICE.
"""Генерация шаблонов: состав листов, скрытые справочники, `_META`, отсутствие формул."""

from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.models.imports import DATASET_TYPES
from app.services.imports.references import ReferenceData
from app.services.imports.templates import generator, spec
from tests.unit.conftest import GENERATED_AT


def _workbook(dataset_type: str, references: ReferenceData):
    payload = generator.render_template(dataset_type, references, generated_at=GENERATED_AT)
    return load_workbook(BytesIO(payload))


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_header_matches_specification(dataset_type: str, references: ReferenceData) -> None:
    template = spec.get_template(dataset_type)
    workbook = _workbook(dataset_type, references)
    sheet = workbook[template.sheet_title]
    # Генерируется текущая версия: её состав колонок и должен быть в заголовке (D145).
    columns = template.current_columns
    titles = [cell.value for cell in sheet[1][: len(columns)]]
    assert tuple(titles) == tuple(column.title for column in columns)
    assert sheet.freeze_panes == "A2"
    assert sheet.sheet_state == "visible"


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_meta_sheet_is_hidden_and_complete(dataset_type: str, references: ReferenceData) -> None:
    template = spec.get_template(dataset_type)
    workbook = _workbook(dataset_type, references)
    meta_sheet = workbook[spec.META_SHEET]
    assert meta_sheet.sheet_state == "hidden"

    meta = {row[0].value: row[1].value for row in meta_sheet.iter_rows(min_row=2, max_col=2)}
    assert meta[spec.META_KEY_TEMPLATE_VERSION] == template.version
    assert meta[spec.META_KEY_DATASET_TYPE] == dataset_type
    assert meta[spec.META_KEY_UNIT] == template.unit
    assert meta[spec.META_KEY_GENERATED_AT] == GENERATED_AT.isoformat()


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_reference_sheets_are_hidden_and_filled(
    dataset_type: str, references: ReferenceData
) -> None:
    template = spec.get_template(dataset_type)
    workbook = _workbook(dataset_type, references)
    for kind in template.reference_kinds:
        sheet = workbook[spec.reference_sheet_name(kind)]
        assert sheet.sheet_state == "hidden"
        names = [row[1].value for row in sheet.iter_rows(min_row=2, max_col=2)]
        assert names == list(references.set_for(kind).display_names)
        # Неактивные записи в выпадающий список не попадают.
        assert all(name is not None for name in names)


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_generated_file_contains_no_formulas(dataset_type: str, references: ReferenceData) -> None:
    workbook = _workbook(dataset_type, references)
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f", f"{sheet.title}!{cell.coordinate}"


def test_reference_columns_get_dropdown(references: ReferenceData) -> None:
    """Источник списка — именованный диапазон: так список работает и в старых Excel."""
    workbook = _workbook("FIN_FACT", references)
    sheet = workbook[spec.FIN_FACT.sheet_title]
    formulas = {validation.formula1 for validation in sheet.data_validations.dataValidation}
    last_row = len(references.categories.active_items) + 1
    assert "BI_REF_CATEGORY" in formulas
    assert any(spec.SHIFT_PREVIOUS in formula for formula in formulas)
    defined = workbook.defined_names["BI_REF_CATEGORY"]
    assert defined.attr_text == f"'{spec.reference_sheet_name('category')}'!$B$2:$B${last_row}"


def test_period_column_gets_month_dropdown(references: ReferenceData) -> None:
    """Колонка «Период» получает список месяцев календаря в формате «мм.гггг»."""
    workbook = _workbook("HEADCOUNT_PLAN", references)
    sheet = workbook[spec.HEADCOUNT_PLAN.sheet_title]
    formulas = {validation.formula1 for validation in sheet.data_validations.dataValidation}
    assert "BI_REF_PERIOD" in formulas
    months = workbook["_REF_PERIOD"]
    labels = [row[1].value for row in months.iter_rows(min_row=2)]
    assert len(labels) == len(references.period_ids)
    assert all(label is not None and len(label) == 7 and label[2] == "." for label in labels)


def test_validated_columns_have_input_prompt(references: ReferenceData) -> None:
    """У проверяемых колонок есть подсказка Excel при выборе ячейки."""
    workbook = _workbook("HEADCOUNT_PLAN", references)
    sheet = workbook[spec.HEADCOUNT_PLAN.sheet_title]
    validations = list(sheet.data_validations.dataValidation)
    assert validations
    assert all(validation.showInputMessage and validation.prompt for validation in validations)


def test_number_formats_are_applied_to_data_rows(references: ReferenceData) -> None:
    workbook = _workbook("FIN_FACT", references)
    sheet = workbook[spec.FIN_FACT.sheet_title]
    assert sheet.cell(row=2, column=1).number_format == "DD.MM.YYYY"
    amount_column = spec.FIN_FACT.column_titles.index("Сумма, млн ₽") + 1
    assert sheet.cell(row=2, column=amount_column).number_format == "#,##0.00"
    assert sheet.cell(row=generator.DATA_ROWS + 1, column=amount_column).number_format == "#,##0.00"


def test_file_name_includes_dataset_and_version() -> None:
    assert generator.template_file_name("FIN_FACT") == "nova_bi_fin_fact_v2.xlsx"
    assert generator.template_file_name("FIN_PLAN") == "nova_bi_fin_plan_v1.xlsx"
