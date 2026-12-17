"""Колонка «Группа» в FIN_FACT: совместимость со старым файлом и проверки строки (D142).

Справочник категорий остаётся источником истины: файл группу подтверждает, а не назначает.
Отрицательный расход — предупреждение: знак меняет экономист в Excel, импорт его не трогает.
"""

from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import Engine, text

from app.services.imports import errors
from app.services.imports.application.import_service import ImportService
from app.services.imports.templates import generator, spec
from app.services.imports.validation import SEVERITY_ERROR, SEVERITY_WARNING
from tests.integration.imports_helpers import (
    CATEGORY_FUEL,
    CATEGORY_SALARY,
    GROUP_INCOME,
    GROUP_PAYROLL,
    build_workbook,
    count_rows,
    fact_row,
    references_of,
)

YEAR = 2026
GROUP_PROJECT = "Проект"


def workbook(engine: Engine, rows: list[dict[str, Any]]) -> bytes:
    return build_workbook("FIN_FACT", references_of(engine), rows)


def legacy_workbook(engine: Engine, rows: list[dict[str, Any]]) -> bytes:
    """Файл версии 1: колонки «Группа» нет вовсе, версия в `_META` — прежняя."""
    payload = workbook(engine, rows)
    book = load_workbook(BytesIO(payload))
    sheet = book[spec.FIN_FACT.sheet_title]
    group_index = spec.FIN_FACT.column_titles.index("Группа") + 1
    sheet.delete_cols(group_index)
    meta = book[spec.META_SHEET]
    for row in meta.iter_rows(min_row=2, max_col=2):
        if row[0].value == spec.META_KEY_TEMPLATE_VERSION:
            row[1].value = 1
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def upload(
    service: ImportService, tmp_path: Path, payload: bytes, *, name: str, apply: bool = False
):
    path = tmp_path / name
    path.write_bytes(payload)
    return service.import_file(path, expected_dataset_type="FIN_FACT", apply=apply)


def issues(outcome: Any, code: str) -> list[Any]:
    return [issue for issue in outcome.validation.issues if issue.code == code]


def codes(outcome: Any) -> set[str]:
    return {issue.code for issue in outcome.validation.issues}


# --- совместимость версий -----------------------------------------------------------------


def test_legacy_file_without_group_column_still_loads(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = legacy_workbook(clean_db, [fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5)])

    outcome = upload(import_service, tmp_path, payload, name="legacy.xlsx", apply=True)

    assert outcome.validation.errors == []
    assert outcome.rows["valid"] == 1
    assert count_rows(clean_db, "fact_finance") == 1


def test_new_file_with_matching_group_loads(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db, [fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5, group=GROUP_PROJECT)]
    )

    outcome = upload(import_service, tmp_path, payload, name="v2.xlsx", apply=True)

    assert outcome.validation.errors == []
    assert count_rows(clean_db, "fact_finance") == 1


def test_group_value_is_normalized_like_other_references(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Пробелы и регистр не мешают: нормализация та же, что у остальных справочников."""
    payload = workbook(
        clean_db,
        [fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5, group=f"  {GROUP_PROJECT.upper()} ")],
    )

    outcome = upload(import_service, tmp_path, payload, name="spaces.xlsx", apply=True)

    assert outcome.validation.errors == []
    assert count_rows(clean_db, "fact_finance") == 1


# --- проверки строки ----------------------------------------------------------------------


def test_blank_group_in_new_template_is_rejected(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db,
        [
            fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5, group=None),
            fact_row(date(YEAR, 1, 11), CATEGORY_FUEL, 6, group=GROUP_PROJECT),
        ],
    )

    outcome = upload(import_service, tmp_path, payload, name="blank.xlsx", apply=False)

    partial = issues(outcome, errors.PARTIAL_ROW)
    assert partial, codes(outcome)
    assert partial[0].column == "Группа"
    # Отклоняется строка, а не файл: вторая строка с заполненной группой остаётся валидной.
    assert outcome.rows["valid"] == 1


def test_group_category_mismatch_blocks_the_row(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db,
        [
            fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5, group=GROUP_PAYROLL),
            fact_row(date(YEAR, 1, 11), CATEGORY_SALARY, 3, group=GROUP_PAYROLL),
        ],
    )

    outcome = upload(import_service, tmp_path, payload, name="mismatch.xlsx", apply=False)

    mismatch = issues(outcome, errors.CATEGORY_GROUP_MISMATCH)
    assert len(mismatch) == 1, codes(outcome)
    assert mismatch[0].severity == SEVERITY_ERROR
    # Сообщение называет и указанную группу, и категорию, и ожидаемую группу.
    assert GROUP_PAYROLL in mismatch[0].message
    assert CATEGORY_FUEL in mismatch[0].message
    assert GROUP_PROJECT in mismatch[0].message
    assert mismatch[0].column == "Группа"
    # Вторая строка корректна и остаётся валидной: отклоняется строка, а не файл.
    assert outcome.rows["valid"] == 1
    assert count_rows(clean_db, "fact_finance") == 0


def test_unknown_category_does_not_produce_group_errors(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db,
        [
            {
                **fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5),
                "category": "Такой категории нет",
                "group": GROUP_PROJECT,
            },
            fact_row(date(YEAR, 1, 11), CATEGORY_FUEL, 6, group=GROUP_PROJECT),
        ],
    )

    outcome = upload(import_service, tmp_path, payload, name="unknown-category.xlsx", apply=False)

    assert errors.UNKNOWN_CATEGORY in codes(outcome)
    assert errors.CATEGORY_GROUP_MISMATCH not in codes(outcome)
    assert outcome.rows["valid"] == 1


def test_unknown_group_is_named_as_such(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db,
        [
            fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 5, group="Такой группы нет"),
            fact_row(date(YEAR, 1, 11), CATEGORY_FUEL, 6, group=GROUP_PROJECT),
        ],
    )

    outcome = upload(import_service, tmp_path, payload, name="unknown-group.xlsx", apply=False)

    assert errors.UNKNOWN_GROUP in codes(outcome)
    assert outcome.rows["valid"] == 1


# --- знак суммы ---------------------------------------------------------------------------


def test_negative_expense_warns_but_applies(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db, [fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, -1.25, group=GROUP_PROJECT)]
    )

    outcome = upload(import_service, tmp_path, payload, name="negative.xlsx", apply=True)

    warning = issues(outcome, errors.NEGATIVE_EXPENSE_AMOUNT)
    assert len(warning) == 1, codes(outcome)
    assert warning[0].severity == SEVERITY_WARNING
    assert CATEGORY_FUEL in warning[0].message and GROUP_PROJECT in warning[0].message
    assert outcome.validation.errors == []
    # Сумма сохранена как есть: импорт знак не исправляет.
    assert count_rows(clean_db, "fact_finance") == 1
    with clean_db.connect() as connection:
        amount = connection.execute(text("SELECT amount_rub FROM fact_finance")).scalar_one()
    assert amount == -1_250_000


def test_negative_expense_in_legacy_file_warns_too(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Группа выводится из категории, поэтому предупреждение работает и без колонки."""
    payload = legacy_workbook(clean_db, [fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, -2)])

    outcome = upload(import_service, tmp_path, payload, name="legacy-negative.xlsx", apply=False)

    assert issues(outcome, errors.NEGATIVE_EXPENSE_AMOUNT), codes(outcome)


def test_positive_expense_has_no_sign_warning(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    payload = workbook(
        clean_db, [fact_row(date(YEAR, 1, 10), CATEGORY_FUEL, 7, group=GROUP_PROJECT)]
    )

    outcome = upload(import_service, tmp_path, payload, name="positive.xlsx", apply=False)

    assert errors.NEGATIVE_EXPENSE_AMOUNT not in codes(outcome)
    assert errors.NEGATIVE_AMOUNT not in codes(outcome)


def test_negative_income_keeps_the_general_warning(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Для доходов правило не менялось: общее предупреждение об отрицательной сумме."""
    payload = workbook(
        clean_db, [fact_row(date(YEAR, 1, 10), "Авансы_СМР", -4, group=GROUP_INCOME)]
    )

    outcome = upload(import_service, tmp_path, payload, name="negative-income.xlsx", apply=False)

    assert errors.NEGATIVE_AMOUNT in codes(outcome)
    assert errors.NEGATIVE_EXPENSE_AMOUNT not in codes(outcome)


# --- шаблон -------------------------------------------------------------------------------


def test_template_contains_group_column_and_dropdown(clean_db: Engine) -> None:
    payload = generator.render_template("FIN_FACT", references_of(clean_db))
    book = load_workbook(BytesIO(payload))
    sheet = book[spec.FIN_FACT.sheet_title]
    header = [cell.value for cell in next(sheet.iter_rows(max_row=1))]

    assert header[:3] == ["Дата операции", "Группа", "Категория"]
    assert spec.reference_sheet_name("group") in book.sheetnames
    # Выпадающий список группы размечен так же, как у остальных справочных колонок.
    ranges = [validation.sqref for validation in sheet.data_validations.dataValidation]
    assert any("B2" in str(item) for item in ranges), ranges
    meta = {
        row[0].value: row[1].value for row in book[spec.META_SHEET].iter_rows(min_row=2, max_col=2)
    }
    assert meta[spec.META_KEY_TEMPLATE_VERSION] == 2
