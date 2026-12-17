# Modified for the Nova BI demo edition. See NOTICE.
"""`LIMITS_INPUT` через Admin workflow: предпросмотр, применение, версии, откат (D115, D117).

Файлы собираются текущей версией шаблона (v3): «Даты актуальности» в них нет, год загрузки
задаёт пользователь (D145). Справочники — реальные из миграций 0007 и 0011; суммы
синтетические, год — 2027.
"""

import hashlib
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from openpyxl import load_workbook
from sqlalchemy import Engine, text

from app.services.imports.application.import_service import ApplyNotAllowedError
from app.services.imports.templates import spec
from app.services.imports.templates.generator import render_template
from app.services.imports.templates.parser import parse_workbook
from tests.integration.imports_admin_helpers import YEAR, Workflow, audit_actions
from tests.integration.imports_helpers import (
    ARTICLE_MATERIALS,
    ARTICLE_SALARY_NTH,
    ARTICLE_SMR,
    ARTICLE_SOCIAL_NTH,
    ARTICLE_TRANSPORT,
    GGE_DIRECT_LABOR,
    GGE_MACHINES,
    GGE_MATERIALS,
    active_batch,
    batch_status,
    count_rows,
)

JANUARY = YEAR * 100 + 1
GGE = spec.GGE_SHEET_KEY
GGE_SHEET_TITLE = next(
    sheet.sheet_title for sheet in spec.LIMITS_INPUT.extra_sheets if sheet.key == spec.GGE_SHEET_KEY
)
ADJUSTMENT_NOTE = "синтетическая корректировка лимита ГГЭ"


def article(name: str, budget: Any = 10, historical: Any = 4, **extra: Any) -> dict[str, Any]:
    return {
        "article": name,
        "budget": budget,
        "historical_actual": historical,
        "historical_actual_as_of": date(YEAR, 1, 1),
        **extra,
    }


ARTICLES = [
    article(ARTICLE_SALARY_NTH, 100.5, 40.25, note="синтетическое примечание"),
    article(ARTICLE_SOCIAL_NTH, 30.125, None),
    article(ARTICLE_MATERIALS, 80.75, 50.5),
    article(ARTICLE_SMR, None, 120.3),
    article(ARTICLE_TRANSPORT, 15.2, 7.1),
]
GGE_ROWS = [
    {"gge_group": GGE_DIRECT_LABOR, "gge_current_limit": 20.4},
    {
        "gge_group": GGE_MATERIALS,
        "gge_current_limit": 90.6,
        "adjustment": 150.9,
        "adjustment_note": ADJUSTMENT_NOTE,
    },
    {"gge_group": GGE_MACHINES, "gge_current_limit": 8.8},
]


def upload(workflow: Workflow, rows: list[dict[str, Any]] = ARTICLES, gge_rows: Any = GGE_ROWS):
    payload = workflow.workbook("LIMITS_INPUT", rows, sheets={GGE: gge_rows})
    return workflow.upload("LIMITS_INPUT", payload=payload, limits_year=YEAR)


def limit_rows(engine: Engine, batch_id: int) -> dict[str, tuple[Any, ...]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT a.code, f.as_of_date, f.budget_rub, f.gge_current_limit_rub, "
                "       f.historical_actual_rub, f.historical_actual_as_of, f.note "
                "FROM fact_limit_input f JOIN dim_limit_article a USING (limit_article_id) "
                "WHERE f.import_batch_id = :batch_id"
            ),
            {"batch_id": batch_id},
        ).all()
    return {row.code: tuple(row[1:]) for row in rows}


def gge_rows(engine: Engine, batch_id: int) -> dict[str, tuple[Any, ...]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT g.code, f.gge_current_limit_rub, f.adjustment_rub, f.adjustment_note "
                "FROM fact_gge_limit_input f JOIN dim_gge_group g USING (gge_group_id) "
                "WHERE f.import_batch_id = :batch_id"
            ),
            {"batch_id": batch_id},
        ).all()
    return {row.code: tuple(row[1:]) for row in rows}


def active_gge_limits(engine: Engine) -> dict[str, Decimal]:
    """ГГЭ активной версии года — как их будет читать расчёт: через указатель версии."""
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT g.code, f.gge_current_limit_rub FROM dataset_version_active v "
                "JOIN fact_gge_limit_input f ON f.import_batch_id = v.batch_id "
                "JOIN dim_gge_group g USING (gge_group_id) "
                "WHERE v.dataset_type = 'LIMITS_INPUT' AND v.period_id = :period"
            ),
            {"period": JANUARY},
        ).all()
    return {row.code: row.gge_current_limit_rub for row in rows}


def test_upload_preview_shows_articles_and_gge_without_as_of_date(workflow: Workflow) -> None:
    details = upload(workflow)

    assert details.item.status == "VALIDATED"
    assert (details.can_apply, details.apply_block_reason) == (True, None)
    summary = details.summary
    # У шаблона v3 даты актуальности нет: сводка её не показывает и не выдумывает (D145).
    assert summary is not None and summary.as_of_dates == ()
    limits = summary.limits
    assert limits is not None and limits.as_of_date is None
    assert [line.code for line in limits.articles] == [
        "SALARY_NTH",
        "SOCIAL_INS_NTH",
        "MATERIALS",
        "SUBCONTRACT_SMR",
        "TRANSPORT_SERVICES",
    ]
    by_code = {line.code: line for line in limits.articles}
    assert (by_code["SALARY_NTH"].section, by_code["SALARY_NTH"].gge_group) == (
        "PERSONNEL",
        GGE_DIRECT_LABOR,
    )
    assert by_code["SUBCONTRACT_SMR"].gge_group is None
    assert by_code["SUBCONTRACT_SMR"].budget_rub is None
    assert by_code["SOCIAL_INS_NTH"].historical_actual_rub is None
    assert by_code["TRANSPORT_SERVICES"].section == "OTHER"
    assert by_code["TRANSPORT_SERVICES"].categories == (
        "Услуги спец техники",
        "Запасные части и обслуживание транспорта",
        "Топливо",
    )
    assert {line.mapping_status for line in limits.articles} == {"CONFIRMED"}
    groups = {line.code: line for line in limits.gge_groups}
    assert list(groups) == ["DIRECT_LABOR_NTH", "MATERIALS", "MACHINE_OPERATION"]
    assert groups["DIRECT_LABOR_NTH"].members == (ARTICLE_SALARY_NTH, ARTICLE_SOCIAL_NTH)
    assert groups["MATERIALS"].adjustment_rub == Decimal("150900000.00")
    assert groups["MATERIALS"].adjustment_note == ADJUSTMENT_NOTE
    assert groups["MACHINE_OPERATION"].members == (ARTICLE_TRANSPORT,)
    # Сумма заданных бюджетов статей файла (СМР без бюджета не превращается в ноль).
    assert limits.budget_total_rub == Decimal("226575000.00")
    warnings = {issue.code for issue in details.issues if issue.severity == "WARNING"}
    assert warnings == {
        "BUDGET_MISSING",
        "HISTORICAL_ACTUAL_MISSING",
        "LIMIT_NOTE_PRESENT",
        "GGE_ADJUSTMENT",
    }
    # До применения данных в таблицах нет.
    assert count_rows(workflow.engine, "fact_limit_input") == 0
    assert count_rows(workflow.engine, "fact_gge_limit_input") == 0


def test_apply_writes_both_tables_and_activates_the_year(workflow: Workflow) -> None:
    with workflow.engine.connect() as connection:
        finance_before = connection.execute(text("SELECT count(*) FROM fact_finance")).scalar_one()
    batch_id = upload(workflow).item.batch_id

    applied = workflow.apply(batch_id)

    assert applied.item.status == "APPLIED"
    assert applied.active_periods == (JANUARY,)
    assert active_batch(workflow.engine, "LIMITS_INPUT", JANUARY) == batch_id
    stored = limit_rows(workflow.engine, batch_id)
    assert stored["SALARY_NTH"] == (
        None,
        Decimal("100500000.00"),
        None,
        Decimal("40250000.00"),
        date(YEAR, 1, 1),
        "синтетическое примечание",
    )
    # NULL ≠ 0: пустые значения сохраняются как NULL.
    assert stored["SUBCONTRACT_SMR"][1] is None
    assert stored["SOCIAL_INS_NTH"][3] is None
    assert gge_rows(workflow.engine, batch_id) == {
        "DIRECT_LABOR_NTH": (Decimal("20400000.00"), None, None),
        "MATERIALS": (Decimal("90600000.00"), Decimal("150900000.00"), ADJUSTMENT_NOTE),
        "MACHINE_OPERATION": (Decimal("8800000.00"), None, None),
    }
    # Применение лимитов не трогает факт, статусы периодов и маппинг.
    with workflow.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM fact_finance")).scalar_one() == (
            finance_before
        )
        assert connection.execute(text("SELECT count(*) FROM period_data_status")).scalar_one() == 0
        assert (
            connection.execute(
                text("SELECT count(*) FROM map_limit_article_category WHERE NOT is_confirmed")
            ).scalar_one()
            == 0
        )
    assert [action for action, *_ in audit_actions(workflow.engine)] == [
        "IMPORT_VALIDATED",
        "IMPORT_APPLIED",
    ]


def test_second_version_replaces_first_and_rollback_restores_it(workflow: Workflow) -> None:
    first = upload(workflow).item.batch_id
    workflow.apply(first)
    changed = [
        {"gge_group": GGE_DIRECT_LABOR, "gge_current_limit": 1600},
        {"gge_group": GGE_MATERIALS, "gge_current_limit": 18000},
    ]
    second = upload(workflow, ARTICLES[:3], changed).item.batch_id

    workflow.apply(second)

    assert batch_status(workflow.engine, first) == "SUPERSEDED"
    assert active_batch(workflow.engine, "LIMITS_INPUT", JANUARY) == second
    assert active_gge_limits(workflow.engine) == {
        "DIRECT_LABOR_NTH": Decimal("1600000000.00"),
        "MATERIALS": Decimal("18000000000.00"),
    }

    restored = workflow.service.rollback(workflow.actor, second, reason="неверные лимиты ГГЭ")

    assert restored.item.status == "ROLLED_BACK"
    assert batch_status(workflow.engine, first) == "APPLIED"
    assert active_batch(workflow.engine, "LIMITS_INPUT", JANUARY) == first
    # Строки ГГЭ возвращаются вместе с версией: обе таблицы принадлежат батчу.
    assert active_gge_limits(workflow.engine) == {
        "DIRECT_LABOR_NTH": Decimal("20400000.00"),
        "MATERIALS": Decimal("90600000.00"),
        "MACHINE_OPERATION": Decimal("8800000.00"),
    }
    # История не удаляется: строки обеих версий остаются в таблицах.
    assert count_rows(workflow.engine, "fact_limit_input") == len(ARTICLES) + 3
    assert count_rows(workflow.engine, "fact_gge_limit_input") == len(GGE_ROWS) + 2
    with workflow.engine.connect() as connection:
        log = connection.execute(
            text(
                "SELECT action, reason, batch_id FROM dataset_version_log "
                "WHERE dataset_type = 'LIMITS_INPUT' AND period_id = :period ORDER BY id"
            ),
            {"period": JANUARY},
        ).all()
    assert [tuple(row) for row in log] == [
        ("ACTIVATE", "APPLY", first),
        ("DEACTIVATE", "APPLY", first),
        ("ACTIVATE", "APPLY", second),
        ("DEACTIVATE", "ROLLBACK", second),
        ("ACTIVATE", "RESTORE", first),
    ]
    assert [action for action, *_ in audit_actions(workflow.engine)] == [
        "IMPORT_VALIDATED",
        "IMPORT_APPLIED",
        "IMPORT_VALIDATED",
        "IMPORT_APPLIED",
        "IMPORT_ROLLED_BACK",
    ]


@pytest.fixture
def unconfirmed_materials(workflow: Workflow) -> Iterator[None]:
    """Временно снимает подтверждение маппинга «Материалов»; состояние seed восстанавливается."""
    statement = (
        "UPDATE map_limit_article_category m SET is_confirmed = :flag, "
        "  confirmed_at = CASE WHEN :flag THEN now() ELSE NULL END "
        "FROM dim_limit_article a "
        "WHERE a.limit_article_id = m.limit_article_id AND a.code = 'MATERIALS'"
    )
    with workflow.engine.begin() as connection:
        connection.execute(text(statement), {"flag": False})
    try:
        yield
    finally:
        with workflow.engine.begin() as connection:
            connection.execute(text(statement), {"flag": True})


@pytest.mark.usefixtures("unconfirmed_materials")
def test_unconfirmed_mapping_blocks_the_file(workflow: Workflow) -> None:
    details = upload(workflow)

    assert details.item.status == "VALIDATION_FAILED"
    assert "LIMIT_MAPPING_UNCONFIRMED" in {issue.code for issue in details.issues}
    assert details.can_apply is False


def test_legacy_limits_batch_stays_validated_as_unsupported_source(workflow: Workflow) -> None:
    """Исторические батчи лимитов (как 6/7 production) не оживают: только шаблон Excel."""
    payload = workflow.workbook("LIMITS_INPUT", ARTICLES, sheets={GGE: GGE_ROWS})
    records = parse_workbook(
        payload,
        references=workflow.references,
        expected_dataset_type="LIMITS_INPUT",
        upload_year=YEAR,
    )
    outcome = workflow.imports.import_records(
        records,
        source_file_name="Nova.xlsx",
        source_sha256=hashlib.sha256(payload).hexdigest(),
        source_size=len(payload),
        storage_key="2027/LEGACY_NOVA/synthetic/original.xlsx",
        source_system="LEGACY_NOVA",
        apply=False,
    )

    details = workflow.service.get_import(outcome.batch_id)
    assert (details.item.status, details.can_apply, details.apply_block_reason) == (
        "VALIDATED",
        False,
        "UNSUPPORTED_SOURCE",
    )
    with pytest.raises(ApplyNotAllowedError) as refused:
        workflow.apply(outcome.batch_id)
    assert refused.value.reason == ApplyNotAllowedError.UNSUPPORTED_SOURCE
    assert batch_status(workflow.engine, outcome.batch_id) == "VALIDATED"
    assert count_rows(workflow.engine, "fact_limit_input") == 0
    assert count_rows(workflow.engine, "fact_gge_limit_input") == 0
    assert count_rows(workflow.engine, "dataset_version_active") == 0


def test_empty_gge_sheet_is_a_warning_not_an_error(workflow: Workflow) -> None:
    """Лист «Лимиты ГГЭ» пуст: файл принимается и применяется (2.5L, §24).

    Обязательности ГГЭ бизнес-контракт не вводил: неполная группа — предупреждение (D115),
    её статус будет «нет данных», а не ноль.
    """
    details = upload(workflow, gge_rows=[])

    assert details.item.status == "VALIDATED"
    assert (details.can_apply, details.apply_block_reason) == (True, None)
    assert details.summary is not None
    limits = details.summary.limits
    assert limits is not None
    assert limits.gge_groups == (), "пустого листа не бывает «с нулями»"
    assert len(limits.articles) == len(ARTICLES)
    issues = {issue.code: issue.severity for issue in details.issues}
    assert issues.get("GGE_LIMIT_MISSING") == "WARNING"
    assert all(issue.severity != "ERROR" for issue in details.issues)

    applied = workflow.apply(details.item.batch_id)

    assert applied.item.status == "APPLIED"
    assert gge_rows(workflow.engine, details.item.batch_id) == {}
    assert len(limit_rows(workflow.engine, details.item.batch_id)) == len(ARTICLES)


def test_gge_error_names_the_sheet_the_row_and_the_field(workflow: Workflow) -> None:
    """Ошибка на листе ГГЭ показывает лист, строку и поле (2.5L, §23)."""
    broken = [
        {"gge_group": GGE_DIRECT_LABOR, "gge_current_limit": 20.4},
        {"gge_group": "НЕТ ТАКОЙ ГРУППЫ", "gge_current_limit": 1.0},
    ]
    details = upload(workflow, gge_rows=broken)

    assert details.item.status == "VALIDATION_FAILED"
    errors = [issue for issue in details.issues if issue.severity == "ERROR"]
    assert errors, "нераспознанная группа ГГЭ обязана быть ошибкой"
    first = errors[0]
    assert first.sheet == GGE_SHEET_TITLE
    assert first.row == 3, "строка файла, а не порядковый номер записи"
    assert first.column == "Лимиты ГГЭ", "место ошибки называет колонку текущим именем"
    assert first.value == "НЕТ ТАКОЙ ГРУППЫ", "в замечании названо само значение файла"
    assert "справочник" in first.message, "сообщение объясняет, что не так"


# --- заголовок первой колонки листа ГГЭ (D163) ---------------------------------------------

GGE_HEADER = [
    "Лимиты ГГЭ",
    "Лимит ГГЭ в текущих ценах, млн ₽",
    "Корректировка, млн ₽",
    "Комментарий",
]


def test_generated_template_has_the_new_gge_header(workflow: Workflow) -> None:
    """Скачиваемый шаблон несёт текущие названия колонок листа «Лимиты ГГЭ»."""
    book = load_workbook(BytesIO(render_template("LIMITS_INPUT", workflow.references)))

    assert [cell.value for cell in book[GGE_SHEET_TITLE][1]] == GGE_HEADER


def test_file_with_the_previous_header_still_loads(workflow: Workflow) -> None:
    """Файл, скачанный до переименования, грузится без правки руками (D163)."""

    def rename(book: Any) -> None:
        sheet = book[GGE_SHEET_TITLE]
        assert sheet.cell(row=1, column=1).value == "Лимиты ГГЭ"
        sheet.cell(row=1, column=1, value="Группа ГГЭ")

    payload = workflow.workbook("LIMITS_INPUT", ARTICLES, sheets={GGE: GGE_ROWS}, mutate=rename)
    details = workflow.upload("LIMITS_INPUT", payload=payload, limits_year=YEAR)

    assert details.item.status == "VALIDATED"
    assert (details.can_apply, details.apply_block_reason) == (True, None)
    # Прежнее название не считается лишней колонкой.
    assert not [issue for issue in details.issues if issue.code == "UNKNOWN_COLUMN"]
    assert [line.code for line in details.summary.limits.gge_groups] == [
        "DIRECT_LABOR_NTH",
        "MATERIALS",
        "MACHINE_OPERATION",
    ]

    applied = workflow.apply(details.item.batch_id)

    assert applied.item.status == "APPLIED"
    assert len(gge_rows(workflow.engine, details.item.batch_id)) == 3


def test_both_headers_at_once_are_rejected(workflow: Workflow) -> None:
    """Текущее и прежнее название в одном файле — это две колонки под один ключ."""

    def duplicate(book: Any) -> None:
        sheet = book[GGE_SHEET_TITLE]
        sheet.insert_cols(2)
        sheet.cell(row=1, column=2, value="Группа ГГЭ")

    payload = workflow.workbook("LIMITS_INPUT", ARTICLES, sheets={GGE: GGE_ROWS}, mutate=duplicate)
    details = workflow.upload("LIMITS_INPUT", payload=payload, limits_year=YEAR)

    assert details.item.status == "VALIDATION_FAILED"
    duplicate = [issue for issue in details.issues if issue.code == "DUPLICATE_COLUMN"]
    assert duplicate, "две колонки под один смысл обязаны быть ошибкой"
    assert duplicate[0].sheet == GGE_SHEET_TITLE
    assert "«Лимиты ГГЭ»" in duplicate[0].message and "«Группа ГГЭ»" in duplicate[0].message
