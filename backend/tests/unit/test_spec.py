"""Спецификации шаблонов и коды ошибок: согласованность со схемой БД."""

import re

import pytest

from app.models.finance import SITE_SOURCES
from app.models.headcount import HEADCOUNT_MEASURES
from app.models.imports import AMOUNT_UNITS, DATASET_TYPES, ERROR_SEVERITIES
from app.services.imports import errors
from app.services.imports.templates import records, spec
from app.services.imports.validation import SEVERITIES

# Технические идентификаторы не должны появляться в пользовательских колонках.
FORBIDDEN_TITLES = ("category_id", "group_id", "site_id", "personnel_group_id", "limit_article_id")
CODE_FORMAT = re.compile(r"^[A-Z][A-Z0-9_]*$")


def test_every_dataset_type_has_template() -> None:
    assert set(spec.TEMPLATES) == set(DATASET_TYPES)
    assert len(spec.TEMPLATES) == 7


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_template_is_well_formed(dataset_type: str) -> None:
    template = spec.get_template(dataset_type)
    titles = template.column_titles

    assert len(set(titles)) == len(titles), "заголовки колонок должны быть уникальны"
    assert len(template.sheet_title) <= 31, "Excel ограничивает имя листа 31 символом"
    assert not set(template.sheet_title) & set(r":\/?*[]")
    assert template.unit in spec.TEMPLATE_UNITS
    assert template.duplicate_key, "ключ дубликата обязателен"
    assert template.duplicate_severity in (spec.SEVERITY_ERROR, spec.SEVERITY_WARNING)
    assert template.required_columns, "в шаблоне должна быть хотя бы одна обязательная колонка"


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_user_columns_never_expose_database_ids(dataset_type: str) -> None:
    template = spec.get_template(dataset_type)
    for column in template.columns:
        lowered = column.title.lower()
        assert not any(forbidden in lowered for forbidden in FORBIDDEN_TITLES)
        assert "id" != column.key
        # Отчётный период пользователь не вводит: он выводится из даты и сдвига.
        if dataset_type == "FIN_FACT":
            assert "период" not in lowered


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_unknown_dataset_type_raises(dataset_type: str) -> None:
    assert spec.get_template(dataset_type).dataset_type == dataset_type
    with pytest.raises(spec.UnknownDatasetTypeError):
        spec.get_template(f"{dataset_type}_NOPE")


def test_money_templates_use_mln_rub_and_headcount_uses_count() -> None:
    for dataset_type, template in spec.TEMPLATES.items():
        has_money = any(column.kind == spec.KIND_MONEY for column in template.columns)
        if dataset_type.startswith("HEADCOUNT"):
            assert template.unit == spec.UNIT_COUNT
            assert not has_money
        else:
            assert template.unit == spec.UNIT_MLN_RUB
            assert has_money


def test_units_match_database() -> None:
    # После миграции 0008 обе единицы шаблонов допустимы в import_batch.unit (D27).
    assert spec.UNIT_MLN_RUB in AMOUNT_UNITS
    assert spec.UNIT_COUNT in AMOUNT_UNITS


def test_headcount_measures_match_model() -> None:
    assert set(spec.HEADCOUNT_MEASURES.values()) == set(HEADCOUNT_MEASURES)
    assert set(spec.HEADCOUNT_MEASURES) == {"HEADCOUNT_PLAN", "HEADCOUNT_FACT"}


def test_site_sources_match_model() -> None:
    assert records.SITE_SOURCE_EXPLICIT in SITE_SOURCES
    assert records.SITE_SOURCE_CATEGORY_DEFAULT in SITE_SOURCES


def test_severities_match_import_error_model() -> None:
    assert set(SEVERITIES) == set(ERROR_SEVERITIES)


def test_error_codes_are_stable_identifiers() -> None:
    assert errors.ALL_ERROR_CODES
    for code in errors.ALL_ERROR_CODES:
        assert CODE_FORMAT.match(code), code
        # Колонка import_error.error_code — varchar(64).
        assert len(code) <= 64


def test_shift_labels_map_to_expected_offsets() -> None:
    assert spec.SHIFT_VALUES[spec.SHIFT_PREVIOUS] == -1
    assert spec.SHIFT_VALUES[spec.SHIFT_CURRENT] == 0
    assert spec.SHIFT_VALUES[spec.SHIFT_NEXT] == 1
