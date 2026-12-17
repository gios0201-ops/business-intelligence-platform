# Modified for the Nova BI demo edition. See NOTICE.
"""Независимый оракул канонического синтетического года (`synthetic_year.py`).

Все значения выведены вручную из исходных строк набора и записаны литералами — производственный
код их не вычисляет. Представление совпадает с JSON-контрактом v1: деньги и проценты —
строки с двумя знаками, численность — целые числа, отсутствие значения — `None`.

Проценты: `variance_pct = (факт − план) / план × 100`, `progress_pct = факт / план × 100`,
округление до 0,01 по правилу ROUND_HALF_UP. По D59 (вариант D) при отрицательных плане и факте
отклонение делится на модуль плана; при нулевом плане, разных знаках и нулевом факте на
отрицательном плане процентов нет, а `pct_reason` называет причину. Кортеж метрик —
`(fact, plan, variance_amount, variance_pct, progress_pct[, pct_reason])`.
"""

from decimal import Decimal
from typing import Final

YEAR: Final = 2025
PLAN_VERSION_CODE: Final = "SYNTH_2025_V1"
LIMITS_REASON: Final = "NO_LIMITS_INPUT"

GROUPS: Final = ("INCOME", "PAYROLL", "PERSONNEL", "PROJECT", "OTHER")
EXPENSE_CATEGORIES_TOTAL: Final = 27

MONTHS: Final = tuple(f"{YEAR}-{month:02d}" for month in range(1, 13))
FUTURE_MONTHS: Final = MONTHS[4:]


def dec(value: str | None) -> Decimal | None:
    """Строка оракула → Decimal для сравнения с внутренними DTO."""
    return None if value is None else Decimal(value)


# --- статусы периодов -------------------------------------------------------------

STATUSES: Final = {
    "2025-01": "CLOSED",
    "2025-02": "CLOSED",
    "2025-03": "CLOSED",
    "2025-04": "OPEN",
    **dict.fromkeys(FUTURE_MONTHS, "NO_DATA"),
}
LAST_CLOSED: Final = "2025-03"
YTD_PERIODS: Final = ("2025-01", "2025-02", "2025-03")

META_YTD: Final = {
    "year": 2025,
    "month": None,
    "quarter": None,
    # Границы диапазона и статусы выбранных периодов — поля режима RANGE (D140): у года их нет.
    "period_from": None,
    "period_to": None,
    "requested_periods": [],
    "requested_period_statuses": [],
    "mode": "YTD",
    "requested_period": None,
    "requested_period_status": None,
    "preliminary": False,
    "last_closed_period": LAST_CLOSED,
    "fact_through_period": LAST_CLOSED,
    "plan_version_code": PLAN_VERSION_CODE,
    "opening_balance_confirmed": False,
    "limits_available": False,
    "limits_reason": LIMITS_REASON,
    # Синтетический год загружен без дат актуализации: система ничего не утверждает (D153).
    "actualization": {"status": "NONE", "effective_date": None, "missing_periods": []},
}

# --- факт по группам и месяцам -------------------------------------------------------
# Январь (батч A): ADV_SMR 1000; SALARY 300; CATERING 100; MATERIALS 200; VAT 50.
# Февраль (батч B; версия A 700/300 вытеснена): ADV_SMR 800 + EXEC_SMR 200; SALARY 300 +
#   SOCIAL_INS 90; CATERING 0; FUEL 150; OTHER_EXPENSES −20.
# Март (батч A): ADV_SMR 500; SALARY 300; MATERIALS 400; VAT 30; у PERSONNEL строк нет → 0.
# Апрель (батч C, OPEN): ADV_SMR 100; SALARY 310; остальные группы 0.
# Май–декабрь: NO_DATA → NULL.

MONTHLY_FACT: Final = {
    "2025-01": {
        "INCOME": "1000.00",
        "PAYROLL": "300.00",
        "PERSONNEL": "100.00",
        "PROJECT": "200.00",
        "OTHER": "50.00",
    },
    "2025-02": {
        "INCOME": "1000.00",
        "PAYROLL": "390.00",
        "PERSONNEL": "0.00",
        "PROJECT": "150.00",
        "OTHER": "-20.00",
    },
    "2025-03": {
        "INCOME": "500.00",
        "PAYROLL": "300.00",
        "PERSONNEL": "0.00",
        "PROJECT": "400.00",
        "OTHER": "30.00",
    },
    "2025-04": {
        "INCOME": "100.00",
        "PAYROLL": "310.00",
        "PERSONNEL": "0.00",
        "PROJECT": "0.00",
        "OTHER": "0.00",
    },
    **{month: dict.fromkeys(GROUPS) for month in FUTURE_MONTHS},
}

# --- план по группам и месяцам (D44: в периоде группа побеждает категории) ------------
# Январь: INCOME 1200 (группа); PAYROLL 280 + 80 = 360; PERSONNEL 120; PROJECT 300
#   (группа; категория MATERIALS 999 не прибавляется); OTHER VAT 0 → 0.
# Февраль: INCOME 900; PAYROLL 300 + 100 = 400; PERSONNEL 100; PROJECT 100 + 100 = 200;
#   OTHER — плана нет → NULL.
# Март: INCOME 600; PAYROLL 300; PERSONNEL 100; PROJECT 500; OTHER 40.
# Апрель: INCOME 100; PAYROLL 300; PERSONNEL 100; PROJECT 100; OTHER 10.
# Май–декабрь: INCOME 1000; PAYROLL 300; остальное — NULL.
# Вытесненный батч (INCOME январь 5000) и черновая версия (99999) не учитываются.

MONTHLY_PLAN: Final = {
    "2025-01": {
        "INCOME": "1200.00",
        "PAYROLL": "360.00",
        "PERSONNEL": "120.00",
        "PROJECT": "300.00",
        "OTHER": "0.00",
    },
    "2025-02": {
        "INCOME": "900.00",
        "PAYROLL": "400.00",
        "PERSONNEL": "100.00",
        "PROJECT": "200.00",
        "OTHER": None,
    },
    "2025-03": {
        "INCOME": "600.00",
        "PAYROLL": "300.00",
        "PERSONNEL": "100.00",
        "PROJECT": "500.00",
        "OTHER": "40.00",
    },
    "2025-04": {
        "INCOME": "100.00",
        "PAYROLL": "300.00",
        "PERSONNEL": "100.00",
        "PROJECT": "100.00",
        "OTHER": "10.00",
    },
    **{
        month: {
            "INCOME": "1000.00",
            "PAYROLL": "300.00",
            "PERSONNEL": None,
            "PROJECT": None,
            "OTHER": None,
        }
        for month in FUTURE_MONTHS
    },
}

# --- YTD (январь–март): (fact, plan, variance_amount, variance_pct, progress_pct) ------
# INCOME:    2500 / 2700: −200 → −7.41 %; 92.59 %
# PAYROLL:    990 / 1060:  −70 → −6.60 %; 93.40 %
# PERSONNEL:  100 / 320:  −220 → −68.75 %; 31.25 %
# PROJECT:    750 / 1000: −250 → −25.00 %; 75.00 %
# OTHER:       60 / 40 (0 + NULL + 40): +20 → 50.00 %; 150.00 %

YTD_GROUPS: Final = {
    "INCOME": ("2500.00", "2700.00", "-200.00", "-7.41", "92.59"),
    "PAYROLL": ("990.00", "1060.00", "-70.00", "-6.60", "93.40"),
    "PERSONNEL": ("100.00", "320.00", "-220.00", "-68.75", "31.25"),
    "PROJECT": ("750.00", "1000.00", "-250.00", "-25.00", "75.00"),
    "OTHER": ("60.00", "40.00", "20.00", "50.00", "150.00"),
}
# Расходы: 990 + 100 + 750 + 60 = 1900; план 1060 + 320 + 1000 + 40 = 2420.
# Денежный результат: 2500 − 1900 = 600; план 2700 − 2420 = 280.
YTD_TOTALS: Final = {
    "income": ("2500.00", "2700.00", "-200.00", "-7.41", "92.59"),
    "expenses": ("1900.00", "2420.00", "-520.00", "-21.49", "78.51"),
    "net_cashflow": ("600.00", "280.00", "320.00", "114.29", "214.29"),
}

# Полный годовой план (12 месяцев):
# INCOME 1200 + 900 + 600 + 100 + 8 × 1000 = 10800; PAYROLL 360 + 400 + 300 + 300 + 8 × 300
# = 3760; PERSONNEL 120 + 100 + 100 + 100 = 420; PROJECT 300 + 200 + 500 + 100 = 1100;
# OTHER 0 + 40 + 10 = 50.
FULL_YEAR_PLAN: Final = {
    "INCOME": "10800.00",
    "PAYROLL": "3760.00",
    "PERSONNEL": "420.00",
    "PROJECT": "1100.00",
    "OTHER": "50.00",
}

# --- режим месяца: особые случаи --------------------------------------------------------
# Январь, OTHER: план 0 → отклонение 50, процентов нет, причина — нулевая база (D59).
JANUARY_OTHER: Final = ("50.00", "0.00", "50.00", None, None, "ZERO_BASE")
# Февраль, OTHER: плана нет → отклонение и проценты NULL; PERSONNEL — настоящий ноль факта.
FEBRUARY_OTHER: Final = ("-20.00", None, None, None, None)
FEBRUARY_PERSONNEL: Final = ("0.00", "100.00", "-100.00", "-100.00", "0.00")
# Апрель (OPEN), INCOME: 100 / 100.
APRIL_INCOME: Final = ("100.00", "100.00", "0.00", "0.00", "100.00")
# Май (NO_DATA), INCOME: факта нет, план есть.
MAY_INCOME: Final = (None, "1000.00", None, None, None)

# --- дерево «группа → категории», YTD -----------------------------------------------------
# PAYROLL (план только по категориям): SALARY 900 / 280 + 300 + 300 = 880 → +20, 2.27 %,
#   102.27 %; SOCIAL_INS 90 / 80 + 100 = 180 → −90, −50.00 %, 50.00 %; центральных строк нет.
# INCOME (план только по группе): у категорий plan = NULL.
# OTHER: VAT 80 / 0 + 40 = 40 → +40, 100.00 %, 200.00 %; OTHER_EXPENSES −20 без плана.
# Уровень плана PROJECT: январь и март — группа, февраль — категории → CATEGORY.
PLAN_LEVELS_YTD: Final = {
    "INCOME": "GROUP",
    "PAYROLL": "CATEGORY",
    "PERSONNEL": "GROUP",
    "PROJECT": "CATEGORY",
    "OTHER": "CATEGORY",
}
CATEGORIES_YTD: Final = {
    "PAYROLL": {
        "SALARY": ("900.00", "880.00", "20.00", "2.27", "102.27"),
        "SOCIAL_INS": ("90.00", "180.00", "-90.00", "-50.00", "50.00"),
        "SALARY_CTR": ("0.00", None, None, None, None),
        "SOCIAL_INS_CTR": ("0.00", None, None, None, None),
    },
    "INCOME": {
        "ADV_SMR": ("2300.00", None, None, None, None),
        "EXEC_SMR": ("200.00", None, None, None, None),
        "ADV_PIR": ("0.00", None, None, None, None),
        "EXEC_PIR": ("0.00", None, None, None, None),
        "OTHER_INCOME": ("0.00", None, None, None, None),
    },
    "OTHER": {
        "LEASING": ("0.00", None, None, None, None),
        "VAT": ("80.00", "40.00", "40.00", "100.00", "200.00"),
        "OTHER_EXPENSES": ("-20.00", None, None, None, None),
    },
}

# --- денежный поток --------------------------------------------------------------------
# (period, status, preliminary, opening, income, expenses, net, closing)
# Январь: 1000 + (1000 − 650) = 1350; февраль: 1350 + (1000 − 520) = 1830;
# март: 1830 + (500 − 730) = 1600; апрель (OPEN): 1600 + (100 − 310) = 1390.
OPENING_BALANCE: Final = "1000.00"
CASHFLOW_YTD: Final = (
    ("2025-01", "CLOSED", False, "1000.00", "1000.00", "650.00", "350.00", "1350.00"),
    ("2025-02", "CLOSED", False, "1350.00", "1000.00", "520.00", "480.00", "1830.00"),
    ("2025-03", "CLOSED", False, "1830.00", "500.00", "730.00", "-230.00", "1600.00"),
)
CASHFLOW_YTD_CLOSING: Final = "1600.00"
CASHFLOW_APRIL: Final = (
    ("2025-04", "OPEN", True, "1600.00", "100.00", "310.00", "-210.00", "1390.00"),
)

# --- динамика --------------------------------------------------------------------------
# fact / plan: (доходы, расходы, денежный результат); closing — остаток на конец по факту.
# План расходов: январь 360 + 120 + 300 + 0 = 780; февраль 400 + 100 + 200 = 700;
# март 300 + 100 + 500 + 40 = 940; апрель 300 + 100 + 100 + 10 = 510; май–декабрь 300.
DYNAMICS: Final = {
    "2025-01": {
        "status": "CLOSED",
        "preliminary": False,
        "fact": ("1000.00", "650.00", "350.00"),
        "plan": ("1200.00", "780.00", "420.00"),
        "closing": "1350.00",
    },
    "2025-02": {
        "status": "CLOSED",
        "preliminary": False,
        "fact": ("1000.00", "520.00", "480.00"),
        "plan": ("900.00", "700.00", "200.00"),
        "closing": "1830.00",
    },
    "2025-03": {
        "status": "CLOSED",
        "preliminary": False,
        "fact": ("500.00", "730.00", "-230.00"),
        "plan": ("600.00", "940.00", "-340.00"),
        "closing": "1600.00",
    },
    "2025-04": {
        "status": "OPEN",
        "preliminary": True,
        "fact": ("100.00", "310.00", "-210.00"),
        "plan": ("100.00", "510.00", "-410.00"),
        "closing": "1390.00",
    },
    **{
        month: {
            "status": "NO_DATA",
            "preliminary": False,
            "fact": (None, None, None),
            "plan": ("1000.00", "300.00", "700.00"),
            "closing": None,
        }
        for month in FUTURE_MONTHS
    },
}

# --- структуры, YTD ---------------------------------------------------------------------
# Расходы 1900: 990 → 52.11 %; 100 → 5.26 %; 750 → 39.47 %; 60 → 3.16 %.
# Доходы 2500: ADV_SMR 2300 → 92.00 %; EXEC_SMR 200 → 8.00 %.
# Проект 750: MATERIALS 200 + 400 = 600 → 80.00 %; FUEL 150 → 20.00 %.
STRUCTURE_EXPENSES: Final = (
    "1900.00",
    (
        ("PAYROLL", "990.00", "52.11"),
        ("PERSONNEL", "100.00", "5.26"),
        ("PROJECT", "750.00", "39.47"),
        ("OTHER", "60.00", "3.16"),
    ),
)
STRUCTURE_INCOME: Final = (
    "2500.00",
    (
        ("ADV_SMR", "2300.00", "92.00"),
        ("EXEC_SMR", "200.00", "8.00"),
        ("ADV_PIR", "0.00", "0.00"),
        ("EXEC_PIR", "0.00", "0.00"),
        ("OTHER_INCOME", "0.00", "0.00"),
    ),
)
STRUCTURE_PROJECT: Final = (
    "750.00",
    (
        ("MATERIALS", "600.00", "80.00"),
        ("EQUIPMENT", "0.00", "0.00"),
        ("SUBCONTRACT_SMR", "0.00", "0.00"),
        ("SUBCONTRACT_PIR", "0.00", "0.00"),
        ("SPECIAL_MACHINERY", "0.00", "0.00"),
        ("SPARE_PARTS", "0.00", "0.00"),
        ("FUEL", "150.00", "20.00"),
        ("OFFICE_RENT", "0.00", "0.00"),
        ("ELECTRICITY", "0.00", "0.00"),
        ("SCAFFOLD_RENT", "0.00", "0.00"),
        ("SITE_MAINTENANCE", "0.00", "0.00"),
    ),
)

# --- Top-N, YTD ---------------------------------------------------------------------------
# (rank, group, category, amount, share от расходов 1900)
# SALARY 900 → 47.37; MATERIALS 600 → 31.58; FUEL 150 → 7.89; CATERING 100 + 0 → 5.26;
# SOCIAL_INS 90 → 4.74; VAT 50 + 30 = 80 → 4.21; OTHER_EXPENSES −20 → −1.05.
# Ненулевых расходных категорий 7 из 27 → исключено нулевых 20; отрицательных 1.
TOP_EXPENSES: Final = (
    (1, "PAYROLL", "SALARY", "900.00", "47.37"),
    (2, "PROJECT", "MATERIALS", "600.00", "31.58"),
    (3, "PROJECT", "FUEL", "150.00", "7.89"),
    (4, "PERSONNEL", "CATERING", "100.00", "5.26"),
    (5, "PAYROLL", "SOCIAL_INS", "90.00", "4.74"),
    (6, "OTHER", "VAT", "80.00", "4.21"),
    (7, "OTHER", "OTHER_EXPENSES", "-20.00", "-1.05"),
)
TOP_EXCLUDED_ZERO: Final = 20
TOP_NEGATIVE_INCLUDED: Final = 1
TOP_TOTAL_EXPENSES: Final = "1900.00"

# --- численность ----------------------------------------------------------------------------
# План WORKERS = строители 100 + водители 10 = 110 (из детей); факт WORKERS загружен по
# родителю, у детей факта нет. Отклонение % = (факт − план) / план × 100.
# Январь: WORKERS 105 − 110 = −5 → −4.55 %; RSIS 19 − 20 = −1 → −5.00 %.
# Февраль: WORKERS −2 → −1.82 %; RSIS +1 → 5.00 %.
# Март: WORKERS +1 → 0.91 %; RSIS — факт NULL.
# Апрель (OPEN): WORKERS +90 → 81.82 %; RSIS +5 → 25.00 %.
# Май (NO_DATA): факт NULL.
# (plan, fact, variance_count, variance_pct)
HEADCOUNT: Final = {
    "2025-01": {
        "WORKERS": (110, 105, -5, "-4.55"),
        "WORKERS_BUILDERS": (100, None, None, None),
        "WORKERS_DRIVERS": (10, None, None, None),
        "RSIS": (20, 19, -1, "-5.00"),
    },
    "2025-02": {
        "WORKERS": (110, 108, -2, "-1.82"),
        "WORKERS_BUILDERS": (100, None, None, None),
        "WORKERS_DRIVERS": (10, None, None, None),
        "RSIS": (20, 21, 1, "5.00"),
    },
    "2025-03": {
        "WORKERS": (110, 111, 1, "0.91"),
        "WORKERS_BUILDERS": (100, None, None, None),
        "WORKERS_DRIVERS": (10, None, None, None),
        "RSIS": (20, None, None, None),
    },
    "2025-04": {
        "WORKERS": (110, 200, 90, "81.82"),
        "WORKERS_BUILDERS": (100, None, None, None),
        "WORKERS_DRIVERS": (10, None, None, None),
        "RSIS": (20, 25, 5, "25.00"),
    },
    **{
        month: {
            "WORKERS": (110, None, None, None),
            "WORKERS_BUILDERS": (100, None, None, None),
            "WORKERS_DRIVERS": (10, None, None, None),
            "RSIS": (20, None, None, None),
        }
        for month in FUTURE_MONTHS
    },
}
# Среднее по закрытым месяцам с фактом: WORKERS (105 + 108 + 111) / 3 = 108.00;
# RSIS (19 + 21) / 2 = 20.00 (март NULL, апрель OPEN не учитываются); у детей факта нет.
HEADCOUNT_AVERAGES: Final = {
    "WORKERS": "108.00",
    "WORKERS_BUILDERS": None,
    "RSIS": "20.00",
    "WORKERS_DRIVERS": None,
}
HEADCOUNT_AVERAGE_PERIODS: Final = YTD_PERIODS


# --- диапазон месяцев (RANGE, D140) -------------------------------------------------
# Суммы получены сложением MONTHLY_FACT выбранных месяцев: январь + февраль + март.
RANGE_JAN_MAR_FACT: Final = {
    "INCOME": "2500.00",
    "PAYROLL": "990.00",
    "PERSONNEL": "100.00",
    "PROJECT": "750.00",
    "OTHER": "60.00",
}
# Март + апрель: у апреля статус OPEN, поэтому срез предварительный, но факт в него входит.
RANGE_MAR_APR_FACT: Final = {
    "INCOME": "600.00",
    "PAYROLL": "610.00",
    "PERSONNEL": "0.00",
    "PROJECT": "400.00",
    "OTHER": "30.00",
}
