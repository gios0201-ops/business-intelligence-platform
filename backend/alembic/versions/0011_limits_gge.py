# Modified for the Nova BI demo edition. See NOTICE.
"""limits gge groups, new limit articles, confirmed article mapping

Revision ID: 0011
Revises: 0010
Create Date: 2026-09-21

Фаза 2.3B, лимиты и ГГЭ:

* `dim_limit_article.section` принимает `OTHER` — блок «Прочее» листа «Лимиты» (D115);
* `dim_gge_group` — группы лимитов ГГЭ; `dim_limit_article.gge_group_id` — членство статьи
  в группе (один лимит ГГЭ покрывает несколько статей, D115);
* `fact_gge_limit_input` — лимит ГГЭ группы в загрузке `LIMITS_INPUT` v2 с корректировкой и
  её комментарием (D117). Версионирование — существующее: строки принадлежат батчу, активность
  определяет `dataset_version_active`;
* три новые статьи листа «Лимиты» v4, их маппинг на категории и подтверждение маппинга всех
  19 статей (D114): факт лимита будет считаться из `fact_finance` по подтверждённому маппингу.

Сумм лимитов, бюджетов и ГГЭ здесь нет: они приходят загрузкой `LIMITS_INPUT`.
Членство «Аренда офиса и склада» в группе накладных расходов — допущение аудита фазы 2.3
(объединённые ячейки и условие формулы источника), а не отдельный ответ бизнеса (D115).

Downgrade не удаляет загруженные данные молча: если в `fact_gge_limit_input` есть строки или
загрузки ссылаются на новые статьи, миграция останавливается с объяснением.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SECTION_CONSTRAINT = "ck_dim_limit_article_section"
SECTIONS_BEFORE = ("PERSONNEL", "TMC", "SUBCONTRACT")
SECTIONS_AFTER = ("PERSONNEL", "TMC", "SUBCONTRACT", "OTHER")
CODE_FORMAT = "code ~ '^[A-Z][A-Z0-9_]*$'"

GGE_GROUPS = (
    ("DIRECT_LABOR_NTH", "ФОТ прямого персонала Север", 1),
    ("OVERHEAD", "Накладные расходы", 2),
    ("MATERIALS", "Материалы", 3),
    ("EQUIPMENT", "Оборудование", 4),
    ("PIR", "ПИР", 5),
    ("MACHINE_OPERATION", "Эксплуатация машин", 6),
)

# Новые статьи листа «Лимиты» v4 (выделены источником зелёным). Коды повторяют коды
# категорий, как у существующих статей; «Транспортные услуги» — агрегат трёх категорий.
NEW_ARTICLES = (
    ("PERSONNEL", "OFFICE_RENT", "Аренда офиса и склада", 13),
    ("OTHER", "TRANSPORT_SERVICES", "Транспортные услуги", 18),
    ("OTHER", "SCAFFOLD_RENT", "Аренда лесов", 19),
)
# Порядок статей повторяет лист «Лимиты» v4: новые статьи встают на свои места.
SORT_ORDER_BEFORE = {
    "MATERIALS": 13,
    "EQUIPMENT": 14,
    "SUBCONTRACT_SMR": 15,
    "SUBCONTRACT_PIR": 16,
}
SORT_ORDER_AFTER = {
    "MATERIALS": 14,
    "EQUIPMENT": 15,
    "SUBCONTRACT_SMR": 16,
    "SUBCONTRACT_PIR": 17,
}

GGE_MEMBERSHIP = {
    "DIRECT_LABOR_NTH": ("SALARY_NTH", "SOCIAL_INS_NTH"),
    "OVERHEAD": (
        "SALARY_CTR",
        "SOCIAL_INS_CTR",
        "CATERING",
        "ACCOMMODATION",
        "APARTMENT_RENT",
        "PATENTS",
        "MEDICINE",
        "PPE",
        "AIR_TICKETS",
        "WORKER_TRANSPORT",
        # Допущение аудита фазы 2.3 (D115), не ответ бизнеса.
        "OFFICE_RENT",
    ),
    "MATERIALS": ("MATERIALS",),
    "EQUIPMENT": ("EQUIPMENT",),
    "PIR": ("SUBCONTRACT_PIR",),
    "MACHINE_OPERATION": ("TRANSPORT_SERVICES",),
}

NEW_MAPPINGS = (
    ("OFFICE_RENT", "OFFICE_RENT"),
    ("TRANSPORT_SERVICES", "SPECIAL_MACHINERY"),
    ("TRANSPORT_SERVICES", "SPARE_PARTS"),
    ("TRANSPORT_SERVICES", "FUEL"),
    ("SCAFFOLD_RENT", "SCAFFOLD_RENT"),
)
MAPPING_VALID_FROM = "2026-01-01"

ORIGINAL_ARTICLES = (
    "SALARY_NTH",
    "SOCIAL_INS_NTH",
    "SALARY_CTR",
    "SOCIAL_INS_CTR",
    "CATERING",
    "ACCOMMODATION",
    "APARTMENT_RENT",
    "PATENTS",
    "MEDICINE",
    "PPE",
    "AIR_TICKETS",
    "WORKER_TRANSPORT",
    "MATERIALS",
    "EQUIPMENT",
    "SUBCONTRACT_SMR",
    "SUBCONTRACT_PIR",
)
ALL_ARTICLES = ORIGINAL_ARTICLES + tuple(code for _, code, _, _ in NEW_ARTICLES)
NEW_ARTICLE_CODES = tuple(code for _, code, _, _ in NEW_ARTICLES)


def _values_check(column: str, values: Sequence[str]) -> str:
    allowed = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({allowed})"


def _replace_section_check(values: Sequence[str]) -> None:
    op.drop_constraint(op.f(SECTION_CONSTRAINT), "dim_limit_article", type_="check")
    op.create_check_constraint(
        op.f(SECTION_CONSTRAINT), "dim_limit_article", _values_check("section", values)
    )


def _create_schema() -> None:
    _replace_section_check(SECTIONS_AFTER)
    op.create_table(
        "dim_gge_group",
        sa.Column("gge_group_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(CODE_FORMAT, name=op.f("ck_dim_gge_group_code_format")),
        sa.PrimaryKeyConstraint("gge_group_id", name=op.f("pk_dim_gge_group")),
        sa.UniqueConstraint("code", name=op.f("uq_dim_gge_group_code")),
        sa.UniqueConstraint("name", name=op.f("uq_dim_gge_group_name")),
    )
    op.add_column("dim_limit_article", sa.Column("gge_group_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_dim_limit_article_gge_group_id"),
        "dim_limit_article",
        "dim_gge_group",
        ["gge_group_id"],
        ["gge_group_id"],
    )
    op.create_table(
        "fact_gge_limit_input",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("gge_group_id", sa.BigInteger(), nullable=False),
        sa.Column("gge_current_limit_rub", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("adjustment_rub", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("adjustment_note", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "gge_current_limit_rub > 0", name=op.f("ck_fact_gge_limit_input_limit_positive")
        ),
        sa.ForeignKeyConstraint(
            ["gge_group_id"],
            ["dim_gge_group.gge_group_id"],
            name=op.f("fk_fact_gge_limit_input_gge_group_id"),
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batch.batch_id"],
            name=op.f("fk_fact_gge_limit_input_import_batch_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fact_gge_limit_input")),
        sa.UniqueConstraint("import_batch_id", "gge_group_id", name="uq_fact_gge_limit_input_row"),
    )


def _seed(connection: sa.Connection) -> None:
    connection.execute(
        sa.text(
            "INSERT INTO dim_gge_group (code, name, sort_order) VALUES (:code, :name, :sort_order) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        [{"code": code, "name": name, "sort_order": order} for code, name, order in GGE_GROUPS],
    )
    connection.execute(
        sa.text("UPDATE dim_limit_article SET sort_order = :sort_order WHERE code = :code"),
        [{"code": code, "sort_order": order} for code, order in SORT_ORDER_AFTER.items()],
    )
    connection.execute(
        sa.text(
            "INSERT INTO dim_limit_article (section, code, name, sort_order) "
            "VALUES (:section, :code, :name, :sort_order) ON CONFLICT (code) DO NOTHING"
        ),
        [
            {"section": section, "code": code, "name": name, "sort_order": order}
            for section, code, name, order in NEW_ARTICLES
        ],
    )
    connection.execute(
        sa.text(
            "UPDATE dim_limit_article a SET gge_group_id = g.gge_group_id "
            "FROM dim_gge_group g WHERE g.code = :group_code AND a.code = :article_code"
        ),
        [
            {"group_code": group_code, "article_code": article_code}
            for group_code, articles in GGE_MEMBERSHIP.items()
            for article_code in articles
        ],
    )
    connection.execute(
        sa.text(
            "INSERT INTO map_limit_article_category "
            "(limit_article_id, category_id, valid_from, is_confirmed) "
            "SELECT a.limit_article_id, c.category_id, CAST(:valid_from AS date), false "
            "FROM dim_limit_article a JOIN dim_category c ON c.code = :category_code "
            "WHERE a.code = :article_code AND NOT EXISTS ("
            "  SELECT 1 FROM map_limit_article_category m "
            "  WHERE m.limit_article_id = a.limit_article_id AND m.category_id = c.category_id)"
        ),
        [
            {
                "article_code": article_code,
                "category_code": category_code,
                "valid_from": MAPPING_VALID_FROM,
            }
            for article_code, category_code in NEW_MAPPINGS
        ],
    )
    # D114: маппинг всех статей подтверждён формулами источника (факт 2026 по категориям
    # совпал с листом «Лимиты» v4 по 19 строкам) и ответом бизнеса о группах ГГЭ.
    connection.execute(
        sa.text(
            "UPDATE map_limit_article_category m SET is_confirmed = true, confirmed_at = now() "
            "FROM dim_limit_article a "
            "WHERE a.limit_article_id = m.limit_article_id AND a.code = ANY(:codes) "
            "  AND NOT m.is_confirmed"
        ),
        {"codes": list(ALL_ARTICLES)},
    )


def _verify(connection: sa.Connection) -> None:
    """Останавливает миграцию, если справочник категорий не дал ожидаемого маппинга."""
    rows = connection.execute(
        sa.text(
            "SELECT a.code, count(m.id) AS mapped, "
            "       count(m.id) FILTER (WHERE m.is_confirmed) AS confirmed "
            "FROM dim_limit_article a "
            "LEFT JOIN map_limit_article_category m ON m.limit_article_id = a.limit_article_id "
            "WHERE a.code = ANY(:codes) GROUP BY a.code"
        ),
        {"codes": list(ALL_ARTICLES)},
    ).all()
    found = {row.code: row for row in rows}
    problems = [
        code
        for code in ALL_ARTICLES
        if code not in found
        or found[code].mapped == 0
        or found[code].confirmed != found[code].mapped
    ]
    if problems:
        raise RuntimeError(
            "Статьи лимитов без подтверждённого маппинга на категории: "
            + ", ".join(problems)
            + ". Проверьте справочник категорий (миграция 0007) и повторите миграцию."
        )


def upgrade() -> None:
    _create_schema()
    connection = op.get_bind()
    _seed(connection)
    _verify(connection)


def _require_no_loaded_data(connection: sa.Connection) -> None:
    gge_rows = connection.execute(sa.text("SELECT count(*) FROM fact_gge_limit_input")).scalar_one()
    article_rows = connection.execute(
        sa.text(
            "SELECT count(*) FROM fact_limit_input f "
            "JOIN dim_limit_article a ON a.limit_article_id = f.limit_article_id "
            "WHERE a.code = ANY(:codes)"
        ),
        {"codes": list(NEW_ARTICLE_CODES)},
    ).scalar_one()
    if gge_rows or article_rows:
        raise RuntimeError(
            "Откат 0011 невозможен без потери данных: загружены лимиты ГГЭ "
            f"({gge_rows} строк) или значения новых статей ({article_rows} строк). "
            "Удалите эти загрузки осознанно и повторите откат."
        )


def downgrade() -> None:
    connection = op.get_bind()
    _require_no_loaded_data(connection)
    # До 0011 подтверждённых правил маппинга не было: возвращается исходное состояние.
    connection.execute(
        sa.text(
            "UPDATE map_limit_article_category m "
            "SET is_confirmed = false, confirmed_at = NULL, confirmed_by = NULL "
            "FROM dim_limit_article a "
            "WHERE a.limit_article_id = m.limit_article_id AND a.code = ANY(:codes)"
        ),
        {"codes": list(ORIGINAL_ARTICLES)},
    )
    connection.execute(
        sa.text(
            "DELETE FROM map_limit_article_category m USING dim_limit_article a "
            "WHERE a.limit_article_id = m.limit_article_id AND a.code = ANY(:codes)"
        ),
        {"codes": list(NEW_ARTICLE_CODES)},
    )
    connection.execute(
        sa.text("DELETE FROM dim_limit_article WHERE code = ANY(:codes)"),
        {"codes": list(NEW_ARTICLE_CODES)},
    )
    connection.execute(
        sa.text("UPDATE dim_limit_article SET sort_order = :sort_order WHERE code = :code"),
        [{"code": code, "sort_order": order} for code, order in SORT_ORDER_BEFORE.items()],
    )
    op.drop_table("fact_gge_limit_input")
    op.drop_constraint(
        op.f("fk_dim_limit_article_gge_group_id"), "dim_limit_article", type_="foreignkey"
    )
    op.drop_column("dim_limit_article", "gge_group_id")
    op.drop_table("dim_gge_group")
    _replace_section_check(SECTIONS_BEFORE)
