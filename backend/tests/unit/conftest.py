# Modified for the Nova BI demo edition. See NOTICE.
"""Фикстуры модульных тестов импорта.

Справочник собирается в памяти и намеренно маленький: он проверяет поведение кода,
а не повторяет seed. Реальные справочники проверяются интеграционным тестом.
"""

import zipfile
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from io import BytesIO
from types import MappingProxyType
from typing import Any

import pytest
from openpyxl import load_workbook

from app.services.imports import references as reference_kinds
from app.services.imports.references import (
    CATEGORY,
    GGE_GROUP,
    GROUP,
    LIMIT_ARTICLE,
    PERSONNEL_GROUP,
    SITE,
    LimitMappingItem,
    ReferenceData,
    ReferenceItem,
    ReferenceSet,
)
from app.services.imports.templates import generator, spec

GENERATED_AT = datetime(2026, 9, 11, 10, 0, tzinfo=UTC)

SITE_NTH = 1
SITE_CTR = 2
SITE_CLOSED = 3
GROUP_INCOME = 10
GROUP_PAYROLL = 11
CATEGORY_ADVANCE = 100
CATEGORY_SALARY = 101
CATEGORY_NO_SITE = 102
CATEGORY_INACTIVE = 103
PERSONNEL_WORKERS = 200
PERSONNEL_RSIS = 201
ARTICLE_SALARY = 300
ARTICLE_MATERIALS = 301
ARTICLE_UNMAPPED = 302
ARTICLE_UNCONFIRMED = 303
ARTICLE_NO_GGE = 304
GGE_DIRECT_LABOR = 400
GGE_MATERIALS = 401
GGE_INACTIVE = 402
MAPPING_FROM = date(2026, 1, 1)

NAME_ADVANCE = "Авансы_СМР"
NAME_SALARY = "Заработная плата + НДФЛ"
NAME_NO_SITE = "Статья без площадки"
NAME_INACTIVE = "Закрытая статья"
NAME_DUPLICATED = "Дубль названия"
NAME_SITE_NTH = "Завод Север"
NAME_SITE_CTR = "Центр"
NAME_GROUP_INCOME = "Доход"
NAME_GROUP_PAYROLL = "ФОТ"
NAME_WORKERS = "Рабочий персонал"
NAME_RSIS = "РСиС"
NAME_ARTICLE_SALARY = "Заработная плата + НДФЛ Север"
NAME_ARTICLE_MATERIALS = "Материалы"
NAME_ARTICLE_UNMAPPED = "Статья без маппинга"
NAME_ARTICLE_UNCONFIRMED = "Статья с неподтверждённым маппингом"
NAME_ARTICLE_NO_GGE = "СМР"
NAME_GGE_DIRECT_LABOR = "ФОТ прямого персонала Север"
NAME_GGE_MATERIALS = "Материалы ГГЭ"
NAME_GGE_INACTIVE = "Закрытая группа ГГЭ"


@pytest.fixture(scope="session")
def references() -> ReferenceData:
    categories = (
        ReferenceItem(CATEGORY_ADVANCE, "ADV_SMR", NAME_ADVANCE, True, GROUP_INCOME, SITE_NTH),
        ReferenceItem(CATEGORY_SALARY, "SALARY", NAME_SALARY, True, GROUP_PAYROLL, SITE_NTH),
        ReferenceItem(CATEGORY_NO_SITE, "NO_SITE", NAME_NO_SITE, True, GROUP_PAYROLL, None),
        ReferenceItem(CATEGORY_INACTIVE, "OLD", NAME_INACTIVE, False, GROUP_PAYROLL, SITE_NTH),
        # Две активные записи с одинаковым названием в разных группах: схема это допускает
        # (уникальность только внутри группы), поэтому поиск по названию обязан их отклонить.
        ReferenceItem(110, "DUP_A", NAME_DUPLICATED, True, GROUP_INCOME, SITE_NTH),
        ReferenceItem(111, "DUP_B", NAME_DUPLICATED, True, GROUP_PAYROLL, SITE_NTH),
    )
    return ReferenceData(
        categories=ReferenceSet.build(CATEGORY, categories),
        groups=ReferenceSet.build(
            GROUP,
            (
                ReferenceItem(GROUP_INCOME, "INCOME", NAME_GROUP_INCOME),
                ReferenceItem(GROUP_PAYROLL, "PAYROLL", NAME_GROUP_PAYROLL),
            ),
        ),
        sites=ReferenceSet.build(
            SITE,
            (
                ReferenceItem(SITE_NTH, "NTH", NAME_SITE_NTH),
                ReferenceItem(SITE_CTR, "CTR", NAME_SITE_CTR),
                ReferenceItem(SITE_CLOSED, "OLD_SITE", "Закрытая площадка", False),
            ),
        ),
        personnel_groups=ReferenceSet.build(
            PERSONNEL_GROUP,
            (
                ReferenceItem(PERSONNEL_WORKERS, "WORKERS", NAME_WORKERS),
                ReferenceItem(PERSONNEL_RSIS, "RSIS", NAME_RSIS),
            ),
        ),
        limit_articles=ReferenceSet.build(
            LIMIT_ARTICLE,
            (
                ReferenceItem(
                    ARTICLE_SALARY,
                    "SALARY_NTH",
                    NAME_ARTICLE_SALARY,
                    section="PERSONNEL",
                    gge_group_id=GGE_DIRECT_LABOR,
                ),
                ReferenceItem(
                    ARTICLE_MATERIALS,
                    "MATERIALS",
                    NAME_ARTICLE_MATERIALS,
                    section="TMC",
                    gge_group_id=GGE_MATERIALS,
                ),
                ReferenceItem(ARTICLE_UNMAPPED, "UNMAPPED", NAME_ARTICLE_UNMAPPED, section="OTHER"),
                ReferenceItem(
                    ARTICLE_UNCONFIRMED,
                    "UNCONFIRMED",
                    NAME_ARTICLE_UNCONFIRMED,
                    section="PERSONNEL",
                    gge_group_id=GGE_DIRECT_LABOR,
                ),
                ReferenceItem(
                    ARTICLE_NO_GGE, "SUBCONTRACT_SMR", NAME_ARTICLE_NO_GGE, section="SUBCONTRACT"
                ),
            ),
        ),
        # Календарь 2024–2028: хватает на проверку перехода года и високосного февраля.
        period_ids=frozenset(
            year * 100 + month for year in range(2024, 2029) for month in range(1, 13)
        ),
        gge_groups=ReferenceSet.build(
            GGE_GROUP,
            (
                ReferenceItem(GGE_DIRECT_LABOR, "DIRECT_LABOR_NTH", NAME_GGE_DIRECT_LABOR),
                ReferenceItem(GGE_MATERIALS, "MATERIALS", NAME_GGE_MATERIALS),
                ReferenceItem(GGE_INACTIVE, "OLD_GROUP", NAME_GGE_INACTIVE, False),
            ),
        ),
        limit_mappings=MappingProxyType(
            {
                ARTICLE_SALARY: (
                    LimitMappingItem(CATEGORY_SALARY, NAME_SALARY, MAPPING_FROM, None, True),
                ),
                ARTICLE_MATERIALS: (
                    LimitMappingItem(CATEGORY_NO_SITE, NAME_NO_SITE, MAPPING_FROM, None, True),
                ),
                ARTICLE_UNCONFIRMED: (
                    LimitMappingItem(CATEGORY_ADVANCE, NAME_ADVANCE, MAPPING_FROM, None, False),
                ),
                ARTICLE_NO_GGE: (LimitMappingItem(110, NAME_DUPLICATED, MAPPING_FROM, None, True),),
            }
        ),
    )


def _with_group(
    row: Mapping[str, Any], dataset_type: str, references: ReferenceData
) -> Mapping[str, Any]:
    """Подставляет группу категории в FIN_FACT версии 2, если тест её не задал явно (D142).

    Экономист в новом шаблоне выбирает группу сам; тест, которому важна другая проверка, не
    обязан повторять справочник. Проверки самой колонки задают группу явно.
    """
    if dataset_type != "FIN_FACT" or "group" in row or "category" not in row:
        return row
    category, _ = references.set_for(reference_kinds.CATEGORY).lookup(str(row["category"]))
    groups = references.set_for(reference_kinds.GROUP)
    group = (
        None if category is None or category.group_id is None else groups.by_id(category.group_id)
    )
    if group is None:
        # Категория не распознана: группу пользователь всё равно выбрал бы из списка, поэтому
        # ячейка не остаётся пустой и ошибка у строки остаётся одна — про категорию (D142).
        active = groups.active_items
        group = active[0] if active else None
    return row if group is None else {**row, "group": group.name}


MakeWorkbook = Callable[..., bytes]


@pytest.fixture
def make_workbook(references: ReferenceData) -> MakeWorkbook:
    """Создаёт файл шаблона и заполняет строки данными теста."""

    def factory(
        dataset_type: str,
        rows: Sequence[Mapping[str, Any]] = (),
        *,
        mutate: Callable[[Any], None] | None = None,
        start_row: int = 2,
        sheets: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
        version: int | None = None,
    ) -> bytes:
        """`sheets` — строки дополнительных листов по ключу листа (`SheetSpec.key`).

        `version` — версия шаблона, файл которой нужно воспроизвести; по умолчанию текущая.
        """
        template = spec.get_template(dataset_type)
        payload = generator.render_template(
            dataset_type, references, generated_at=GENERATED_AT, version=version
        )
        workbook = load_workbook(BytesIO(payload))
        sheet = workbook[template.sheet_title]
        rows = [_with_group(row, dataset_type, references) for row in rows]
        # Значения раскладываются по колонкам той версии, файл которой сгенерирован.
        columns = template.columns_for(version if version is not None else template.version)
        for offset, row in enumerate(rows, start=start_row):
            for index, column in enumerate(columns, start=1):
                if column.key in row:
                    sheet.cell(row=offset, column=index, value=row[column.key])
        for extra in template.extra_sheets:
            extra_sheet = workbook[extra.sheet_title]
            for offset, row in enumerate((sheets or {}).get(extra.key, ()), start=2):
                for index, column in enumerate(extra.columns, start=1):
                    if column.key in row:
                        extra_sheet.cell(row=offset, column=index, value=row[column.key])
        if mutate is not None:
            mutate(workbook)
        buffer = BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    return factory


def add_zip_entry(payload: bytes, name: str, content: bytes) -> bytes:
    """Добавляет элемент в готовый xlsx-архив (для проверки книг с макросами)."""
    target = BytesIO()
    with (
        zipfile.ZipFile(BytesIO(payload)) as source,
        zipfile.ZipFile(target, "w") as destination,
    ):
        for item in source.infolist():
            destination.writestr(item, source.read(item.filename))
        destination.writestr(name, content)
    return target.getvalue()
