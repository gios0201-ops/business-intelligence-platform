"""Численность персонала: план и факт."""

from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, values_check

HEADCOUNT_MEASURES = ("PLAN", "FACT")


class FactHeadcount(Base):
    """Значение численности группы персонала за месяц.

    value IS NULL — значение не предоставлено; 0 — явно загруженный ноль (NULL ≠ 0).
    numeric, а не float: возможны средние и доли ставки без ошибок округления.
    """

    __tablename__ = "fact_headcount"
    __table_args__ = (
        UniqueConstraint(
            "import_batch_id",
            "period_id",
            "personnel_group_id",
            "measure",
            name="uq_fact_headcount_row",
        ),
        values_check("measure", HEADCOUNT_MEASURES, "measure"),
        CheckConstraint("value IS NULL OR value >= 0", name="value_non_negative"),
        Index("ix_fact_headcount_period_group", "period_id", "personnel_group_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    personnel_group_id: Mapped[int] = mapped_column(
        ForeignKey("dim_personnel_group.personnel_group_id")
    )
    measure: Mapped[str] = mapped_column(String(8))
    value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    source_ref: Mapped[str | None] = mapped_column(String(255))
