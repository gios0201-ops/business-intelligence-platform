# Modified for the Nova BI demo edition. See NOTICE.
"""Импорт против реальных справочников БД: чтение seed и отсутствие записи в БД."""

from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import Connection, text

from app.models.imports import DATASET_TYPES
from app.services.imports.references import KINDS, load_reference_data, normalize_name
from app.services.imports.templates import generator, spec
from app.services.imports.templates.parser import parse_workbook

# Таблицы, в которые импорт на этапе 4A не имеет права писать.
BUSINESS_TABLES = (
    "fact_finance",
    "fact_plan_finance",
    "fact_opening_balance",
    "fact_headcount",
    "fact_limit_input",
    "fact_limit_actual_snapshot",
    "import_batch",
    "import_error",
    "dataset_version_active",
    "dataset_version_log",
    "period_data_status",
    "period_status_log",
    "plan_version",
)


def row_counts(conn: Connection) -> dict[str, int]:
    return {
        table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
        for table in BUSINESS_TABLES
    }


def test_reference_data_matches_seed(conn: Connection) -> None:
    references = load_reference_data(conn)
    assert len(references.categories.items) == 32
    assert len(references.groups.items) == 5
    assert len(references.sites.items) == 2
    assert len(references.personnel_groups.items) == 4
    assert len(references.limit_articles.items) == 19
    assert len(references.gge_groups.items) == 6
    # Маппинг всех 19 статей подтверждён миграцией 0011 (D114).
    assert len(references.limit_mappings) == 19
    assert all(row.is_confirmed for rows in references.limit_mappings.values() for row in rows)
    assert len(references.period_ids) == 36
    assert 202601 in references.period_ids


@pytest.mark.parametrize("kind", KINDS)
def test_seed_names_are_unambiguous(kind: str, conn: Connection) -> None:
    """Сейчас названия справочников уникальны, поэтому поиск по названию однозначен.

    Схема этого не гарантирует (уникален только code), поэтому парсер отдельно отклоняет
    одноимённые записи — см. модульные тесты AMBIGUOUS_*.
    """
    reference_set = load_reference_data(conn).set_for(kind)
    names = [normalize_name(item.name) for item in reference_set.active_items]
    assert len(set(names)) == len(names)


def test_category_defaults_resolve_to_existing_sites(conn: Connection) -> None:
    references = load_reference_data(conn)
    site_ids = {item.id for item in references.sites.items}
    for category in references.categories.items:
        assert category.default_site_id in site_ids


@pytest.mark.parametrize("dataset_type", DATASET_TYPES)
def test_template_generated_from_seed_is_parsable(dataset_type: str, conn: Connection) -> None:
    references = load_reference_data(conn)
    payload = generator.render_template(dataset_type, references)
    result = parse_workbook(
        payload,
        references=references,
        expected_dataset_type=dataset_type,
        # Лимитам год загрузки задаёт пользователь (D145); остальные наборы его игнорируют.
        upload_year=2026,
    )
    assert result.dataset_type == dataset_type
    # Пустой шаблон: единственная претензия — отсутствие строк.
    assert result.validation.codes() == {"EMPTY_DATA"}


def test_real_reference_names_resolve_to_database_ids(conn: Connection) -> None:
    references = load_reference_data(conn)
    payload = generator.render_template("FIN_FACT", references)
    workbook = load_workbook(BytesIO(payload))
    sheet = workbook[spec.FIN_FACT.sheet_title]
    values = {
        "operation_date": date(2026, 9, 30),
        "group": "Проект",
        "category": "Топливо",
        "amount": 1.5,
        "shift": spec.SHIFT_PREVIOUS,
    }
    for index, column in enumerate(spec.FIN_FACT.columns, start=1):
        if column.key in values:
            sheet.cell(row=2, column=index, value=values[column.key])
    buffer = BytesIO()
    workbook.save(buffer)

    result = parse_workbook(
        buffer.getvalue(), references=references, expected_dataset_type="FIN_FACT"
    )
    assert result.is_valid, result.validation.errors
    record = result.records[0]
    expected_id = conn.execute(
        text("SELECT category_id FROM dim_category WHERE code = 'FUEL'")
    ).scalar_one()
    expected_site = conn.execute(
        text("SELECT site_id FROM dim_site WHERE code = 'NTH'")
    ).scalar_one()
    assert record.category_id == expected_id
    assert record.site_id == expected_site
    assert record.period_id == 202608
    assert record.amount_rub == Decimal("1500000.00")


def test_generation_and_validation_do_not_write_to_database(conn: Connection) -> None:
    before = row_counts(conn)
    references = load_reference_data(conn)
    for dataset_type in DATASET_TYPES:
        payload = generator.render_template(dataset_type, references)
        parse_workbook(payload, references=references, expected_dataset_type=dataset_type)
    assert row_counts(conn) == before
    assert set(before.values()) == {0}
