"""headcount facts

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-11

Численность: план и факт по группам персонала. value допускает NULL —
отсутствие значения и явный ноль различаются.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fact_headcount",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("personnel_group_id", sa.BigInteger(), nullable=False),
        sa.Column("measure", sa.String(length=8), nullable=False),
        # numeric, а не float: средние значения и доли ставки без ошибок округления.
        sa.Column("value", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("source_ref", sa.String(length=255), nullable=True),
        sa.CheckConstraint("measure IN ('PLAN', 'FACT')", name=op.f("ck_fact_headcount_measure")),
        sa.CheckConstraint(
            "value IS NULL OR value >= 0", name=op.f("ck_fact_headcount_value_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_headcount_import_batch_id"),
        ),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_fact_headcount_period_id")
        ),
        sa.ForeignKeyConstraint(
            ["personnel_group_id"],
            ["dim_personnel_group.personnel_group_id"],
            name=op.f("fk_fact_headcount_personnel_group_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_headcount")),
        sa.UniqueConstraint(
            "import_batch_id",
            "period_id",
            "personnel_group_id",
            "measure",
            name="uq_fact_headcount_row",
        ),
    )
    op.create_index(
        "ix_fact_headcount_period_group",
        "fact_headcount",
        ["period_id", "personnel_group_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_fact_headcount_period_group", table_name="fact_headcount")
    op.drop_table("fact_headcount")
