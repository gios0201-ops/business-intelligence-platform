# Modified for the Nova BI demo edition. See NOTICE.
"""Финансовый факт, план, начальный остаток и маппинг статей внешних источников."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, values_check

SITE_SOURCES = ("ORIGIN", "CATEGORY_DEFAULT", "EXPLICIT")
MAPPING_SOURCE_SYSTEMS = ("CF_RF", "1C_BUH", "1C_ZUP")

# Инвариант D15: отчётный период = месяц даты операции + сдвиг «Отнести к» с переходом года.
# Сам сдвиг вычисляет сервис импорта; ограничение только не допускает рассогласования.
PERIOD_MATCHES_SHIFT = (
    "period_id = CASE "
    "WHEN EXTRACT(MONTH FROM operation_date)::int + shift_rule = 0 "
    "THEN (EXTRACT(YEAR FROM operation_date)::int - 1) * 100 + 12 "
    "WHEN EXTRACT(MONTH FROM operation_date)::int + shift_rule = 13 "
    "THEN (EXTRACT(YEAR FROM operation_date)::int + 1) * 100 + 1 "
    "ELSE EXTRACT(YEAR FROM operation_date)::int * 100 "
    "+ EXTRACT(MONTH FROM operation_date)::int + shift_rule END"
)

# Интервал действия правила маппинга: [valid_from, valid_to], valid_to IS NULL = без конца.
VALIDITY_RANGE = "daterange(valid_from, valid_to, '[]')"


class FactFinance(Base):
    """Строка финансового факта: запись реестра (шаблон «Факт», в будущем — операция источника)."""

    __tablename__ = "fact_finance"
    __table_args__ = (
        CheckConstraint("shift_rule IN (-1, 0, 1)", name="shift_rule"),
        CheckConstraint(PERIOD_MATCHES_SHIFT, name="period_matches_shift"),
        values_check("site_source", SITE_SOURCES, "site_source"),
        CheckConstraint("source_row IS NULL OR source_row > 0", name="source_row_positive"),
        Index("ix_fact_finance_batch_period", "import_batch_id", "period_id"),
        Index("ix_fact_finance_period_category", "period_id", "category_id"),
    )

    fact_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    # Отчётный (эффективный) период после сдвига; не заменяется датой операции.
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    operation_date: Mapped[date] = mapped_column(Date)
    shift_rule: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    site_id: Mapped[int] = mapped_column(ForeignKey("dim_site.site_id"))
    site_source: Mapped[str] = mapped_column(String(24))
    category_id: Mapped[int] = mapped_column(ForeignKey("dim_category.category_id"))
    amount_rub: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    # Lineage: сумма строки получена остаточным расчётом в источнике.
    is_residual: Mapped[bool] = mapped_column(Boolean, server_default=false())
    description: Mapped[str | None] = mapped_column(Text)
    source_row: Mapped[int | None] = mapped_column(Integer)
    source_ref: Mapped[str | None] = mapped_column(String(255))


class FactPlanFinance(Base):
    """Строка финансового плана. План доходов допускается на уровне группы (category_id NULL)."""

    __tablename__ = "fact_plan_finance"
    __table_args__ = (
        # Категория, если указана, обязана принадлежать группе строки.
        # MATCH SIMPLE: при category_id NULL ограничение не проверяется — строка уровня группы.
        ForeignKeyConstraint(
            ["category_id", "group_id"],
            ["dim_category.category_id", "dim_category.group_id"],
            name="fk_fact_plan_finance_category_group",
        ),
        UniqueConstraint(
            "import_batch_id",
            "period_id",
            "group_id",
            "category_id",
            "site_id",
            name="uq_fact_plan_finance_row",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_fact_plan_finance_version_period", "plan_version_id", "period_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    plan_version_id: Mapped[int] = mapped_column(ForeignKey("plan_version.plan_version_id"))
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    group_id: Mapped[int] = mapped_column(ForeignKey("dim_group.group_id"))
    category_id: Mapped[int | None] = mapped_column(BigInteger)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("dim_site.site_id"))
    amount_rub: Mapped[Decimal] = mapped_column(Numeric(18, 2))


class FactOpeningBalance(Base):
    """Остаток денежных средств на начало года (D14). Значения загружаются импортом."""

    __tablename__ = "fact_opening_balance"
    __table_args__ = (
        UniqueConstraint(
            "import_batch_id",
            "year",
            "site_id",
            name="uq_fact_opening_balance_row",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("EXTRACT(YEAR FROM balance_date)::int = year", name="date_matches_year"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    year: Mapped[int] = mapped_column(SmallInteger)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("dim_site.site_id"))
    balance_date: Mapped[date] = mapped_column(Date)
    amount_rub: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    is_confirmed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    comment: Mapped[str | None] = mapped_column(Text)
    # Структурированное происхождение значения (D35), например «NOVA:DEMO-1».
    # Цепочка до файла и SHA256 идёт через import_batch_id; comment остаётся свободным текстом.
    source_ref: Mapped[str | None] = mapped_column(String(255))


class MapSourceArticle(Base):
    """Правило перевода статьи внешнего источника (CF_РФ, 1С) в категорию BI (D3, AR-5).

    Импортом MVP не используется. Целостность интервалов обеспечивают exclusion-ограничения:
    статья без явного распределения в любой день сопоставлена ровно одной категории;
    распределение на несколько категорий — только через общий split_rule_code.
    """

    __tablename__ = "map_source_article"
    __table_args__ = (
        values_check("source_system", MAPPING_SOURCE_SYSTEMS, "source_system"),
        CheckConstraint("sign IN (-1, 1)", name="sign"),
        CheckConstraint("valid_to IS NULL OR valid_from <= valid_to", name="valid_range"),
        CheckConstraint(
            "(split_rule_code IS NULL AND share = 1) "
            "OR (split_rule_code IS NOT NULL AND share > 0 AND share < 1)",
            name="split_share",
        ),
        CheckConstraint(
            "split_rule_code IS NULL OR split_rule_note IS NOT NULL", name="split_note_required"
        ),
        CheckConstraint("NOT is_confirmed OR confirmed_at IS NOT NULL", name="confirmed_at"),
        # 1. Без распределения: одна статья — одна категория на любой день.
        ExcludeConstraint(
            ("source_system", "="),
            ("source_object", "="),
            ("source_code", "="),
            (literal_column(VALIDITY_RANGE), "&&"),
            name="ex_map_source_article_single",
            using="gist",
            where=text("split_rule_code IS NULL"),
        ),
        # 2. Пересекающиеся правила одной статьи обязаны относиться к одному распределению.
        ExcludeConstraint(
            ("source_system", "="),
            ("source_object", "="),
            ("source_code", "="),
            (literal_column(VALIDITY_RANGE), "&&"),
            (literal_column("coalesce(split_rule_code, '')"), "<>"),
            name="ex_map_source_article_split",
            using="gist",
        ),
        # 3. Одна и та же категория не повторяется для статьи в пересекающихся интервалах.
        ExcludeConstraint(
            ("source_system", "="),
            ("source_object", "="),
            ("source_code", "="),
            ("category_id", "="),
            (literal_column(VALIDITY_RANGE), "&&"),
            name="ex_map_source_article_category",
            using="gist",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source_system: Mapped[str] = mapped_column(String(16))
    source_object: Mapped[str] = mapped_column(String(100))
    source_code: Mapped[str] = mapped_column(String(64))
    source_name: Mapped[str | None] = mapped_column(String(500))
    source_parent_code: Mapped[str | None] = mapped_column(String(64))
    site_id: Mapped[int] = mapped_column(ForeignKey("dim_site.site_id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("dim_category.category_id"))
    sign: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    share: Mapped[Decimal] = mapped_column(Numeric(7, 6), server_default=text("1"))
    split_rule_code: Mapped[str | None] = mapped_column(String(64))
    split_rule_note: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
