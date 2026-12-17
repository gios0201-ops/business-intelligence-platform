"""Вставка нормализованных строк в таблицы фактов.

Модуль занимается только строками: статусы, версии и периоды меняет вызывающий код в той
же транзакции. Значения приходят уже приведёнными парсером этапа 4A — здесь ничего не
пересчитывается и не подставляется.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, text

from app.services.imports.templates.records import (
    GgeLimitInputRecord,
    ImportRecord,
    LimitInputRecord,
)

_FIN_FACT_SQL = text(
    "INSERT INTO fact_finance "
    "(import_batch_id, period_id, operation_date, shift_rule, site_id, site_source, "
    " category_id, amount_rub, description, source_row, source_ref) "
    "VALUES (:import_batch_id, :period_id, :operation_date, :shift_rule, :site_id, "
    " :site_source, :category_id, :amount_rub, :description, :source_row, :source_ref)"
)

_FIN_PLAN_SQL = text(
    "INSERT INTO fact_plan_finance "
    "(plan_version_id, import_batch_id, period_id, group_id, category_id, site_id, amount_rub) "
    "VALUES (:plan_version_id, :import_batch_id, :period_id, :group_id, :category_id, "
    " :site_id, :amount_rub)"
)

_HEADCOUNT_SQL = text(
    "INSERT INTO fact_headcount "
    "(import_batch_id, period_id, personnel_group_id, measure, value, source_ref) "
    "VALUES (:import_batch_id, :period_id, :personnel_group_id, :measure, :value, :source_ref)"
)

_OPENING_BALANCE_SQL = text(
    "INSERT INTO fact_opening_balance "
    "(import_batch_id, year, site_id, balance_date, amount_rub, is_confirmed) "
    "VALUES (:import_batch_id, :year, :site_id, :balance_date, :amount_rub, false)"
)

_LIMIT_INPUT_SQL = text(
    "INSERT INTO fact_limit_input "
    "(import_batch_id, limit_article_id, as_of_date, budget_rub, gge_current_limit_rub, "
    " historical_actual_rub, historical_actual_as_of, note) "
    "VALUES (:import_batch_id, :limit_article_id, :as_of_date, :budget_rub, "
    " :gge_current_limit_rub, :historical_actual_rub, :historical_actual_as_of, :note)"
)

_GGE_LIMIT_INPUT_SQL = text(
    "INSERT INTO fact_gge_limit_input "
    "(import_batch_id, gge_group_id, gge_current_limit_rub, adjustment_rub, adjustment_note) "
    "VALUES (:import_batch_id, :gge_group_id, :gge_current_limit_rub, :adjustment_rub, "
    " :adjustment_note)"
)

_LIMIT_SNAPSHOT_SQL = text(
    "INSERT INTO fact_limit_actual_snapshot "
    "(import_batch_id, limit_article_id, year, as_of_date, actual_year_rub) "
    "VALUES (:import_batch_id, :limit_article_id, :year, :as_of_date, :actual_year_rub)"
)


def source_reference(sheet_title: str, row_no: int) -> str:
    """Происхождение строки: лист и номер строки загруженного файла."""
    return f"{sheet_title}:{row_no}"


def _fin_fact_params(record: Any, batch_id: int, sheet_title: str) -> dict[str, Any]:
    return {
        "import_batch_id": batch_id,
        "period_id": record.period_id,
        "operation_date": record.operation_date,
        "shift_rule": record.shift_rule,
        "site_id": record.site_id,
        "site_source": record.site_source,
        "category_id": record.category_id,
        "amount_rub": record.amount_rub,
        "description": record.description,
        "source_row": record.row_no,
        "source_ref": source_reference(sheet_title, record.row_no),
    }


def apply_records(
    connection: Connection,
    *,
    dataset_type: str,
    records: Sequence[ImportRecord],
    batch_id: int,
    sheet_title: str,
    plan_version_id: int | None = None,
    measure: str | None = None,
) -> int:
    """Вставляет строки набора данных и возвращает их количество."""
    if not records:
        return 0

    match dataset_type:
        case "FIN_FACT":
            statement = _FIN_FACT_SQL
            params = [_fin_fact_params(record, batch_id, sheet_title) for record in records]
        case "FIN_PLAN":
            statement = _FIN_PLAN_SQL
            params = [
                {
                    "plan_version_id": plan_version_id,
                    "import_batch_id": batch_id,
                    "period_id": record.period_id,
                    "group_id": record.group_id,
                    "category_id": record.category_id,
                    "site_id": record.site_id,
                    "amount_rub": record.amount_rub,
                }
                for record in records
            ]
        case "HEADCOUNT_PLAN" | "HEADCOUNT_FACT":
            statement = _HEADCOUNT_SQL
            params = [
                {
                    "import_batch_id": batch_id,
                    "period_id": record.period_id,
                    "personnel_group_id": record.personnel_group_id,
                    "measure": measure or record.measure,
                    # NULL остаётся NULL: «нет данных» и ноль — разные значения.
                    "value": record.value,
                    "source_ref": source_reference(sheet_title, record.row_no),
                }
                for record in records
            ]
        case "OPENING_BALANCE":
            statement = _OPENING_BALANCE_SQL
            params = [
                {
                    "import_batch_id": batch_id,
                    "year": record.year,
                    "site_id": record.site_id,
                    "balance_date": record.balance_date,
                    "amount_rub": record.amount_rub,
                }
                for record in records
            ]
        case "LIMITS_INPUT":
            # Один батч — две таблицы: статьи и лимиты ГГЭ групп (D117). Обе принадлежат
            # батчу, поэтому версия и откат у них общие.
            gge_params = [
                {
                    "import_batch_id": batch_id,
                    "gge_group_id": record.gge_group_id,
                    "gge_current_limit_rub": record.gge_current_limit_rub,
                    # NULL остаётся NULL: корректировки нет — не то же, что ноль.
                    "adjustment_rub": record.adjustment_rub,
                    "adjustment_note": record.adjustment_note,
                }
                for record in records
                if isinstance(record, GgeLimitInputRecord)
            ]
            if gge_params:
                connection.execute(_GGE_LIMIT_INPUT_SQL, gge_params)
            statement = _LIMIT_INPUT_SQL
            params = [
                {
                    "import_batch_id": batch_id,
                    "limit_article_id": record.limit_article_id,
                    "as_of_date": record.as_of_date,
                    "budget_rub": record.budget_rub,
                    "gge_current_limit_rub": record.gge_current_limit_rub,
                    "historical_actual_rub": record.historical_actual_rub,
                    "historical_actual_as_of": record.historical_actual_as_of,
                    "note": record.note,
                }
                for record in records
                if isinstance(record, LimitInputRecord)
            ]
            if not params:
                return len(gge_params)
            connection.execute(statement, params)
            return len(params) + len(gge_params)
        case "LIMITS_ACTUAL_SNAPSHOT":
            statement = _LIMIT_SNAPSHOT_SQL
            params = [
                {
                    "import_batch_id": batch_id,
                    "limit_article_id": record.limit_article_id,
                    "year": record.year,
                    "as_of_date": record.as_of_date,
                    "actual_year_rub": record.actual_year_rub,
                }
                for record in records
            ]
        case _:
            raise ValueError(f"неизвестный набор данных: {dataset_type}")

    connection.execute(statement, params)
    return len(params)
