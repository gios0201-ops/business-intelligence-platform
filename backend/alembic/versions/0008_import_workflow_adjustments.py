"""import workflow adjustments

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-12

Единица COUNT для наборов численности (D27): шаблоны HEADCOUNT_PLAN и HEADCOUNT_FACT
заполняются в людях, а не в деньгах, поэтому батч таких загрузок получает unit = COUNT.

Бизнес-модель не меняется: расширяется только перечень допустимых значений
import_batch.unit. Других изменений схемы для workflow этапа 4B.1 не потребовалось —
storage_key хранится в существующей колонке import_batch.stored_path.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT_NAME = "ck_import_batch_unit"
UNITS_BEFORE = ("RUB", "MLN_RUB")
UNITS_AFTER = ("RUB", "MLN_RUB", "COUNT")


def _unit_check(values: Sequence[str]) -> str:
    allowed = ", ".join(f"'{value}'" for value in values)
    return f"unit IN ({allowed})"


def upgrade() -> None:
    # op.f: имя ограничения уже полное, соглашение об именах к нему применять не нужно.
    op.drop_constraint(op.f(CONSTRAINT_NAME), "import_batch", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT_NAME), "import_batch", _unit_check(UNITS_AFTER))


def downgrade() -> None:
    # Откат невозможен, если уже существуют батчи с unit = COUNT: их нужно удалить или
    # перевести в допустимую единицу до downgrade. Данные молча не изменяются.
    op.drop_constraint(op.f(CONSTRAINT_NAME), "import_batch", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT_NAME), "import_batch", _unit_check(UNITS_BEFORE))
