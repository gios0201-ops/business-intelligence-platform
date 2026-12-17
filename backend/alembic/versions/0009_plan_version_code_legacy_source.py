# Modified for the Nova BI demo edition. See NOTICE.
"""plan version code, legacy source system, opening balance provenance

Revision ID: 0009
Revises: 0008
Create Date: 2026-09-14

Подготовка схемы к переносу исторических данных Nova 2026 (этап 4B.2):

* `import_batch.source_system` принимает `LEGACY_NOVA` — отдельный технический источник
  происхождения. Маскировать legacy-загрузку под `EXCEL` нельзя (D32);
* `plan_version.code` — стабильный технический идентификатор версии плана (D33).
  `name` остаётся человекочитаемым названием, `source_note` — описанием происхождения;
* `fact_opening_balance.source_ref` — структурированное происхождение значения (D35).
  `comment` остаётся свободным человекочитаемым комментарием.

`code` добавляется как NOT NULL. Автоматического вывода кода из названия нет: если в
таблице уже есть версии планов без кода, миграция останавливается и показывает их —
придумывать технические коды из `name` нельзя.

`import_batch.import_batch_id` в `fact_opening_balance` уже существует с миграции 0003,
поэтому цепочка «остаток → батч → файл/SHA256» новых колонок не требует.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCE_SYSTEM_CONSTRAINT = "ck_import_batch_source_system"
SOURCE_SYSTEMS_BEFORE = ("EXCEL", "CF_RF", "1C_BUH", "1C_ZUP")
SOURCE_SYSTEMS_AFTER = ("EXCEL", "CF_RF", "1C_BUH", "1C_ZUP", "LEGACY_NOVA")

PLAN_VERSION_CODE_UNIQUE = "uq_plan_version_year_code"
PLAN_VERSION_CODE_FORMAT = "ck_plan_version_code_format"
CODE_FORMAT = "code ~ '^[A-Z][A-Z0-9_]*$'"


def _values_check(column: str, values: Sequence[str]) -> str:
    allowed = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({allowed})"


def _require_codes_for_existing_versions() -> None:
    """Останавливает миграцию, если есть версии планов, для которых код неизвестен."""
    rows = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT plan_version_id, year, name FROM plan_version "
                "WHERE code IS NULL ORDER BY plan_version_id"
            )
        )
        .all()
    )
    if not rows:
        return
    listing = "; ".join(f"#{row.plan_version_id} {row.year} «{row.name}»" for row in rows)
    raise RuntimeError(
        "В plan_version есть записи без технического кода, а однозначного правила вывода "
        "кода из названия нет. Задайте коды вручную и повторите миграцию. Записи: " + listing
    )


def upgrade() -> None:
    # 1. Отдельный технический источник для исторических данных (D32).
    op.drop_constraint(op.f(SOURCE_SYSTEM_CONSTRAINT), "import_batch", type_="check")
    op.create_check_constraint(
        op.f(SOURCE_SYSTEM_CONSTRAINT),
        "import_batch",
        _values_check("source_system", SOURCE_SYSTEMS_AFTER),
    )

    # 2. Стабильный код версии плана (D33). Уникальность — в пределах года, как и у имени.
    op.add_column("plan_version", sa.Column("code", sa.String(length=64), nullable=True))
    _require_codes_for_existing_versions()
    op.alter_column("plan_version", "code", nullable=False)
    op.create_unique_constraint(op.f(PLAN_VERSION_CODE_UNIQUE), "plan_version", ["year", "code"])
    op.create_check_constraint(op.f(PLAN_VERSION_CODE_FORMAT), "plan_version", CODE_FORMAT)

    # 3. Структурированное происхождение начального остатка (D35).
    op.add_column(
        "fact_opening_balance", sa.Column("source_ref", sa.String(length=255), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("fact_opening_balance", "source_ref")
    op.drop_constraint(op.f(PLAN_VERSION_CODE_FORMAT), "plan_version", type_="check")
    op.drop_constraint(op.f(PLAN_VERSION_CODE_UNIQUE), "plan_version", type_="unique")
    op.drop_column("plan_version", "code")
    # Откат отклонит данные, если уже существуют батчи с source_system = LEGACY_NOVA:
    # такие загрузки нужно удалить до downgrade. Значения молча не подменяются.
    op.drop_constraint(op.f(SOURCE_SYSTEM_CONSTRAINT), "import_batch", type_="check")
    op.create_check_constraint(
        op.f(SOURCE_SYSTEM_CONSTRAINT),
        "import_batch",
        _values_check("source_system", SOURCE_SYSTEMS_BEFORE),
    )
