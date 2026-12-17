"""finance fact, plan, opening balance and source mapping

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-11

Финансовый факт, план, начальный остаток и маппинг статей внешних источников.
Exclusion-ограничения маппинга требуют btree_gist (создано в 0001).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fact_finance",
        sa.Column("fact_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        # Отчётный период после сдвига «Отнести к»; дата операции его не заменяет.
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("operation_date", sa.Date(), nullable=False),
        sa.Column("shift_rule", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("site_source", sa.String(length=24), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("amount_rub", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("is_residual", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_row", sa.Integer(), nullable=True),
        sa.Column("source_ref", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "site_source IN ('ORIGIN', 'CATEGORY_DEFAULT', 'EXPLICIT')",
            name=op.f("ck_fact_finance_site_source"),
        ),
        # Инвариант D15: период = месяц даты операции + сдвиг, с переходом через год.
        sa.CheckConstraint(
            "period_id = CASE WHEN EXTRACT(MONTH FROM operation_date)::int + shift_rule = 0 THEN (EXTRACT(YEAR FROM operation_date)::int - 1) * 100 + 12 WHEN EXTRACT(MONTH FROM operation_date)::int + shift_rule = 13 THEN (EXTRACT(YEAR FROM operation_date)::int + 1) * 100 + 1 ELSE EXTRACT(YEAR FROM operation_date)::int * 100 + EXTRACT(MONTH FROM operation_date)::int + shift_rule END",
            name=op.f("ck_fact_finance_period_matches_shift"),
        ),
        sa.CheckConstraint("shift_rule IN (-1, 0, 1)", name=op.f("ck_fact_finance_shift_rule")),
        sa.CheckConstraint(
            "source_row IS NULL OR source_row > 0", name=op.f("ck_fact_finance_source_row_positive")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["dim_category.category_id"], name=op.f("fk_fact_finance_category_id")
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_finance_import_batch_id"),
        ),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_fact_finance_period_id")
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["dim_site.site_id"], name=op.f("fk_fact_finance_site_id")
        ),
        sa.PrimaryKeyConstraint("fact_id", name=op.f("pk_fact_finance")),
    )
    op.create_index(
        "ix_fact_finance_batch_period",
        "fact_finance",
        ["import_batch_id", "period_id"],
        unique=False,
    )
    op.create_index(
        "ix_fact_finance_period_category",
        "fact_finance",
        ["period_id", "category_id"],
        unique=False,
    )
    op.create_table(
        "fact_plan_finance",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("plan_version_id", sa.BigInteger(), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        # NULL = строка плана уровня группы (план доходов, D9).
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("site_id", sa.BigInteger(), nullable=True),
        sa.Column("amount_rub", sa.Numeric(precision=18, scale=2), nullable=False),
        # MATCH SIMPLE: при category_id IS NULL составной ключ не проверяется.
        sa.ForeignKeyConstraint(
            ["category_id", "group_id"],
            ["dim_category.category_id", "dim_category.group_id"],
            name="fk_fact_plan_finance_category_group",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["dim_group.group_id"], name=op.f("fk_fact_plan_finance_group_id")
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_plan_finance_import_batch_id"),
        ),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_fact_plan_finance_period_id")
        ),
        sa.ForeignKeyConstraint(
            ["plan_version_id"],
            ["plan_version.plan_version_id"],
            name=op.f("fk_fact_plan_finance_plan_version_id"),
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["dim_site.site_id"], name=op.f("fk_fact_plan_finance_site_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_plan_finance")),
        sa.UniqueConstraint(
            "import_batch_id",
            "period_id",
            "group_id",
            "category_id",
            "site_id",
            name="uq_fact_plan_finance_row",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        "ix_fact_plan_finance_version_period",
        "fact_plan_finance",
        ["plan_version_id", "period_id"],
        unique=False,
    )
    op.create_table(
        "fact_opening_balance",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("site_id", sa.BigInteger(), nullable=True),
        sa.Column("balance_date", sa.Date(), nullable=False),
        sa.Column("amount_rub", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "EXTRACT(YEAR FROM balance_date)::int = year",
            name=op.f("ck_fact_opening_balance_date_matches_year"),
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_opening_balance_import_batch_id"),
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["dim_site.site_id"], name=op.f("fk_fact_opening_balance_site_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_opening_balance")),
        sa.UniqueConstraint(
            "import_batch_id",
            "year",
            "site_id",
            name="uq_fact_opening_balance_row",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "map_source_article",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("source_system", sa.String(length=16), nullable=False),
        sa.Column("source_object", sa.String(length=100), nullable=False),
        sa.Column("source_code", sa.String(length=64), nullable=False),
        sa.Column("source_name", sa.String(length=500), nullable=True),
        sa.Column("source_parent_code", sa.String(length=64), nullable=True),
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("sign", sa.SmallInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "share", sa.Numeric(precision=7, scale=6), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("split_rule_code", sa.String(length=64), nullable=True),
        sa.Column("split_rule_note", sa.Text(), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("confirmed_by", sa.BigInteger(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        # Одна и та же категория не повторяется для статьи в пересекающихся интервалах.
        postgresql.ExcludeConstraint(
            (sa.column("source_system"), "="),
            (sa.column("source_object"), "="),
            (sa.column("source_code"), "="),
            (sa.column("category_id"), "="),
            (sa.literal_column("daterange(valid_from, valid_to, '[]')"), "&&"),
            using="gist",
            name="ex_map_source_article_category",
        ),
        # Пересекающиеся правила одной статьи обязаны относиться к одному распределению.
        postgresql.ExcludeConstraint(
            (sa.column("source_system"), "="),
            (sa.column("source_object"), "="),
            (sa.column("source_code"), "="),
            (sa.literal_column("daterange(valid_from, valid_to, '[]')"), "&&"),
            (sa.literal_column("coalesce(split_rule_code, '')"), "<>"),
            using="gist",
            name="ex_map_source_article_split",
        ),
        # Без явного распределения статья сопоставлена ровно одной категории.
        postgresql.ExcludeConstraint(
            (sa.column("source_system"), "="),
            (sa.column("source_object"), "="),
            (sa.column("source_code"), "="),
            (sa.literal_column("daterange(valid_from, valid_to, '[]')"), "&&"),
            where=sa.text("split_rule_code IS NULL"),
            using="gist",
            name="ex_map_source_article_single",
        ),
        sa.CheckConstraint(
            "source_system IN ('CF_RF', '1C_BUH', '1C_ZUP')",
            name=op.f("ck_map_source_article_source_system"),
        ),
        sa.CheckConstraint(
            "(split_rule_code IS NULL AND share = 1) OR (split_rule_code IS NOT NULL AND share > 0 AND share < 1)",
            name=op.f("ck_map_source_article_split_share"),
        ),
        sa.CheckConstraint(
            "NOT is_confirmed OR confirmed_at IS NOT NULL",
            name=op.f("ck_map_source_article_confirmed_at"),
        ),
        sa.CheckConstraint("sign IN (-1, 1)", name=op.f("ck_map_source_article_sign")),
        sa.CheckConstraint(
            "split_rule_code IS NULL OR split_rule_note IS NOT NULL",
            name=op.f("ck_map_source_article_split_note_required"),
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_from <= valid_to",
            name=op.f("ck_map_source_article_valid_range"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["dim_category.category_id"],
            name=op.f("fk_map_source_article_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["dim_site.site_id"], name=op.f("fk_map_source_article_site_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_map_source_article")),
    )


def downgrade() -> None:
    op.drop_table("map_source_article")
    op.drop_table("fact_opening_balance")
    op.drop_index("ix_fact_plan_finance_version_period", table_name="fact_plan_finance")
    op.drop_table("fact_plan_finance")
    op.drop_index("ix_fact_finance_period_category", table_name="fact_finance")
    op.drop_index("ix_fact_finance_batch_period", table_name="fact_finance")
    op.drop_table("fact_finance")
