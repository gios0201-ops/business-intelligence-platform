"""budget limits

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-11

Лимиты: входные значения, временный снимок факта года (MVP, не источник истины)
и маппинг статей лимитов на категории. Exclusion-ограничения требуют btree_gist (0001).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fact_limit_input",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("limit_article_id", sa.BigInteger(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("budget_rub", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("gge_current_limit_rub", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("historical_actual_rub", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("historical_actual_as_of", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_limit_input_import_batch_id"),
        ),
        sa.ForeignKeyConstraint(
            ["limit_article_id"],
            ["dim_limit_article.limit_article_id"],
            name=op.f("fk_fact_limit_input_limit_article_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_limit_input")),
        sa.UniqueConstraint("import_batch_id", "limit_article_id", name="uq_fact_limit_input_row"),
    )
    op.create_table(
        "fact_limit_actual_snapshot",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("limit_article_id", sa.BigInteger(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("actual_year_rub", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.CheckConstraint(
            "year BETWEEN 2000 AND 2100", name=op.f("ck_fact_limit_actual_snapshot_year_range")
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_limit_actual_snapshot_import_batch_id"),
        ),
        sa.ForeignKeyConstraint(
            ["limit_article_id"],
            ["dim_limit_article.limit_article_id"],
            name=op.f("fk_fact_limit_actual_snapshot_limit_article_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_limit_actual_snapshot")),
        sa.UniqueConstraint(
            "import_batch_id", "limit_article_id", name="uq_fact_limit_actual_snapshot_row"
        ),
        comment="TEMPORARY MVP snapshot of limit actuals; not a source of truth (AR-3)",
    )
    op.create_table(
        "map_limit_article_category",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("limit_article_id", sa.BigInteger(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("site_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "share", sa.Numeric(precision=7, scale=6), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("confirmed_by", sa.BigInteger(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        # Категория целиком (share = 1) не входит одновременно в две статьи лимитов.
        postgresql.ExcludeConstraint(
            (sa.column("category_id"), "="),
            (sa.literal_column("coalesce(site_id, 0)"), "="),
            (sa.literal_column("daterange(valid_from, valid_to, '[]')"), "&&"),
            where=sa.text("share = 1"),
            using="gist",
            name="ex_map_limit_article_category_full",
        ),
        # Одна и та же категория не повторяется в статье в пересекающихся интервалах.
        postgresql.ExcludeConstraint(
            (sa.column("limit_article_id"), "="),
            (sa.column("category_id"), "="),
            (sa.literal_column("coalesce(site_id, 0)"), "="),
            (sa.literal_column("daterange(valid_from, valid_to, '[]')"), "&&"),
            using="gist",
            name="ex_map_limit_article_category_dup",
        ),
        sa.CheckConstraint(
            "NOT is_confirmed OR confirmed_at IS NOT NULL",
            name=op.f("ck_map_limit_article_category_confirmed_at"),
        ),
        sa.CheckConstraint(
            "share > 0 AND share <= 1", name=op.f("ck_map_limit_article_category_share_range")
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_from <= valid_to",
            name=op.f("ck_map_limit_article_category_valid_range"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["dim_category.category_id"],
            name=op.f("fk_map_limit_article_category_category_id"),
        ),
        sa.ForeignKeyConstraint(
            ["limit_article_id"],
            ["dim_limit_article.limit_article_id"],
            name=op.f("fk_map_limit_article_category_limit_article_id"),
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["dim_site.site_id"], name=op.f("fk_map_limit_article_category_site_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_map_limit_article_category")),
    )


def downgrade() -> None:
    op.drop_table("map_limit_article_category")
    op.drop_table("fact_limit_actual_snapshot")
    op.drop_table("fact_limit_input")
