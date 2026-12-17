# Modified for the Nova BI demo edition. See NOTICE.
"""Сборка заполненных книг шаблонов из реальных справочников тестовой БД."""

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import Connection, Engine, text

from app.services.imports import references as imports_references
from app.services.imports.references import ReferenceData, load_reference_data
from app.services.imports.templates import generator, spec

# Реальные названия из seed миграции 0007.
CATEGORY_FUEL = "Топливо"
CATEGORY_MATERIALS = "Материалы"
CATEGORY_SALARY = "Заработная плата + НДФЛ"
CATEGORY_ADVANCE_SMR = "Авансы_СМР"
GROUP_INCOME = "Доход"
GROUP_PAYROLL = "ФОТ"
SITE_NORTH = "Завод Север"
SITE_CENTER = "Центр"
PERSONNEL_WORKERS = "Рабочий персонал"
PERSONNEL_RSIS = "РСиС"
ARTICLE_MATERIALS = "Материалы"
ARTICLE_EQUIPMENT = "Оборудование"
# Справочники лимитов миграции 0011.
ARTICLE_SALARY_NTH = "Заработная плата + НДФЛ Север"
ARTICLE_SOCIAL_NTH = "Страховые взносы Север"
ARTICLE_SMR = "СМР"
ARTICLE_TRANSPORT = "Транспортные услуги"
ARTICLE_SCAFFOLD = "Аренда лесов"
ARTICLE_OFFICE_RENT = "Аренда офиса и склада"
GGE_DIRECT_LABOR = "ФОТ прямого персонала Север"
GGE_OVERHEAD = "Накладные расходы"
GGE_MATERIALS = "Материалы"
GGE_MACHINES = "Эксплуатация машин"


def references_of(engine: Engine) -> ReferenceData:
    with engine.connect() as connection:
        return load_reference_data(connection)


def _with_group(
    row: Mapping[str, Any], dataset_type: str, references: ReferenceData
) -> Mapping[str, Any]:
    """Подставляет группу категории в FIN_FACT версии 2, если тест её не задал явно.

    Экономист в новом шаблоне выбирает группу сам; тест, которому важна не группа, а
    что-то другое, не обязан повторять справочник. Проверки самой колонки задают её явно.
    """
    if dataset_type != "FIN_FACT" or "group" in row or "category" not in row:
        return row
    category = references.set_for(imports_references.CATEGORY).lookup(str(row["category"]))[0]
    groups = references.set_for(imports_references.GROUP)
    group = (
        None if category is None or category.group_id is None else groups.by_id(category.group_id)
    )
    if group is None:
        # Категория не распознана: группу пользователь всё равно выбрал бы из списка, поэтому
        # ячейка не остаётся пустой и ошибка у строки остаётся одна — про категорию (D142).
        active = groups.active_items
        group = active[0] if active else None
    return row if group is None else {**row, "group": group.name}


def build_workbook(
    dataset_type: str,
    references: ReferenceData,
    rows: Sequence[Mapping[str, Any]] = (),
    *,
    mutate: Callable[[Any], None] | None = None,
    sheets: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    version: int | None = None,
) -> bytes:
    """Создаёт файл шаблона и заполняет его строками теста.

    `sheets` — строки дополнительных листов по ключу листа (`SheetSpec.key`).
    `version` — версия шаблона, файл которой нужно воспроизвести; по умолчанию текущая.
    """
    template = spec.get_template(dataset_type)
    payload = generator.render_template(dataset_type, references, version=version)
    workbook = load_workbook(BytesIO(payload))
    sheet = workbook[template.sheet_title]
    filled = [_with_group(row, dataset_type, references) for row in rows]
    columns = template.columns_for(version if version is not None else template.version)
    for offset, row in enumerate(filled, start=2):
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


def write_workbook(
    tmp_path: Path,
    dataset_type: str,
    references: ReferenceData,
    rows: Sequence[Mapping[str, Any]] = (),
    *,
    name: str = "upload.xlsx",
    mutate: Callable[[Any], None] | None = None,
    sheets: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    version: int | None = None,
) -> Path:
    path = tmp_path / name
    path.write_bytes(
        build_workbook(
            dataset_type, references, rows, mutate=mutate, sheets=sheets, version=version
        )
    )
    return path


def fact_row(
    day: date,
    category: str = CATEGORY_FUEL,
    amount: float | str = 1.5,
    shift: str = spec.SHIFT_CURRENT,
    **extra: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "operation_date": day,
        "category": category,
        "amount": amount,
        "shift": shift,
    }
    row.update(extra)
    return row


def headcount_row(period: date, group: str = PERSONNEL_WORKERS, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"period": period, "personnel_group": group}
    row.update(extra)
    return row


def plan_row(
    period: date,
    group: str = GROUP_INCOME,
    amount: float = 10,
    **extra: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {"period": period, "group": group, "amount": amount}
    row.update(extra)
    return row


def count_rows(engine: Engine, table: str) -> int:
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def active_batch(
    engine: Engine, dataset_type: str, period_id: int, plan_version_id: int | None = None
) -> int | None:
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT batch_id FROM dataset_version_active "
                "WHERE dataset_type = :dataset_type AND period_id = :period_id "
                "  AND plan_version_id IS NOT DISTINCT FROM :plan_version_id"
            ),
            {
                "dataset_type": dataset_type,
                "period_id": period_id,
                "plan_version_id": plan_version_id,
            },
        ).scalar_one_or_none()


def batch_status(engine: Engine, batch_id: int) -> str:
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT status FROM import_batch WHERE batch_id = :batch_id"),
            {"batch_id": batch_id},
        ).scalar_one()


def period_status(engine: Engine, dataset_type: str, period_id: int) -> str:
    with engine.connect() as connection:
        status = connection.execute(
            text(
                "SELECT status FROM period_data_status "
                "WHERE dataset_type = :dataset_type AND period_id = :period_id"
            ),
            {"dataset_type": dataset_type, "period_id": period_id},
        ).scalar_one_or_none()
    return status or "NO_DATA"


def set_period_status(
    connection: Connection, dataset_type: str, period_id: int, status: str
) -> None:
    """Готовит исходный статус периода в тесте, минуя бизнес-правила переходов."""
    connection.execute(
        text(
            "INSERT INTO period_data_status (dataset_type, period_id, status) "
            "VALUES (:dataset_type, :period_id, :status) "
            "ON CONFLICT (dataset_type, period_id) DO UPDATE SET status = EXCLUDED.status"
        ),
        {"dataset_type": dataset_type, "period_id": period_id, "status": status},
    )
