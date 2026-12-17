# Modified for the Nova BI demo edition. See NOTICE.
"""Шаблон `LIMITS_INPUT` версии 2: статьи и лимиты ГГЭ групп в одном файле (D115, D117).

Версия 2 остаётся поддерживаемой и после появления версии 3 (D145): файлы, которые
пользователи получили раньше, обязаны грузиться. Поэтому здесь файлы собираются явно
версии 2 — с колонкой «Дата актуальности».
"""

from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from openpyxl import load_workbook

from app.services.imports import errors
from app.services.imports.references import ReferenceData
from app.services.imports.templates import generator, spec
from app.services.imports.templates.parser import ParseResult, parse_workbook
from app.services.imports.templates.records import GgeLimitInputRecord, LimitInputRecord
from app.services.imports.validation import SEVERITY_ERROR, SEVERITY_WARNING
from tests.unit.conftest import (
    ARTICLE_MATERIALS,
    ARTICLE_SALARY,
    GENERATED_AT,
    GGE_DIRECT_LABOR,
    GGE_MATERIALS,
    NAME_ARTICLE_MATERIALS,
    NAME_ARTICLE_NO_GGE,
    NAME_ARTICLE_SALARY,
    NAME_ARTICLE_UNCONFIRMED,
    NAME_ARTICLE_UNMAPPED,
    NAME_GGE_DIRECT_LABOR,
    NAME_GGE_INACTIVE,
    NAME_GGE_MATERIALS,
    MakeWorkbook,
)

AS_OF = date(2026, 9, 21)
GGE = spec.GGE_SHEET_KEY


def article(name: str = NAME_ARTICLE_SALARY, **values: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "as_of_date": AS_OF,
        "article": name,
        "budget": 10,
        "historical_actual": 3,
        "historical_actual_as_of": date(2026, 1, 1),
    }
    row.update(values)
    return row


def gge(name: str = NAME_GGE_DIRECT_LABOR, limit: Any = 12, **values: Any) -> dict[str, Any]:
    return {"gge_group": name, "gge_current_limit": limit, **values}


def parse(make_workbook: MakeWorkbook, references: ReferenceData, rows, gge_rows=(), **kwargs):
    kwargs.setdefault("version", 2)
    return parse_workbook(
        make_workbook("LIMITS_INPUT", rows, sheets={GGE: gge_rows}, **kwargs),
        references=references,
        expected_dataset_type="LIMITS_INPUT",
    )


def issues(result: ParseResult, code: str) -> list[Any]:
    return [issue for issue in result.validation if issue.code == code]


def test_template_v2_has_articles_and_gge_sheets(references: ReferenceData) -> None:
    template = spec.get_template("LIMITS_INPUT")
    workbook = load_workbook(
        BytesIO(
            generator.render_template(
                "LIMITS_INPUT", references, generated_at=GENERATED_AT, version=2
            )
        )
    )

    assert template.supported_versions == (2, 3)
    assert workbook.sheetnames[:2] == ["Лимиты", "Лимиты ГГЭ"]
    assert [cell.value for cell in workbook["Лимиты"][1]] == [
        column.title for column in template.columns_for(2)
    ]
    assert [cell.value for cell in workbook["Лимиты ГГЭ"][1]] == list(
        template.extra_sheets[0].column_titles
    )
    # Выпадающий список групп ГГЭ — из справочника, неактивная группа в него не попадает.
    reference = workbook[spec.reference_sheet_name("gge_group")]
    assert [row[1].value for row in reference.iter_rows(min_row=2)] == [
        NAME_GGE_DIRECT_LABOR,
        NAME_GGE_MATERIALS,
    ]
    meta = {row[0].value: row[1].value for row in workbook[spec.META_SHEET].iter_rows(min_row=2)}
    assert meta[spec.META_KEY_TEMPLATE_VERSION] == 2
    # Скачивается всегда текущая версия: прежнюю пользователь получить уже не может.
    assert generator.template_file_name("LIMITS_INPUT") == "nova_bi_limits_input_v3.xlsx"
    # Версия — свойство набора: у FIN_FACT она своя (2 с колонкой «Группа», D142).
    assert generator.template_file_name("FIN_FACT") == "nova_bi_fin_fact_v2.xlsx"
    assert generator.template_file_name("FIN_PLAN") == "nova_bi_fin_plan_v1.xlsx"


def test_valid_file_gives_article_and_gge_records(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(
        make_workbook,
        references,
        [article(), article(NAME_ARTICLE_MATERIALS, budget=20, historical_actual=5)],
        [
            gge(limit=Decimal("1234.567891")),
            gge(
                NAME_GGE_MATERIALS,
                Decimal("2345.678912"),
                adjustment=Decimal("345.678"),
                adjustment_note="синтетическая корректировка лимита ГГЭ",
            ),
        ],
    )

    assert result.is_valid, result.validation.errors
    assert result.template_version == 2
    assert result.rows_total == result.rows_valid == 4
    salary, materials, labor_limit, materials_limit = result.records
    assert isinstance(salary, LimitInputRecord) and salary.limit_article_id == ARTICLE_SALARY
    assert materials.limit_article_id == ARTICLE_MATERIALS
    assert salary.as_of_date == AS_OF and salary.gge_current_limit_rub is None
    assert isinstance(labor_limit, GgeLimitInputRecord)
    assert labor_limit.gge_group_id == GGE_DIRECT_LABOR
    assert labor_limit.gge_current_limit_rub == Decimal("1234567891.00")
    assert labor_limit.adjustment_rub is None and labor_limit.adjustment_note is None
    # Корректировка — данные источника: сумма и комментарий сохраняются как есть.
    assert materials_limit.gge_group_id == GGE_MATERIALS
    assert materials_limit.gge_current_limit_rub == Decimal("2345678912.00")
    assert materials_limit.adjustment_rub == Decimal("345678000.00")
    assert materials_limit.adjustment_note == "синтетическая корректировка лимита ГГЭ"
    assert {issue.code for issue in result.validation.warnings} == {
        errors.GGE_ADJUSTMENT,
        # Файл прежней версии принят, но о «Дате актуальности» сказано прямо (D145).
        errors.LIMITS_AS_OF_DATE_DEPRECATED,
    }


def test_rows_are_found_by_header_not_by_fixed_row_numbers(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Строки ниже и с пропусками разбираются: номера строк нигде не зашиты."""
    result = parse(
        make_workbook,
        references,
        [article(), {}, {}, article(NAME_ARTICLE_MATERIALS)],
        [gge(), gge(NAME_GGE_MATERIALS, 5)],
        start_row=7,
    )
    assert result.is_valid, result.validation.errors
    assert [record.row_no for record in result.records] == [7, 10, 2, 3]
    # Пустые строки над первой строкой данных (2–6) и между строками (8–9).
    assert result.rows_ignored_empty == 7


def test_missing_gge_sheet_is_error(make_workbook: MakeWorkbook, references: ReferenceData) -> None:
    def drop_gge_sheet(workbook: Any) -> None:
        del workbook["Лимиты ГГЭ"]

    result = parse(make_workbook, references, [article()], mutate=drop_gge_sheet)
    assert errors.MISSING_SHEET in result.validation.codes()
    assert not result.is_valid


def test_changed_gge_sheet_structure_is_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    def rename_column(workbook: Any) -> None:
        workbook["Лимиты ГГЭ"].cell(row=1, column=2, value="Лимит ГГЭ")

    result = parse(make_workbook, references, [article()], [gge()], mutate=rename_column)
    assert {errors.MISSING_COLUMN, errors.UNKNOWN_COLUMN} <= result.validation.codes()
    assert not result.is_valid


def test_template_version_1_is_rejected(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    def downgrade_meta(workbook: Any) -> None:
        for row in workbook[spec.META_SHEET].iter_rows(min_row=2):
            if row[0].value == spec.META_KEY_TEMPLATE_VERSION:
                row[1].value = 1

    result = parse(make_workbook, references, [article()], [gge()], mutate=downgrade_meta)
    assert result.validation.codes() == {errors.INVALID_TEMPLATE_VERSION}
    assert "версии 3" in result.validation.errors[0].message


def test_duplicate_article_and_duplicate_gge_group_are_errors(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(make_workbook, references, [article(), article()], [gge(), gge(limit=13)])
    duplicates = issues(result, errors.DUPLICATE_ROW)
    assert {(issue.sheet, issue.row, issue.severity) for issue in duplicates} == {
        ("Лимиты", 3, SEVERITY_ERROR),
        ("Лимиты ГГЭ", 3, SEVERITY_ERROR),
    }
    assert not result.is_valid


@pytest.mark.parametrize(
    ("rows", "gge_rows", "code"),
    [
        ([article("Неизвестная статья")], [gge()], errors.UNKNOWN_LIMIT_ARTICLE),
        ([article()], [gge("Неизвестная группа")], errors.UNKNOWN_GGE_GROUP),
        ([article()], [gge(NAME_GGE_INACTIVE)], errors.INACTIVE_GGE_GROUP),
        ([article(as_of_date=None)], [gge()], errors.PARTIAL_ROW),
        ([article(as_of_date="31.02.2026")], [gge()], errors.INVALID_DATE),
        ([article(historical_actual_as_of="завтра")], [gge()], errors.INVALID_DATE),
        (
            [article(historical_actual_as_of=date(2026, 9, 22))],
            [gge()],
            errors.INVALID_HISTORICAL_DATE,
        ),
        ([article(budget=-1)], [gge()], errors.INVALID_BUDGET),
        ([article(budget="много")], [gge()], errors.INVALID_DECIMAL),
        ([article(historical_actual="много")], [gge()], errors.INVALID_DECIMAL),
        ([article()], [gge(limit=0)], errors.INVALID_GGE_LIMIT),
        ([article()], [gge(limit=-5)], errors.INVALID_GGE_LIMIT),
        ([article()], [gge(limit=None)], errors.PARTIAL_ROW),
        ([article(NAME_ARTICLE_UNMAPPED)], [], errors.LIMIT_MAPPING_MISSING),
        ([article(NAME_ARTICLE_UNCONFIRMED)], [gge()], errors.LIMIT_MAPPING_UNCONFIRMED),
        ([article(as_of_date=date(2025, 12, 31))], [gge()], errors.LIMIT_MAPPING_MISSING),
    ],
)
def test_invalid_values_are_errors(
    make_workbook: MakeWorkbook,
    references: ReferenceData,
    rows: list[dict[str, Any]],
    gge_rows: list[dict[str, Any]],
    code: str,
) -> None:
    result = parse(make_workbook, references, rows, gge_rows)
    assert code in {issue.code for issue in result.validation.errors}
    assert not result.is_valid


def test_mixed_as_of_dates_are_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [article(), article(NAME_ARTICLE_MATERIALS, as_of_date=date(2026, 9, 1))]
    result = parse(make_workbook, references, rows, [gge(), gge(NAME_GGE_MATERIALS, 5)])
    assert errors.MIXED_AS_OF_DATE in result.validation.codes()
    assert not result.is_valid


def test_today_formula_is_not_a_business_date(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Дата актуальности вводится значением: `=TODAY()` из книги-источника не принимается."""

    def put_formula(workbook: Any) -> None:
        workbook["Лимиты"].cell(row=2, column=1, value="=TODAY()")

    result = parse(make_workbook, references, [article()], [gge()], mutate=put_formula)
    assert errors.FORMULA_NOT_ALLOWED in result.validation.codes()
    assert not result.is_valid


def test_missing_values_stay_null_and_warn(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    rows = [
        article(budget=None, historical_actual=None, historical_actual_as_of=None),
        article(NAME_ARTICLE_MATERIALS, budget=0, historical_actual=0),
    ]
    result = parse(make_workbook, references, rows, [gge(), gge(NAME_GGE_MATERIALS, 5)])

    assert result.is_valid, result.validation.errors
    empty, zero = result.records[:2]
    assert (empty.budget_rub, empty.historical_actual_rub) == (None, None)
    # Явный ноль остаётся нулём: NULL ≠ 0.
    assert (zero.budget_rub, zero.historical_actual_rub) == (Decimal("0.00"), Decimal("0.00"))
    assert {(issue.code, issue.row) for issue in result.validation.warnings} == {
        (errors.BUDGET_MISSING, 2),
        (errors.HISTORICAL_ACTUAL_MISSING, 2),
        (errors.LIMITS_AS_OF_DATE_DEPRECATED, None),
    }


def test_note_and_adjustment_without_comment_are_warnings(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(
        make_workbook,
        references,
        [article(note="по данным бюджета"), article(NAME_ARTICLE_MATERIALS)],
        [gge(), gge(NAME_GGE_MATERIALS, 5, adjustment=1)],
    )
    assert result.is_valid, result.validation.errors
    assert {issue.code for issue in result.validation.warnings} == {
        errors.LIMIT_NOTE_PRESENT,
        errors.GGE_ADJUSTMENT,
        errors.GGE_ADJUSTMENT_NOTE_MISSING,
        errors.LIMITS_AS_OF_DATE_DEPRECATED,
    }
    assert all(issue.severity == SEVERITY_WARNING for issue in result.validation)


def test_zero_adjustment_is_kept_without_warning(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(make_workbook, references, [article()], [gge(adjustment=0)])
    assert result.is_valid, result.validation.errors
    assert result.records[1].adjustment_rub == Decimal("0.00")
    assert {issue.code for issue in result.validation.warnings} == {
        errors.LIMITS_AS_OF_DATE_DEPRECATED
    }


def test_incomplete_gge_coverage_is_warning(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    """Статья группы без лимита ГГЭ и лимит без статей группы не блокируют загрузку."""
    result = parse(
        make_workbook,
        references,
        [article(), article(NAME_ARTICLE_NO_GGE)],
        [gge(NAME_GGE_MATERIALS, 5)],
    )
    assert result.is_valid, result.validation.errors
    codes = {issue.code: issue for issue in result.validation.warnings}
    assert NAME_GGE_DIRECT_LABOR in codes[errors.GGE_LIMIT_MISSING].message
    assert codes[errors.GGE_GROUP_WITHOUT_ARTICLES].row == 2


def test_empty_gge_sheet_is_allowed_with_warnings(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(make_workbook, references, [article(NAME_ARTICLE_NO_GGE)])
    assert result.is_valid, result.validation.errors
    assert {issue.code for issue in result.validation.warnings} == {
        errors.LIMITS_AS_OF_DATE_DEPRECATED
    }
    assert len(result.records) == 1


def test_empty_articles_sheet_is_error(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    result = parse(make_workbook, references, [], [gge()])
    assert errors.EMPTY_DATA in result.validation.codes()
    assert not result.is_valid


def test_row_limit_counts_both_sheets(
    make_workbook: MakeWorkbook, references: ReferenceData
) -> None:
    payload = make_workbook(
        "LIMITS_INPUT",
        [article(), article(NAME_ARTICLE_MATERIALS)],
        sheets={GGE: [gge(), gge(NAME_GGE_MATERIALS, 5)]},
        version=2,
    )
    result = parse_workbook(payload, references=references, max_rows=3)
    assert errors.TOO_MANY_ROWS in result.validation.codes()
    assert result.rows_total == 3
