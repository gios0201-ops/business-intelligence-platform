"""extensions and dimensions

Revision ID: 0001
Revises:
Create Date: 2026-09-11

Расширения и справочники: периоды, площадки, группы, категории, группы персонала,
статьи лимитов, версии плана. Колонки-ссылки на app_user создаются здесь без внешних
ключей — сами ключи добавляет миграция 0006 (таблица пользователей создаётся позже).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # btree_gist нужен exclusion-ограничениям маппингов (0003, 0005): операторы = и <>
    # для скалярных типов внутри gist-индекса. Без него ограничения создать нельзя.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    op.create_table(
        "dim_site",
        sa.Column("site_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z][A-Z0-9_]*$'", name=op.f("ck_dim_site_code_format")),
        sa.PrimaryKeyConstraint("site_id", name=op.f("pk_dim_site")),
        sa.UniqueConstraint("code", name=op.f("uq_dim_site_code")),
    )
    op.create_table(
        "dim_group",
        sa.Column("group_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z][A-Z0-9_]*$'", name=op.f("ck_dim_group_code_format")),
        sa.CheckConstraint("kind IN ('income', 'expense')", name=op.f("ck_dim_group_kind")),
        sa.PrimaryKeyConstraint("group_id", name=op.f("pk_dim_group")),
        sa.UniqueConstraint("code", name=op.f("uq_dim_group_code")),
    )
    op.create_table(
        "dim_category",
        sa.Column("category_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_residual", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("default_site_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("code ~ '^[A-Z][A-Z0-9_]*$'", name=op.f("ck_dim_category_code_format")),
        sa.ForeignKeyConstraint(
            ["default_site_id"], ["dim_site.site_id"], name=op.f("fk_dim_category_default_site_id")
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["dim_group.group_id"], name=op.f("fk_dim_category_group_id")
        ),
        sa.PrimaryKeyConstraint("category_id", name=op.f("pk_dim_category")),
        sa.UniqueConstraint("category_id", "group_id", name="uq_dim_category_id_group"),
        sa.UniqueConstraint("code", name=op.f("uq_dim_category_code")),
        sa.UniqueConstraint("group_id", "name", name="uq_dim_category_group_name"),
    )
    op.create_table(
        "dim_period",
        sa.Column("period_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("quarter", sa.SmallInteger(), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column("month_name", sa.String(length=20), nullable=False),
        sa.Column("month_short", sa.String(length=10), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.CheckConstraint(
            "end_date = (start_date + interval '1 month' - interval '1 day')::date",
            name=op.f("ck_dim_period_end_date_last_day"),
        ),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name=op.f("ck_dim_period_month_range")),
        sa.CheckConstraint(
            "period_id = year * 100 + month", name=op.f("ck_dim_period_period_id_format")
        ),
        sa.CheckConstraint(
            "quarter = (month - 1) / 3 + 1", name=op.f("ck_dim_period_quarter_matches_month")
        ),
        sa.CheckConstraint("quarter BETWEEN 1 AND 4", name=op.f("ck_dim_period_quarter_range")),
        sa.CheckConstraint(
            "start_date = make_date(year, month, 1)",
            name=op.f("ck_dim_period_start_date_first_day"),
        ),
        sa.CheckConstraint("year BETWEEN 2000 AND 2100", name=op.f("ck_dim_period_year_range")),
        sa.PrimaryKeyConstraint("period_id", name=op.f("pk_dim_period")),
        sa.UniqueConstraint("year", "month", name="uq_dim_period_year_month"),
    )
    op.create_table(
        "dim_personnel_group",
        sa.Column("personnel_group_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("parent_id", sa.BigInteger(), nullable=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "code ~ '^[A-Z][A-Z0-9_]*$'", name=op.f("ck_dim_personnel_group_code_format")
        ),
        sa.CheckConstraint(
            "parent_id IS NULL OR parent_id <> personnel_group_id",
            name=op.f("ck_dim_personnel_group_not_own_parent"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["dim_personnel_group.personnel_group_id"],
            name=op.f("fk_dim_personnel_group_parent_id"),
        ),
        sa.PrimaryKeyConstraint("personnel_group_id", name=op.f("pk_dim_personnel_group")),
        sa.UniqueConstraint("code", name=op.f("uq_dim_personnel_group_code")),
    )
    op.create_table(
        "dim_limit_article",
        sa.Column("limit_article_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("section", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "code ~ '^[A-Z][A-Z0-9_]*$'", name=op.f("ck_dim_limit_article_code_format")
        ),
        sa.CheckConstraint(
            "section IN ('PERSONNEL', 'TMC', 'SUBCONTRACT')",
            name=op.f("ck_dim_limit_article_section"),
        ),
        sa.PrimaryKeyConstraint("limit_article_id", name=op.f("pk_dim_limit_article")),
        sa.UniqueConstraint("code", name=op.f("uq_dim_limit_article_code")),
    )
    op.create_table(
        "plan_version",
        sa.Column("plan_version_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("source_note", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'DRAFT'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'ARCHIVED')", name=op.f("ck_plan_version_status")
        ),
        sa.CheckConstraint("year BETWEEN 2000 AND 2100", name=op.f("ck_plan_version_year_range")),
        sa.PrimaryKeyConstraint("plan_version_id", name=op.f("pk_plan_version")),
        sa.UniqueConstraint("year", "name", name="uq_plan_version_year_name"),
    )
    # Не больше одной ACTIVE версии плана на год.
    op.create_index(
        "uq_plan_version_active_year",
        "plan_version",
        ["year"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_plan_version_active_year",
        table_name="plan_version",
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )
    op.drop_table("plan_version")
    op.drop_table("dim_limit_article")
    op.drop_table("dim_personnel_group")
    op.drop_table("dim_period")
    op.drop_table("dim_category")
    op.drop_table("dim_group")
    op.drop_table("dim_site")
    # Расширение создано этой миграцией; в выделенной БД проекта его удаление безопасно.
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
