# Modified for the Nova BI demo edition. See NOTICE.
"""seed reference data

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-11

Справочные данные: периоды, площадки, группы и категории, группы персонала,
статьи лимитов, роли и системные настройки. Предварительный маппинг статей лимитов
загружается с is_confirmed = false и источником истины не является.

Персональных данных, email, паролей, сумм и бизнес-фактов здесь нет.
Функция seed_reference_data идемпотентна: повторный запуск не создаёт дублей.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import Connection

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Периоды для разработки. Схема не ограничена этим диапазоном: новые годы добавляются
# такой же миграцией с другими границами.
PERIOD_YEAR_FROM = 2025
PERIOD_YEAR_TO = 2027

MONTH_NAMES = (
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
)
MONTH_SHORT_NAMES = (
    "Янв",
    "Фев",
    "Мар",
    "Апр",
    "Май",
    "Июн",
    "Июл",
    "Авг",
    "Сен",
    "Окт",
    "Ноя",
    "Дек",
)

SITES = (
    {"code": "NTH", "name": "Завод Север", "sort_order": 1},
    {"code": "CTR", "name": "Центр", "sort_order": 2},
)

GROUPS = (
    {"code": "INCOME", "name": "Доход", "kind": "income", "sort_order": 1},
    {"code": "PAYROLL", "name": "ФОТ", "kind": "expense", "sort_order": 2},
    {"code": "PERSONNEL", "name": "Расходы по персоналу", "kind": "expense", "sort_order": 3},
    {"code": "PROJECT", "name": "Проект", "kind": "expense", "sort_order": 4},
    {"code": "OTHER", "name": "Прочие расходы", "kind": "expense", "sort_order": 5},
)

# (группа, код, название, порядок, площадка по умолчанию, статья-остаток)
CATEGORIES = (
    ("INCOME", "ADV_SMR", "Авансы_СМР", 1, "NTH", False),
    ("INCOME", "EXEC_SMR", "Выполнение_СМР", 2, "NTH", False),
    ("INCOME", "ADV_PIR", "Авансы_ПИР", 3, "NTH", False),
    ("INCOME", "EXEC_PIR", "Выполнение_ПИР", 4, "NTH", False),
    ("INCOME", "OTHER_INCOME", "Прочие доходы", 5, "NTH", False),
    ("PAYROLL", "SALARY", "Заработная плата + НДФЛ", 1, "NTH", False),
    ("PAYROLL", "SOCIAL_INS", "Страховые взносы", 2, "NTH", False),
    ("PAYROLL", "SALARY_CTR", "Заработная плата + НДФЛ Центр", 3, "CTR", False),
    ("PAYROLL", "SOCIAL_INS_CTR", "Страховые взносы Центр", 4, "CTR", False),
    ("PERSONNEL", "CATERING", "Услуги по организации питания", 1, "NTH", False),
    ("PERSONNEL", "ACCOMMODATION", "Услуги по проживанию", 2, "NTH", False),
    ("PERSONNEL", "APARTMENT_RENT", "Аренда квартир", 3, "NTH", False),
    ("PERSONNEL", "PATENTS", "Патенты", 4, "NTH", False),
    ("PERSONNEL", "MEDICINE", "Медицина", 5, "NTH", False),
    ("PERSONNEL", "PPE", "СИЗы", 6, "NTH", False),
    ("PERSONNEL", "AIR_TICKETS", "Авиабилеты", 7, "NTH", False),
    ("PERSONNEL", "WORKER_TRANSPORT", "Перевозка строителей", 8, "NTH", False),
    ("PERSONNEL", "PERSONNEL_OTHER", "Прочие расходы по персоналу", 9, "NTH", False),
    ("PROJECT", "MATERIALS", "Материалы", 1, "NTH", False),
    ("PROJECT", "EQUIPMENT", "Оборудование", 2, "NTH", False),
    ("PROJECT", "SUBCONTRACT_SMR", "Субподряд_СМР", 3, "NTH", False),
    ("PROJECT", "SUBCONTRACT_PIR", "Субподряд_ПИР", 4, "NTH", False),
    ("PROJECT", "SPECIAL_MACHINERY", "Услуги спец техники", 5, "NTH", False),
    ("PROJECT", "SPARE_PARTS", "Запасные части и обслуживание транспорта", 6, "NTH", False),
    ("PROJECT", "FUEL", "Топливо", 7, "NTH", False),
    ("PROJECT", "OFFICE_RENT", "Аренда офиса и склада", 8, "NTH", False),
    ("PROJECT", "ELECTRICITY", "Электроэнергия", 9, "NTH", False),
    ("PROJECT", "SCAFFOLD_RENT", "Аренда лесов", 10, "NTH", False),
    ("PROJECT", "SITE_MAINTENANCE", "Расходы на содержание офиса/площадки", 11, "NTH", False),
    ("OTHER", "LEASING", "Лизинг", 1, "NTH", False),
    ("OTHER", "VAT", "НДС", 2, "NTH", False),
    ("OTHER", "OTHER_EXPENSES", "Прочие расходы", 3, "NTH", True),
)

PERSONNEL_ROOTS = (
    {"code": "WORKERS", "name": "Рабочий персонал", "sort_order": 1},
    {"code": "RSIS", "name": "РСиС", "sort_order": 2},
)
PERSONNEL_CHILDREN = (
    {"parent_code": "WORKERS", "code": "WORKERS_BUILDERS", "name": "Строители", "sort_order": 1},
    {"parent_code": "WORKERS", "code": "WORKERS_DRIVERS", "name": "Водители", "sort_order": 2},
)

LIMIT_ARTICLES = (
    ("PERSONNEL", "SALARY_NTH", "Заработная плата + НДФЛ Север", 1),
    ("PERSONNEL", "SOCIAL_INS_NTH", "Страховые взносы Север", 2),
    ("PERSONNEL", "SALARY_CTR", "Заработная плата + НДФЛ Центр", 3),
    ("PERSONNEL", "SOCIAL_INS_CTR", "Страховые взносы Центр", 4),
    ("PERSONNEL", "CATERING", "Услуги по организации питания", 5),
    ("PERSONNEL", "ACCOMMODATION", "Услуги по проживанию", 6),
    ("PERSONNEL", "APARTMENT_RENT", "Аренда квартир", 7),
    ("PERSONNEL", "PATENTS", "Патенты", 8),
    ("PERSONNEL", "MEDICINE", "Медицина", 9),
    ("PERSONNEL", "PPE", "СИЗы", 10),
    ("PERSONNEL", "AIR_TICKETS", "Авиабилеты", 11),
    ("PERSONNEL", "WORKER_TRANSPORT", "Перевозка строителей", 12),
    ("TMC", "MATERIALS", "Материалы", 13),
    ("TMC", "EQUIPMENT", "Оборудование", 14),
    ("SUBCONTRACT", "SUBCONTRACT_SMR", "СМР", 15),
    ("SUBCONTRACT", "SUBCONTRACT_PIR", "ПИР", 16),
)

ROLES = (
    {"code": "USER", "name": "Пользователь"},
    {"code": "ADMIN", "name": "Администратор"},
)

SETTINGS = (
    {"key": "top_n", "value": 20, "description": "Размер Top-N в структуре расходов"},
    {
        "key": "headcount_dev_thresholds",
        "value": [0, 0.12, 0.24],
        "description": "Пороги подсветки отклонения численности",
    },
    {
        "key": "limit_remaining_warn_pct",
        "value": 0.1,
        "description": "Порог предупреждения об остатке лимита",
    },
)

# Предварительный маппинг статей лимитов на категории (восстановлен по листу «Лимиты»).
# Загружается с is_confirmed = false: бизнесом не подтверждён и в расчётах не используется.
LIMIT_ARTICLE_CATEGORIES = (
    ("SALARY_NTH", "SALARY"),
    ("SOCIAL_INS_NTH", "SOCIAL_INS"),
    ("SALARY_CTR", "SALARY_CTR"),
    ("SOCIAL_INS_CTR", "SOCIAL_INS_CTR"),
    ("CATERING", "CATERING"),
    ("ACCOMMODATION", "ACCOMMODATION"),
    ("APARTMENT_RENT", "APARTMENT_RENT"),
    ("PATENTS", "PATENTS"),
    ("MEDICINE", "MEDICINE"),
    ("PPE", "PPE"),
    ("AIR_TICKETS", "AIR_TICKETS"),
    ("WORKER_TRANSPORT", "WORKER_TRANSPORT"),
    ("MATERIALS", "MATERIALS"),
    ("EQUIPMENT", "EQUIPMENT"),
    ("SUBCONTRACT_SMR", "SUBCONTRACT_SMR"),
    ("SUBCONTRACT_PIR", "SUBCONTRACT_PIR"),
)
LIMIT_MAPPING_VALID_FROM = "2026-01-01"

INSERT_PERIODS = f"""
INSERT INTO dim_period
    (period_id, year, quarter, month, month_name, month_short, start_date, end_date)
SELECT EXTRACT(YEAR FROM d)::int * 100 + EXTRACT(MONTH FROM d)::int,
       EXTRACT(YEAR FROM d)::int,
       EXTRACT(QUARTER FROM d)::int,
       EXTRACT(MONTH FROM d)::int,
       (ARRAY[{", ".join(f"'{name}'" for name in MONTH_NAMES)}])[EXTRACT(MONTH FROM d)::int],
       (ARRAY[{", ".join(f"'{name}'" for name in MONTH_SHORT_NAMES)}])[EXTRACT(MONTH FROM d)::int],
       d::date,
       (d + interval '1 month' - interval '1 day')::date
FROM generate_series(
    make_date(:year_from, 1, 1)::timestamp,
    make_date(:year_to, 12, 1)::timestamp,
    interval '1 month'
) AS d
ON CONFLICT (period_id) DO NOTHING
"""

INSERT_SITE = """
INSERT INTO dim_site (code, name, sort_order) VALUES (:code, :name, :sort_order)
ON CONFLICT (code) DO NOTHING
"""

INSERT_GROUP = """
INSERT INTO dim_group (code, name, kind, sort_order)
VALUES (:code, :name, :kind, :sort_order)
ON CONFLICT (code) DO NOTHING
"""

INSERT_CATEGORY = """
INSERT INTO dim_category (group_id, code, name, sort_order, default_site_id, is_residual)
SELECT g.group_id, :code, :name, :sort_order, s.site_id, :is_residual
FROM dim_group g
LEFT JOIN dim_site s ON s.code = :site_code
WHERE g.code = :group_code
ON CONFLICT (code) DO NOTHING
"""

INSERT_PERSONNEL_ROOT = """
INSERT INTO dim_personnel_group (code, name, sort_order)
VALUES (:code, :name, :sort_order)
ON CONFLICT (code) DO NOTHING
"""

INSERT_PERSONNEL_CHILD = """
INSERT INTO dim_personnel_group (parent_id, code, name, sort_order)
SELECT p.personnel_group_id, :code, :name, :sort_order
FROM dim_personnel_group p
WHERE p.code = :parent_code
ON CONFLICT (code) DO NOTHING
"""

INSERT_LIMIT_ARTICLE = """
INSERT INTO dim_limit_article (section, code, name, sort_order)
VALUES (:section, :code, :name, :sort_order)
ON CONFLICT (code) DO NOTHING
"""

INSERT_ROLE = """
INSERT INTO role (code, name) VALUES (:code, :name)
ON CONFLICT (code) DO NOTHING
"""

INSERT_SETTING = """
INSERT INTO app_setting (key, value, description)
VALUES (:key, CAST(:value AS jsonb), :description)
ON CONFLICT (key) DO NOTHING
"""

INSERT_LIMIT_MAPPING = """
INSERT INTO map_limit_article_category (limit_article_id, category_id, valid_from, is_confirmed)
SELECT a.limit_article_id, c.category_id, CAST(:valid_from AS date), false
FROM dim_limit_article a
JOIN dim_category c ON c.code = :category_code
WHERE a.code = :article_code
  AND NOT EXISTS (
      SELECT 1 FROM map_limit_article_category m
      WHERE m.limit_article_id = a.limit_article_id AND m.category_id = c.category_id
  )
"""


def seed_reference_data(connection: Connection) -> None:
    """Загружает справочные данные. Повторный вызов не создаёт дублей."""
    connection.execute(
        sa.text(INSERT_PERIODS), {"year_from": PERIOD_YEAR_FROM, "year_to": PERIOD_YEAR_TO}
    )
    connection.execute(sa.text(INSERT_SITE), list(SITES))
    connection.execute(sa.text(INSERT_GROUP), list(GROUPS))
    connection.execute(
        sa.text(INSERT_CATEGORY),
        [
            {
                "group_code": group_code,
                "code": code,
                "name": name,
                "sort_order": sort_order,
                "site_code": site_code,
                "is_residual": is_residual,
            }
            for group_code, code, name, sort_order, site_code, is_residual in CATEGORIES
        ],
    )
    connection.execute(sa.text(INSERT_PERSONNEL_ROOT), list(PERSONNEL_ROOTS))
    connection.execute(sa.text(INSERT_PERSONNEL_CHILD), list(PERSONNEL_CHILDREN))
    connection.execute(
        sa.text(INSERT_LIMIT_ARTICLE),
        [
            {"section": section, "code": code, "name": name, "sort_order": sort_order}
            for section, code, name, sort_order in LIMIT_ARTICLES
        ],
    )
    connection.execute(sa.text(INSERT_ROLE), list(ROLES))
    connection.execute(
        sa.text(INSERT_SETTING),
        [
            {
                "key": setting["key"],
                "value": json.dumps(setting["value"]),
                "description": setting["description"],
            }
            for setting in SETTINGS
        ],
    )
    connection.execute(
        sa.text(INSERT_LIMIT_MAPPING),
        [
            {
                "article_code": article_code,
                "category_code": category_code,
                "valid_from": LIMIT_MAPPING_VALID_FROM,
            }
            for article_code, category_code in LIMIT_ARTICLE_CATEGORIES
        ],
    )


def _codes(rows: Sequence[dict[str, str]]) -> list[str]:
    return [row["code"] for row in rows]


def upgrade() -> None:
    seed_reference_data(op.get_bind())


def downgrade() -> None:
    connection = op.get_bind()
    # Удаление идёт в обратном порядке; ссылки из загруженных данных заблокируют удаление
    # внешними ключами — это защищает от потери данных.
    connection.execute(
        sa.text("DELETE FROM map_limit_article_category WHERE valid_from = CAST(:d AS date)"),
        {"d": LIMIT_MAPPING_VALID_FROM},
    )
    connection.execute(
        sa.text("DELETE FROM app_setting WHERE key = ANY(:keys)"),
        {"keys": [setting["key"] for setting in SETTINGS]},
    )
    connection.execute(
        sa.text("DELETE FROM role WHERE code = ANY(:codes)"), {"codes": _codes(ROLES)}
    )
    connection.execute(
        sa.text("DELETE FROM dim_limit_article WHERE code = ANY(:codes)"),
        {"codes": [code for _, code, _, _ in LIMIT_ARTICLES]},
    )
    connection.execute(
        sa.text("DELETE FROM dim_personnel_group WHERE code = ANY(:codes)"),
        {"codes": _codes(PERSONNEL_CHILDREN)},
    )
    connection.execute(
        sa.text("DELETE FROM dim_personnel_group WHERE code = ANY(:codes)"),
        {"codes": _codes(PERSONNEL_ROOTS)},
    )
    connection.execute(
        sa.text("DELETE FROM dim_category WHERE code = ANY(:codes)"),
        {"codes": [code for _, code, _, _, _, _ in CATEGORIES]},
    )
    connection.execute(
        sa.text("DELETE FROM dim_group WHERE code = ANY(:codes)"), {"codes": _codes(GROUPS)}
    )
    connection.execute(
        sa.text("DELETE FROM dim_site WHERE code = ANY(:codes)"), {"codes": _codes(SITES)}
    )
    connection.execute(
        sa.text("DELETE FROM dim_period WHERE year BETWEEN :year_from AND :year_to"),
        {"year_from": PERIOD_YEAR_FROM, "year_to": PERIOD_YEAR_TO},
    )
