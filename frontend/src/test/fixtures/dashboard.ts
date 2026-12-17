// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Синтетические ответы Dashboard API v1 для тестов frontend.
 *
 * Сгенерированы из настоящих HTTP-ответов `GET /api/v1/dashboard` на каноническом
 * синтетическом годе 2025 backend (`tests/integration/synthetic_year.py`): это не
 * корпоративные данные. Объявлены с типами API, поэтому `tsc` сверяет типы frontend с
 * фактическим контрактом.
 *
 * Состояния: YTD (январь–март закрыты), I квартал, март CLOSED, апрель OPEN, май NO_DATA,
 * ошибка 404 и страница детализации факта.
 */

import type {
  ApiErrorBody,
  DashboardResponse,
  DataQuality,
  FactDetailRow,
  FactDetailsResponse,
  PeriodCatalog,
  PeriodRef,
  Ytd,
} from '../../api/types';

/** Происхождение данных одно на все состояния: оно зависит от снимка, а не от выбора периода. */
const dataQuality: DataQuality = {
  plan_version_code: "SYNTH_2025_V1",
  opening_balance_confirmed: false,
  last_applied_at: "2025-04-11T09:20:00Z",
  last_applied_dataset: "FIN_FACT",
  datasets: [
    { dataset_type: "FIN_FACT", active_periods: 4, first_period: "2025-01", last_period: "2025-04", last_applied_at: "2025-04-11T09:20:00Z" },
    { dataset_type: "FIN_PLAN", active_periods: 12, first_period: "2025-01", last_period: "2025-12", last_applied_at: "2025-01-15T07:05:00Z" },
    { dataset_type: "HEADCOUNT_PLAN", active_periods: 12, first_period: "2025-01", last_period: "2025-12", last_applied_at: "2025-01-15T07:40:00Z" },
    { dataset_type: "HEADCOUNT_FACT", active_periods: 3, first_period: "2025-01", last_period: "2025-03", last_applied_at: "2025-04-05T06:30:00Z" },
    { dataset_type: "OPENING_BALANCE", active_periods: 1, first_period: "2025-01", last_period: "2025-01", last_applied_at: "2025-01-15T06:50:00Z" },
  ],
  period_statuses: [
    { period: "2025-01", status: "CLOSED" },
    { period: "2025-02", status: "CLOSED" },
    { period: "2025-03", status: "CLOSED" },
    { period: "2025-04", status: "OPEN" },
    { period: "2025-05", status: "NO_DATA" },
    { period: "2025-06", status: "NO_DATA" },
    { period: "2025-07", status: "NO_DATA" },
    { period: "2025-08", status: "NO_DATA" },
    { period: "2025-09", status: "NO_DATA" },
    { period: "2025-10", status: "NO_DATA" },
    { period: "2025-11", status: "NO_DATA" },
    { period: "2025-12", status: "NO_DATA" },
  ],
};

/**
 * Накопленный итог года. В синтетическом году закрытая цепочка — январь–март при любом
 * выбранном периоде (март CLOSED, апрель OPEN, май NO_DATA, I квартал): апрель открыт, дальше
 * NO_DATA. Поэтому итог один и совпадает со сводкой режима «весь год» — это же утверждает
 * backend-тест `test_ytd_of_the_whole_year_equals_the_ytd_mode`.
 */
const ytdSummary: Ytd = {
  periods: ["2025-01", "2025-02", "2025-03"],
  period_from: "2025-01",
  period_to: "2025-03",
  totals: {
    income: { fact: "2500.00", plan: "2700.00", variance_amount: "-200.00", variance_pct: "-7.41", progress_pct: "92.59", pct_reason: null },
    expenses: { fact: "1900.00", plan: "2420.00", variance_amount: "-520.00", variance_pct: "-21.49", progress_pct: "78.51", pct_reason: null },
    net_cashflow: { fact: "600.00", plan: "280.00", variance_amount: "320.00", variance_pct: "114.29", progress_pct: "214.29", pct_reason: null },
  },
  groups: [
    { code: "INCOME", name: "Доход", kind: "income", fact: "2500.00", plan: "2700.00", variance_amount: "-200.00", variance_pct: "-7.41", progress_pct: "92.59", pct_reason: null, share_pct: null },
    { code: "PAYROLL", name: "ФОТ", kind: "expense", fact: "990.00", plan: "1060.00", variance_amount: "-70.00", variance_pct: "-6.60", progress_pct: "93.40", pct_reason: null, share_pct: "52.11" },
    { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", fact: "100.00", plan: "320.00", variance_amount: "-220.00", variance_pct: "-68.75", progress_pct: "31.25", pct_reason: null, share_pct: "5.26" },
    { code: "PROJECT", name: "Проект", kind: "expense", fact: "750.00", plan: "1000.00", variance_amount: "-250.00", variance_pct: "-25.00", progress_pct: "75.00", pct_reason: null, share_pct: "39.47" },
    { code: "OTHER", name: "Прочие расходы", kind: "expense", fact: "60.00", plan: "40.00", variance_amount: "20.00", variance_pct: "50.00", progress_pct: "150.00", pct_reason: null, share_pct: "3.16" },
  ],
};

const ytdPeriod: PeriodRef = { mode: "YTD", period: null, quarter: null, periods: [], status: null, preliminary: false, has_fact: true };
const firstQuarterPeriod: PeriodRef = { mode: "QUARTER", period: null, quarter: 1, periods: ["2025-01", "2025-02", "2025-03"], status: null, preliminary: false, has_fact: true };
const februaryPeriod: PeriodRef = { mode: "MONTH", period: "2025-02", quarter: null, periods: ["2025-02"], status: "CLOSED", preliminary: false, has_fact: true };
const marchPeriod: PeriodRef = { mode: "MONTH", period: "2025-03", quarter: null, periods: ["2025-03"], status: "CLOSED", preliminary: false, has_fact: true };
const aprilPeriod: PeriodRef = { mode: "MONTH", period: "2025-04", quarter: null, periods: ["2025-04"], status: "OPEN", preliminary: true, has_fact: true };
const mayPeriod: PeriodRef = { mode: "MONTH", period: "2025-05", quarter: null, periods: ["2025-05"], status: "NO_DATA", preliminary: false, has_fact: false };

export const ytdDashboard: DashboardResponse = {
  meta: { year: 2025, month: null, quarter: null, period_from: null, period_to: null, requested_period_statuses: [], mode: "YTD", requested_period: null, requested_periods: [], requested_period_status: null, preliminary: false, last_closed_period: "2025-03", fact_through_period: "2025-03", plan_version_code: "SYNTH_2025_V1", opening_balance_confirmed: false, limits_available: false, limits_reason: "NO_LIMITS_INPUT", actualization: { status: "NONE", effective_date: null, missing_periods: [] } },
  finance_summary: {
    groups: [
      { code: "INCOME", name: "Доход", kind: "income", fact: "2500.00", plan: "2700.00", variance_amount: "-200.00", variance_pct: "-7.41", progress_pct: "92.59", pct_reason: null, share_pct: null },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", fact: "990.00", plan: "1060.00", variance_amount: "-70.00", variance_pct: "-6.60", progress_pct: "93.40", pct_reason: null, share_pct: "52.11" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", fact: "100.00", plan: "320.00", variance_amount: "-220.00", variance_pct: "-68.75", progress_pct: "31.25", pct_reason: null, share_pct: "5.26" },
      { code: "PROJECT", name: "Проект", kind: "expense", fact: "750.00", plan: "1000.00", variance_amount: "-250.00", variance_pct: "-25.00", progress_pct: "75.00", pct_reason: null, share_pct: "39.47" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", fact: "60.00", plan: "40.00", variance_amount: "20.00", variance_pct: "50.00", progress_pct: "150.00", pct_reason: null, share_pct: "3.16" },
    ],
    totals: {
      income: { fact: "2500.00", plan: "2700.00", variance_amount: "-200.00", variance_pct: "-7.41", progress_pct: "92.59", pct_reason: null },
      expenses: { fact: "1900.00", plan: "2420.00", variance_amount: "-520.00", variance_pct: "-21.49", progress_pct: "78.51", pct_reason: null },
      net_cashflow: { fact: "600.00", plan: "280.00", variance_amount: "320.00", variance_pct: "114.29", progress_pct: "214.29", pct_reason: null },
    },
    full_year_plan: [
      { code: "INCOME", name: "Доход", kind: "income", plan: "10800.00" },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", plan: "3760.00" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", plan: "420.00" },
      { code: "PROJECT", name: "Проект", kind: "expense", plan: "1100.00" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", plan: "50.00" },
    ],
  },
  plan_fact: {
    groups: [
      {
        code: "INCOME",
        name: "Доход",
        kind: "income",
        plan_level: "GROUP",
        fact: "2500.00",
        plan: "2700.00",
        variance_amount: "-200.00",
        variance_pct: "-7.41",
        progress_pct: "92.59", pct_reason: null,
        categories: [
          { code: "ADV_SMR", name: "Авансы_СМР", sort_order: 1, fact: "2300.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_SMR", name: "Выполнение_СМР", sort_order: 2, fact: "200.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ADV_PIR", name: "Авансы_ПИР", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_PIR", name: "Выполнение_ПИР", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OTHER_INCOME", name: "Прочие доходы", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PAYROLL",
        name: "ФОТ",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "990.00",
        plan: "1060.00",
        variance_amount: "-70.00",
        variance_pct: "-6.60",
        progress_pct: "93.40", pct_reason: null,
        categories: [
          { code: "SALARY", name: "Заработная плата + НДФЛ", sort_order: 1, fact: "900.00", plan: "880.00", variance_amount: "20.00", variance_pct: "2.27", progress_pct: "102.27", pct_reason: null },
          { code: "SOCIAL_INS", name: "Страховые взносы", sort_order: 2, fact: "90.00", plan: "180.00", variance_amount: "-90.00", variance_pct: "-50.00", progress_pct: "50.00", pct_reason: null },
          { code: "SALARY_CTR", name: "Заработная плата + НДФЛ Центр", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SOCIAL_INS_CTR", name: "Страховые взносы Центр", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PERSONNEL",
        name: "Расходы по персоналу",
        kind: "expense",
        plan_level: "GROUP",
        fact: "100.00",
        plan: "320.00",
        variance_amount: "-220.00",
        variance_pct: "-68.75",
        progress_pct: "31.25", pct_reason: null,
        categories: [
          { code: "CATERING", name: "Услуги по организации питания", sort_order: 1, fact: "100.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ACCOMMODATION", name: "Услуги по проживанию", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "APARTMENT_RENT", name: "Аренда квартир", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PATENTS", name: "Патенты", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "MEDICINE", name: "Медицина", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PPE", name: "СИЗы", sort_order: 6, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "AIR_TICKETS", name: "Авиабилеты", sort_order: 7, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "WORKER_TRANSPORT", name: "Перевозка строителей", sort_order: 8, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PERSONNEL_OTHER", name: "Прочие расходы по персоналу", sort_order: 9, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PROJECT",
        name: "Проект",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "750.00",
        plan: "1000.00",
        variance_amount: "-250.00",
        variance_pct: "-25.00",
        progress_pct: "75.00", pct_reason: null,
        categories: [
          { code: "MATERIALS", name: "Материалы", sort_order: 1, fact: "600.00", plan: "1099.00", variance_amount: "-499.00", variance_pct: "-45.40", progress_pct: "54.60", pct_reason: null },
          { code: "EQUIPMENT", name: "Оборудование", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", sort_order: 6, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "FUEL", name: "Топливо", sort_order: 7, fact: "150.00", plan: "100.00", variance_amount: "50.00", variance_pct: "50.00", progress_pct: "150.00", pct_reason: null },
          { code: "OFFICE_RENT", name: "Аренда офиса и склада", sort_order: 8, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ELECTRICITY", name: "Электроэнергия", sort_order: 9, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SCAFFOLD_RENT", name: "Аренда лесов", sort_order: 10, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", sort_order: 11, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "OTHER",
        name: "Прочие расходы",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "60.00",
        plan: "40.00",
        variance_amount: "20.00",
        variance_pct: "50.00",
        progress_pct: "150.00", pct_reason: null,
        categories: [
          { code: "LEASING", name: "Лизинг", sort_order: 1, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "VAT", name: "НДС", sort_order: 2, fact: "80.00", plan: "40.00", variance_amount: "40.00", variance_pct: "100.00", progress_pct: "200.00", pct_reason: null },
          { code: "OTHER_EXPENSES", name: "Прочие расходы", sort_order: 3, fact: "-20.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
    ],
  },
  cashflow: {
    opening_balance: "1000.00",
    opening_balance_confirmed: false,
    closing_balance: "1600.00",
    periods: [
      { period: "2025-01", status: "CLOSED", preliminary: false, opening_balance: "1000.00", income: "1000.00", expenses: "650.00", net_cashflow: "350.00", closing_balance: "1350.00" },
      { period: "2025-02", status: "CLOSED", preliminary: false, opening_balance: "1350.00", income: "1000.00", expenses: "520.00", net_cashflow: "480.00", closing_balance: "1830.00" },
      { period: "2025-03", status: "CLOSED", preliminary: false, opening_balance: "1830.00", income: "500.00", expenses: "730.00", net_cashflow: "-230.00", closing_balance: "1600.00" },
    ],
  },
  structures: {
    expenses: {
      total: "1900.00",
      items: [
        { code: "PAYROLL", name: "ФОТ", amount: "990.00", share_pct: "52.11" },
        { code: "PERSONNEL", name: "Расходы по персоналу", amount: "100.00", share_pct: "5.26" },
        { code: "PROJECT", name: "Проект", amount: "750.00", share_pct: "39.47" },
        { code: "OTHER", name: "Прочие расходы", amount: "60.00", share_pct: "3.16" },
      ],
    },
    income_categories: {
      total: "2500.00",
      items: [
        { code: "ADV_SMR", name: "Авансы_СМР", amount: "2300.00", share_pct: "92.00" },
        { code: "EXEC_SMR", name: "Выполнение_СМР", amount: "200.00", share_pct: "8.00" },
        { code: "ADV_PIR", name: "Авансы_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "EXEC_PIR", name: "Выполнение_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "OTHER_INCOME", name: "Прочие доходы", amount: "0.00", share_pct: "0.00" },
      ],
    },
    project_categories: {
      total: "750.00",
      items: [
        { code: "MATERIALS", name: "Материалы", amount: "600.00", share_pct: "80.00" },
        { code: "EQUIPMENT", name: "Оборудование", amount: "0.00", share_pct: "0.00" },
        { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", amount: "0.00", share_pct: "0.00" },
        { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", amount: "0.00", share_pct: "0.00" },
        { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", amount: "0.00", share_pct: "0.00" },
        { code: "FUEL", name: "Топливо", amount: "150.00", share_pct: "20.00" },
        { code: "OFFICE_RENT", name: "Аренда офиса и склада", amount: "0.00", share_pct: "0.00" },
        { code: "ELECTRICITY", name: "Электроэнергия", amount: "0.00", share_pct: "0.00" },
        { code: "SCAFFOLD_RENT", name: "Аренда лесов", amount: "0.00", share_pct: "0.00" },
        { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", amount: "0.00", share_pct: "0.00" },
      ],
    },
  },
  top_expenses: {
    limit: 20,
    total_expenses: "1900.00",
    excluded_zero: 20,
    negative_included: 1,
    items: [
      { rank: 1, group_code: "PAYROLL", group_name: "ФОТ", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", amount: "900.00", share_pct: "47.37" },
      { rank: 2, group_code: "PROJECT", group_name: "Проект", category_code: "MATERIALS", category_name: "Материалы", amount: "600.00", share_pct: "31.58" },
      { rank: 3, group_code: "PROJECT", group_name: "Проект", category_code: "FUEL", category_name: "Топливо", amount: "150.00", share_pct: "7.89" },
      { rank: 4, group_code: "PERSONNEL", group_name: "Расходы по персоналу", category_code: "CATERING", category_name: "Услуги по организации питания", amount: "100.00", share_pct: "5.26" },
      { rank: 5, group_code: "PAYROLL", group_name: "ФОТ", category_code: "SOCIAL_INS", category_name: "Страховые взносы", amount: "90.00", share_pct: "4.74" },
      { rank: 6, group_code: "OTHER", group_name: "Прочие расходы", category_code: "VAT", category_name: "НДС", amount: "80.00", share_pct: "4.21" },
      { rank: 7, group_code: "OTHER", group_name: "Прочие расходы", category_code: "OTHER_EXPENSES", category_name: "Прочие расходы", amount: "-20.00", share_pct: "-1.05" },
    ],
  },
  dynamics: {
    periods: [
      { period: "2025-01", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "650.00", net_cashflow_fact: "350.00", income_plan: "1200.00", expenses_plan: "780.00", net_cashflow_plan: "420.00", closing_balance_fact: "1350.00", income_fact_cumulative: "1000.00", expenses_fact_cumulative: "650.00", net_cashflow_fact_cumulative: "350.00", income_plan_cumulative: "1200.00", expenses_plan_cumulative: "780.00", net_cashflow_plan_cumulative: "420.00" },
      { period: "2025-02", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "520.00", net_cashflow_fact: "480.00", income_plan: "900.00", expenses_plan: "700.00", net_cashflow_plan: "200.00", closing_balance_fact: "1830.00", income_fact_cumulative: "2000.00", expenses_fact_cumulative: "1170.00", net_cashflow_fact_cumulative: "830.00", income_plan_cumulative: "2100.00", expenses_plan_cumulative: "1480.00", net_cashflow_plan_cumulative: "620.00" },
      { period: "2025-03", status: "CLOSED", preliminary: false, income_fact: "500.00", expenses_fact: "730.00", net_cashflow_fact: "-230.00", income_plan: "600.00", expenses_plan: "940.00", net_cashflow_plan: "-340.00", closing_balance_fact: "1600.00", income_fact_cumulative: "2500.00", expenses_fact_cumulative: "1900.00", net_cashflow_fact_cumulative: "600.00", income_plan_cumulative: "2700.00", expenses_plan_cumulative: "2420.00", net_cashflow_plan_cumulative: "280.00" },
      { period: "2025-04", status: "OPEN", preliminary: true, income_fact: "100.00", expenses_fact: "310.00", net_cashflow_fact: "-210.00", income_plan: "100.00", expenses_plan: "510.00", net_cashflow_plan: "-410.00", closing_balance_fact: "1390.00", income_fact_cumulative: "2600.00", expenses_fact_cumulative: "2210.00", net_cashflow_fact_cumulative: "390.00", income_plan_cumulative: "2800.00", expenses_plan_cumulative: "2930.00", net_cashflow_plan_cumulative: "-130.00" },
      { period: "2025-05", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "3800.00", expenses_plan_cumulative: "3230.00", net_cashflow_plan_cumulative: "570.00" },
      { period: "2025-06", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "4800.00", expenses_plan_cumulative: "3530.00", net_cashflow_plan_cumulative: "1270.00" },
      { period: "2025-07", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "5800.00", expenses_plan_cumulative: "3830.00", net_cashflow_plan_cumulative: "1970.00" },
      { period: "2025-08", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "6800.00", expenses_plan_cumulative: "4130.00", net_cashflow_plan_cumulative: "2670.00" },
      { period: "2025-09", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "7800.00", expenses_plan_cumulative: "4430.00", net_cashflow_plan_cumulative: "3370.00" },
      { period: "2025-10", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "8800.00", expenses_plan_cumulative: "4730.00", net_cashflow_plan_cumulative: "4070.00" },
      { period: "2025-11", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "9800.00", expenses_plan_cumulative: "5030.00", net_cashflow_plan_cumulative: "4770.00" },
      { period: "2025-12", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "10800.00", expenses_plan_cumulative: "5330.00", net_cashflow_plan_cumulative: "5470.00" },
    ],
  },
  headcount: {
    requested_period_status: null,
    preliminary: false,
    last_closed_period: "2025-03",
    average_closed_actual: [
      { code: "WORKERS", average: "108.00" },
      { code: "WORKERS_BUILDERS", average: null },
      { code: "RSIS", average: "20.00" },
      { code: "WORKERS_DRIVERS", average: null },
    ],
    average_periods: ["2025-01", "2025-02", "2025-03"],
    periods: [
      {
        period: "2025-01",
        status: "CLOSED",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: 105, variance_count: -5, variance_pct: "-4.55" },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: 19, variance_count: -1, variance_pct: "-5.00" },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-02",
        status: "CLOSED",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: 108, variance_count: -2, variance_pct: "-1.82" },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: 21, variance_count: 1, variance_pct: "5.00" },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-03",
        status: "CLOSED",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: 111, variance_count: 1, variance_pct: "0.91" },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-04",
        status: "OPEN",
        preliminary: true,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: 200, variance_count: 90, variance_pct: "81.82" },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: 25, variance_count: 5, variance_pct: "25.00" },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-05",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-06",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-07",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-08",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-09",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-10",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-11",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
      {
        period: "2025-12",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
    ],
  },
  limits: { available: false, reason: "NO_LIMITS_INPUT", details: "Для года нет применённой загрузки входных значений лимитов (LIMITS_INPUT): бюджеты, исторический факт и лимиты ГГЭ не заданы." },
  selected_period: ytdPeriod,
  ytd: ytdSummary,
  comparison: { available: false, reason: "NOT_APPLICABLE_FOR_YTD", basis: "PREVIOUS", adjacent: false, current: ytdPeriod, previous: null, totals: [], groups: [] },
  drivers: {
    variance: {
      kind: "VARIANCE",
      available: true,
      reason: null,
      total: "-720.00",
      attributed: "-899.00",
      unattributed: "179.00",
      items: [
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "1099.00", current: "600.00", contribution: "-499.00", share_pct: "69.31" },
        { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "320.00", current: "100.00", contribution: "-220.00", share_pct: "30.56" },
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: null, category_name: null, level: "GROUP", base: "2700.00", current: "2500.00", contribution: "-200.00", share_pct: "27.78" },
        { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SOCIAL_INS", category_name: "Страховые взносы", level: "CATEGORY", base: "180.00", current: "90.00", contribution: "-90.00", share_pct: "12.50" },
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "FUEL", category_name: "Топливо", level: "CATEGORY", base: "100.00", current: "150.00", contribution: "50.00", share_pct: "-6.94" },
        { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "40.00", current: "80.00", contribution: "40.00", share_pct: "-5.56" },
        { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "880.00", current: "900.00", contribution: "20.00", share_pct: "-2.78" },
      ],
    },
    comparison: { kind: "COMPARISON", available: false, reason: "NO_COMPARABLE_PERIOD", total: null, attributed: null, unattributed: null, items: [] },
  },
  rankings: {
    limit: 10,
    variance: [
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "1099.00", current: "600.00", contribution: "-499.00", share_pct: "69.31" },
      { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "320.00", current: "100.00", contribution: "-220.00", share_pct: "30.56" },
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: null, category_name: null, level: "GROUP", base: "2700.00", current: "2500.00", contribution: "-200.00", share_pct: "27.78" },
      { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SOCIAL_INS", category_name: "Страховые взносы", level: "CATEGORY", base: "180.00", current: "90.00", contribution: "-90.00", share_pct: "12.50" },
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "FUEL", category_name: "Топливо", level: "CATEGORY", base: "100.00", current: "150.00", contribution: "50.00", share_pct: "-6.94" },
      { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "40.00", current: "80.00", contribution: "40.00", share_pct: "-5.56" },
      { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "880.00", current: "900.00", contribution: "20.00", share_pct: "-2.78" },
    ],
    growth: [],
    decline: [],
  },
  data_quality: dataQuality,
  insights: [
    { code: "PLAN_VARIANCE", severity: "INFO", values: { metric: "expenses", amount: "-520.00", pct: "-21.49", fact: "1900.00", plan: "2420.00", direction: "DOWN" } },
    { code: "PLAN_VARIANCE", severity: "INFO", values: { metric: "income", amount: "-200.00", pct: "-7.41", fact: "2500.00", plan: "2700.00", direction: "DOWN" } },
    { code: "TOP_VARIANCE_DRIVER", severity: "INFO", values: { group_code: "PROJECT", group_name: "Проект", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", amount: "-499.00", share_pct: "69.31", direction: "DOWN" } },
    { code: "VARIANCE_UNATTRIBUTED", severity: "INFO", values: { amount: "179.00", total: "-720.00" } },
  ],
  alerts: [
    { code: "LARGE_PLAN_VARIANCE", severity: "ATTENTION", values: { metric: "expenses", amount: "-520.00", pct: "-21.49", threshold_pct: "10.00", direction: "DOWN" } },
    { code: "COMPARISON_UNAVAILABLE", severity: "INFO", values: { reason: "NOT_APPLICABLE_FOR_YTD" } },
    { code: "OPENING_BALANCE_UNCONFIRMED", severity: "INFO", values: { year: 2025 } },
  ],
  filters: { group: null, category: null },
};

export const closedMonthDashboard: DashboardResponse = {
  meta: { year: 2025, month: 3, quarter: null, period_from: null, period_to: null, requested_period_statuses: [], mode: "MONTH", requested_period: "2025-03", requested_periods: ["2025-03"], requested_period_status: "CLOSED", preliminary: false, last_closed_period: "2025-03", fact_through_period: "2025-03", plan_version_code: "SYNTH_2025_V1", opening_balance_confirmed: false, limits_available: false, limits_reason: "NO_LIMITS_INPUT", actualization: { status: "NONE", effective_date: null, missing_periods: [] } },
  finance_summary: {
    groups: [
      { code: "INCOME", name: "Доход", kind: "income", fact: "500.00", plan: "600.00", variance_amount: "-100.00", variance_pct: "-16.67", progress_pct: "83.33", pct_reason: null, share_pct: null },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", fact: "300.00", plan: "300.00", variance_amount: "0.00", variance_pct: "0.00", progress_pct: "100.00", pct_reason: null, share_pct: "41.10" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", fact: "0.00", plan: "100.00", variance_amount: "-100.00", variance_pct: "-100.00", progress_pct: "0.00", pct_reason: null, share_pct: "0.00" },
      { code: "PROJECT", name: "Проект", kind: "expense", fact: "400.00", plan: "500.00", variance_amount: "-100.00", variance_pct: "-20.00", progress_pct: "80.00", pct_reason: null, share_pct: "54.79" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", fact: "30.00", plan: "40.00", variance_amount: "-10.00", variance_pct: "-25.00", progress_pct: "75.00", pct_reason: null, share_pct: "4.11" },
    ],
    totals: {
      income: { fact: "500.00", plan: "600.00", variance_amount: "-100.00", variance_pct: "-16.67", progress_pct: "83.33", pct_reason: null },
      expenses: { fact: "730.00", plan: "940.00", variance_amount: "-210.00", variance_pct: "-22.34", progress_pct: "77.66", pct_reason: null },
      net_cashflow: { fact: "-230.00", plan: "-340.00", variance_amount: "110.00", variance_pct: "32.35", progress_pct: "67.65", pct_reason: null },
    },
    full_year_plan: [
      { code: "INCOME", name: "Доход", kind: "income", plan: "10800.00" },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", plan: "3760.00" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", plan: "420.00" },
      { code: "PROJECT", name: "Проект", kind: "expense", plan: "1100.00" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", plan: "50.00" },
    ],
  },
  plan_fact: {
    groups: [
      {
        code: "INCOME",
        name: "Доход",
        kind: "income",
        plan_level: "GROUP",
        fact: "500.00",
        plan: "600.00",
        variance_amount: "-100.00",
        variance_pct: "-16.67",
        progress_pct: "83.33", pct_reason: null,
        categories: [
          { code: "ADV_SMR", name: "Авансы_СМР", sort_order: 1, fact: "500.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_SMR", name: "Выполнение_СМР", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ADV_PIR", name: "Авансы_ПИР", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_PIR", name: "Выполнение_ПИР", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OTHER_INCOME", name: "Прочие доходы", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PAYROLL",
        name: "ФОТ",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "300.00",
        plan: "300.00",
        variance_amount: "0.00",
        variance_pct: "0.00",
        progress_pct: "100.00", pct_reason: null,
        categories: [
          { code: "SALARY", name: "Заработная плата + НДФЛ", sort_order: 1, fact: "300.00", plan: "300.00", variance_amount: "0.00", variance_pct: "0.00", progress_pct: "100.00", pct_reason: null },
          { code: "SOCIAL_INS", name: "Страховые взносы", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SALARY_CTR", name: "Заработная плата + НДФЛ Центр", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SOCIAL_INS_CTR", name: "Страховые взносы Центр", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PERSONNEL",
        name: "Расходы по персоналу",
        kind: "expense",
        plan_level: "GROUP",
        fact: "0.00",
        plan: "100.00",
        variance_amount: "-100.00",
        variance_pct: "-100.00",
        progress_pct: "0.00", pct_reason: null,
        categories: [
          { code: "CATERING", name: "Услуги по организации питания", sort_order: 1, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ACCOMMODATION", name: "Услуги по проживанию", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "APARTMENT_RENT", name: "Аренда квартир", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PATENTS", name: "Патенты", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "MEDICINE", name: "Медицина", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PPE", name: "СИЗы", sort_order: 6, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "AIR_TICKETS", name: "Авиабилеты", sort_order: 7, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "WORKER_TRANSPORT", name: "Перевозка строителей", sort_order: 8, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PERSONNEL_OTHER", name: "Прочие расходы по персоналу", sort_order: 9, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PROJECT",
        name: "Проект",
        kind: "expense",
        plan_level: "GROUP",
        fact: "400.00",
        plan: "500.00",
        variance_amount: "-100.00",
        variance_pct: "-20.00",
        progress_pct: "80.00", pct_reason: null,
        categories: [
          { code: "MATERIALS", name: "Материалы", sort_order: 1, fact: "400.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EQUIPMENT", name: "Оборудование", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", sort_order: 6, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "FUEL", name: "Топливо", sort_order: 7, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OFFICE_RENT", name: "Аренда офиса и склада", sort_order: 8, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ELECTRICITY", name: "Электроэнергия", sort_order: 9, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SCAFFOLD_RENT", name: "Аренда лесов", sort_order: 10, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", sort_order: 11, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "OTHER",
        name: "Прочие расходы",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "30.00",
        plan: "40.00",
        variance_amount: "-10.00",
        variance_pct: "-25.00",
        progress_pct: "75.00", pct_reason: null,
        categories: [
          { code: "LEASING", name: "Лизинг", sort_order: 1, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "VAT", name: "НДС", sort_order: 2, fact: "30.00", plan: "40.00", variance_amount: "-10.00", variance_pct: "-25.00", progress_pct: "75.00", pct_reason: null },
          { code: "OTHER_EXPENSES", name: "Прочие расходы", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
    ],
  },
  cashflow: {
    opening_balance: "1830.00",
    opening_balance_confirmed: false,
    closing_balance: "1600.00",
    periods: [
      { period: "2025-03", status: "CLOSED", preliminary: false, opening_balance: "1830.00", income: "500.00", expenses: "730.00", net_cashflow: "-230.00", closing_balance: "1600.00" },
    ],
  },
  structures: {
    expenses: {
      total: "730.00",
      items: [
        { code: "PAYROLL", name: "ФОТ", amount: "300.00", share_pct: "41.10" },
        { code: "PERSONNEL", name: "Расходы по персоналу", amount: "0.00", share_pct: "0.00" },
        { code: "PROJECT", name: "Проект", amount: "400.00", share_pct: "54.79" },
        { code: "OTHER", name: "Прочие расходы", amount: "30.00", share_pct: "4.11" },
      ],
    },
    income_categories: {
      total: "500.00",
      items: [
        { code: "ADV_SMR", name: "Авансы_СМР", amount: "500.00", share_pct: "100.00" },
        { code: "EXEC_SMR", name: "Выполнение_СМР", amount: "0.00", share_pct: "0.00" },
        { code: "ADV_PIR", name: "Авансы_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "EXEC_PIR", name: "Выполнение_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "OTHER_INCOME", name: "Прочие доходы", amount: "0.00", share_pct: "0.00" },
      ],
    },
    project_categories: {
      total: "400.00",
      items: [
        { code: "MATERIALS", name: "Материалы", amount: "400.00", share_pct: "100.00" },
        { code: "EQUIPMENT", name: "Оборудование", amount: "0.00", share_pct: "0.00" },
        { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", amount: "0.00", share_pct: "0.00" },
        { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", amount: "0.00", share_pct: "0.00" },
        { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", amount: "0.00", share_pct: "0.00" },
        { code: "FUEL", name: "Топливо", amount: "0.00", share_pct: "0.00" },
        { code: "OFFICE_RENT", name: "Аренда офиса и склада", amount: "0.00", share_pct: "0.00" },
        { code: "ELECTRICITY", name: "Электроэнергия", amount: "0.00", share_pct: "0.00" },
        { code: "SCAFFOLD_RENT", name: "Аренда лесов", amount: "0.00", share_pct: "0.00" },
        { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", amount: "0.00", share_pct: "0.00" },
      ],
    },
  },
  top_expenses: {
    limit: 20,
    total_expenses: "730.00",
    excluded_zero: 24,
    negative_included: 0,
    items: [
      { rank: 1, group_code: "PROJECT", group_name: "Проект", category_code: "MATERIALS", category_name: "Материалы", amount: "400.00", share_pct: "54.79" },
      { rank: 2, group_code: "PAYROLL", group_name: "ФОТ", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", amount: "300.00", share_pct: "41.10" },
      { rank: 3, group_code: "OTHER", group_name: "Прочие расходы", category_code: "VAT", category_name: "НДС", amount: "30.00", share_pct: "4.11" },
    ],
  },
  dynamics: {
    periods: [
      { period: "2025-01", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "650.00", net_cashflow_fact: "350.00", income_plan: "1200.00", expenses_plan: "780.00", net_cashflow_plan: "420.00", closing_balance_fact: "1350.00", income_fact_cumulative: "1000.00", expenses_fact_cumulative: "650.00", net_cashflow_fact_cumulative: "350.00", income_plan_cumulative: "1200.00", expenses_plan_cumulative: "780.00", net_cashflow_plan_cumulative: "420.00" },
      { period: "2025-02", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "520.00", net_cashflow_fact: "480.00", income_plan: "900.00", expenses_plan: "700.00", net_cashflow_plan: "200.00", closing_balance_fact: "1830.00", income_fact_cumulative: "2000.00", expenses_fact_cumulative: "1170.00", net_cashflow_fact_cumulative: "830.00", income_plan_cumulative: "2100.00", expenses_plan_cumulative: "1480.00", net_cashflow_plan_cumulative: "620.00" },
      { period: "2025-03", status: "CLOSED", preliminary: false, income_fact: "500.00", expenses_fact: "730.00", net_cashflow_fact: "-230.00", income_plan: "600.00", expenses_plan: "940.00", net_cashflow_plan: "-340.00", closing_balance_fact: "1600.00", income_fact_cumulative: "2500.00", expenses_fact_cumulative: "1900.00", net_cashflow_fact_cumulative: "600.00", income_plan_cumulative: "2700.00", expenses_plan_cumulative: "2420.00", net_cashflow_plan_cumulative: "280.00" },
      { period: "2025-04", status: "OPEN", preliminary: true, income_fact: "100.00", expenses_fact: "310.00", net_cashflow_fact: "-210.00", income_plan: "100.00", expenses_plan: "510.00", net_cashflow_plan: "-410.00", closing_balance_fact: "1390.00", income_fact_cumulative: "2600.00", expenses_fact_cumulative: "2210.00", net_cashflow_fact_cumulative: "390.00", income_plan_cumulative: "2800.00", expenses_plan_cumulative: "2930.00", net_cashflow_plan_cumulative: "-130.00" },
      { period: "2025-05", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "3800.00", expenses_plan_cumulative: "3230.00", net_cashflow_plan_cumulative: "570.00" },
      { period: "2025-06", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "4800.00", expenses_plan_cumulative: "3530.00", net_cashflow_plan_cumulative: "1270.00" },
      { period: "2025-07", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "5800.00", expenses_plan_cumulative: "3830.00", net_cashflow_plan_cumulative: "1970.00" },
      { period: "2025-08", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "6800.00", expenses_plan_cumulative: "4130.00", net_cashflow_plan_cumulative: "2670.00" },
      { period: "2025-09", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "7800.00", expenses_plan_cumulative: "4430.00", net_cashflow_plan_cumulative: "3370.00" },
      { period: "2025-10", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "8800.00", expenses_plan_cumulative: "4730.00", net_cashflow_plan_cumulative: "4070.00" },
      { period: "2025-11", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "9800.00", expenses_plan_cumulative: "5030.00", net_cashflow_plan_cumulative: "4770.00" },
      { period: "2025-12", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "10800.00", expenses_plan_cumulative: "5330.00", net_cashflow_plan_cumulative: "5470.00" },
    ],
  },
  headcount: {
    requested_period_status: "CLOSED",
    preliminary: false,
    last_closed_period: "2025-03",
    average_closed_actual: [
      { code: "WORKERS", average: "108.00" },
      { code: "WORKERS_BUILDERS", average: null },
      { code: "RSIS", average: "20.00" },
      { code: "WORKERS_DRIVERS", average: null },
    ],
    average_periods: ["2025-01", "2025-02", "2025-03"],
    periods: [
      {
        period: "2025-03",
        status: "CLOSED",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: 111, variance_count: 1, variance_pct: "0.91" },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
    ],
  },
  limits: { available: false, reason: "NO_LIMITS_INPUT", details: "Для года нет применённой загрузки входных значений лимитов (LIMITS_INPUT): бюджеты, исторический факт и лимиты ГГЭ не заданы." },
  selected_period: marchPeriod,
  ytd: ytdSummary,
  comparison: {
    available: true,
    reason: null,
    basis: "PREVIOUS",
    adjacent: true,
    current: marchPeriod,
    previous: februaryPeriod,
    totals: [
      { key: "income", name: "Доходы", kind: "income", current: "500.00", previous: "1000.00", delta: "-500.00", delta_pct: "-50.00", direction: "DOWN", delta_pct_reason: null },
      { key: "expenses", name: "Расходы", kind: "expense", current: "730.00", previous: "520.00", delta: "210.00", delta_pct: "40.38", direction: "UP", delta_pct_reason: null },
      { key: "net_cashflow", name: "Денежный результат", kind: null, current: "-230.00", previous: "480.00", delta: "-710.00", delta_pct: null, direction: "DOWN", delta_pct_reason: "SIGN_MISMATCH" },
    ],
    groups: [
      { key: "INCOME", name: "Доход", kind: "income", current: "500.00", previous: "1000.00", delta: "-500.00", delta_pct: "-50.00", direction: "DOWN", delta_pct_reason: null },
      { key: "PAYROLL", name: "ФОТ", kind: "expense", current: "300.00", previous: "390.00", delta: "-90.00", delta_pct: "-23.08", direction: "DOWN", delta_pct_reason: null },
      { key: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", current: "0.00", previous: "0.00", delta: "0.00", delta_pct: null, direction: "FLAT", delta_pct_reason: "ZERO_BASE" },
      { key: "PROJECT", name: "Проект", kind: "expense", current: "400.00", previous: "150.00", delta: "250.00", delta_pct: "166.67", direction: "UP", delta_pct_reason: null },
      { key: "OTHER", name: "Прочие расходы", kind: "expense", current: "30.00", previous: "-20.00", delta: "50.00", delta_pct: null, direction: "UP", delta_pct_reason: "SIGN_MISMATCH" },
    ],
  },
  drivers: {
    variance: {
      kind: "VARIANCE",
      available: true,
      reason: null,
      total: "-310.00",
      attributed: "-310.00",
      unattributed: "0.00",
      items: [
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: null, category_name: null, level: "GROUP", base: "600.00", current: "500.00", contribution: "-100.00", share_pct: "32.26" },
        { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "32.26" },
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "500.00", current: "400.00", contribution: "-100.00", share_pct: "32.26" },
        { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "40.00", current: "30.00", contribution: "-10.00", share_pct: "3.23" },
        { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "300.00", current: "300.00", contribution: "0.00", share_pct: "0.00" },
      ],
    },
    comparison: {
      kind: "COMPARISON",
      available: true,
      reason: null,
      total: "-290.00",
      attributed: "-290.00",
      unattributed: "0.00",
      items: [
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "0.00", current: "400.00", contribution: "400.00", share_pct: "-137.93" },
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "ADV_SMR", category_name: "Авансы_СМР", level: "CATEGORY", base: "800.00", current: "500.00", contribution: "-300.00", share_pct: "103.45" },
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "EXEC_SMR", category_name: "Выполнение_СМР", level: "CATEGORY", base: "200.00", current: "0.00", contribution: "-200.00", share_pct: "68.97" },
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "FUEL", category_name: "Топливо", level: "CATEGORY", base: "150.00", current: "0.00", contribution: "-150.00", share_pct: "51.72" },
        { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SOCIAL_INS", category_name: "Страховые взносы", level: "CATEGORY", base: "90.00", current: "0.00", contribution: "-90.00", share_pct: "31.03" },
        { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "0.00", current: "30.00", contribution: "30.00", share_pct: "-10.34" },
        { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "OTHER_EXPENSES", category_name: "Прочие расходы", level: "CATEGORY", base: "-20.00", current: "0.00", contribution: "20.00", share_pct: "-6.90" },
      ],
    },
  },
  rankings: {
    limit: 10,
    variance: [
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: null, category_name: null, level: "GROUP", base: "600.00", current: "500.00", contribution: "-100.00", share_pct: "32.26" },
      { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "32.26" },
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "500.00", current: "400.00", contribution: "-100.00", share_pct: "32.26" },
      { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "40.00", current: "30.00", contribution: "-10.00", share_pct: "3.23" },
      { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "300.00", current: "300.00", contribution: "0.00", share_pct: "0.00" },
    ],
    growth: [
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "0.00", current: "400.00", contribution: "400.00", share_pct: "-137.93" },
      { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "0.00", current: "30.00", contribution: "30.00", share_pct: "-10.34" },
      { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "OTHER_EXPENSES", category_name: "Прочие расходы", level: "CATEGORY", base: "-20.00", current: "0.00", contribution: "20.00", share_pct: "-6.90" },
    ],
    decline: [
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "ADV_SMR", category_name: "Авансы_СМР", level: "CATEGORY", base: "800.00", current: "500.00", contribution: "-300.00", share_pct: "103.45" },
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "EXEC_SMR", category_name: "Выполнение_СМР", level: "CATEGORY", base: "200.00", current: "0.00", contribution: "-200.00", share_pct: "68.97" },
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "FUEL", category_name: "Топливо", level: "CATEGORY", base: "150.00", current: "0.00", contribution: "-150.00", share_pct: "51.72" },
      { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SOCIAL_INS", category_name: "Страховые взносы", level: "CATEGORY", base: "90.00", current: "0.00", contribution: "-90.00", share_pct: "31.03" },
    ],
  },
  data_quality: dataQuality,
  insights: [
    { code: "PLAN_VARIANCE", severity: "INFO", values: { metric: "expenses", amount: "-210.00", pct: "-22.34", fact: "730.00", plan: "940.00", direction: "DOWN" } },
    { code: "PLAN_VARIANCE", severity: "INFO", values: { metric: "income", amount: "-100.00", pct: "-16.67", fact: "500.00", plan: "600.00", direction: "DOWN" } },
    { code: "COMPARISON_CHANGE", severity: "INFO", values: { metric: "expenses", amount: "210.00", pct: "40.38", current_period: "2025-03", previous_period: "2025-02", current_quarter: null, previous_quarter: null, direction: "UP" } },
    { code: "TOP_VARIANCE_DRIVER", severity: "INFO", values: { group_code: "INCOME", group_name: "Доход", category_code: null, category_name: null, level: "GROUP", amount: "-100.00", share_pct: "32.26", direction: "DOWN" } },
    { code: "TOP_GROWTH_DRIVER", severity: "INFO", values: { group_code: "PROJECT", group_name: "Проект", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", amount: "400.00", share_pct: "-137.93", direction: "UP" } },
  ],
  alerts: [
    { code: "LARGE_PLAN_VARIANCE", severity: "ATTENTION", values: { metric: "expenses", amount: "-210.00", pct: "-22.34", threshold_pct: "10.00", direction: "DOWN" } },
    { code: "LARGE_PLAN_VARIANCE", severity: "ATTENTION", values: { metric: "income", amount: "-100.00", pct: "-16.67", threshold_pct: "10.00", direction: "DOWN" } },
    { code: "LARGE_COMPARISON_CHANGE", severity: "ATTENTION", values: { metric: "income", amount: "-500.00", pct: "-50.00", threshold_pct: "20.00", direction: "DOWN" } },
    { code: "LARGE_COMPARISON_CHANGE", severity: "ATTENTION", values: { metric: "expenses", amount: "210.00", pct: "40.38", threshold_pct: "20.00", direction: "UP" } },
    { code: "OPENING_BALANCE_UNCONFIRMED", severity: "INFO", values: { year: 2025 } },
  ],
  filters: { group: null, category: null },
};

export const openMonthDashboard: DashboardResponse = {
  meta: { year: 2025, month: 4, quarter: null, period_from: null, period_to: null, requested_period_statuses: [], mode: "MONTH", requested_period: "2025-04", requested_periods: ["2025-04"], requested_period_status: "OPEN", preliminary: true, last_closed_period: "2025-03", fact_through_period: "2025-03", plan_version_code: "SYNTH_2025_V1", opening_balance_confirmed: false, limits_available: false, limits_reason: "NO_LIMITS_INPUT", actualization: { status: "NONE", effective_date: null, missing_periods: [] } },
  finance_summary: {
    groups: [
      { code: "INCOME", name: "Доход", kind: "income", fact: "100.00", plan: "100.00", variance_amount: "0.00", variance_pct: "0.00", progress_pct: "100.00", pct_reason: null, share_pct: null },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", fact: "310.00", plan: "300.00", variance_amount: "10.00", variance_pct: "3.33", progress_pct: "103.33", pct_reason: null, share_pct: "100.00" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", fact: "0.00", plan: "100.00", variance_amount: "-100.00", variance_pct: "-100.00", progress_pct: "0.00", pct_reason: null, share_pct: "0.00" },
      { code: "PROJECT", name: "Проект", kind: "expense", fact: "0.00", plan: "100.00", variance_amount: "-100.00", variance_pct: "-100.00", progress_pct: "0.00", pct_reason: null, share_pct: "0.00" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", fact: "0.00", plan: "10.00", variance_amount: "-10.00", variance_pct: "-100.00", progress_pct: "0.00", pct_reason: null, share_pct: "0.00" },
    ],
    totals: {
      income: { fact: "100.00", plan: "100.00", variance_amount: "0.00", variance_pct: "0.00", progress_pct: "100.00", pct_reason: null },
      expenses: { fact: "310.00", plan: "510.00", variance_amount: "-200.00", variance_pct: "-39.22", progress_pct: "60.78", pct_reason: null },
      net_cashflow: { fact: "-210.00", plan: "-410.00", variance_amount: "200.00", variance_pct: "48.78", progress_pct: "51.22", pct_reason: null },
    },
    full_year_plan: [
      { code: "INCOME", name: "Доход", kind: "income", plan: "10800.00" },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", plan: "3760.00" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", plan: "420.00" },
      { code: "PROJECT", name: "Проект", kind: "expense", plan: "1100.00" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", plan: "50.00" },
    ],
  },
  plan_fact: {
    groups: [
      {
        code: "INCOME",
        name: "Доход",
        kind: "income",
        plan_level: "GROUP",
        fact: "100.00",
        plan: "100.00",
        variance_amount: "0.00",
        variance_pct: "0.00",
        progress_pct: "100.00", pct_reason: null,
        categories: [
          { code: "ADV_SMR", name: "Авансы_СМР", sort_order: 1, fact: "100.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_SMR", name: "Выполнение_СМР", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ADV_PIR", name: "Авансы_ПИР", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_PIR", name: "Выполнение_ПИР", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OTHER_INCOME", name: "Прочие доходы", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PAYROLL",
        name: "ФОТ",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "310.00",
        plan: "300.00",
        variance_amount: "10.00",
        variance_pct: "3.33",
        progress_pct: "103.33", pct_reason: null,
        categories: [
          { code: "SALARY", name: "Заработная плата + НДФЛ", sort_order: 1, fact: "310.00", plan: "300.00", variance_amount: "10.00", variance_pct: "3.33", progress_pct: "103.33", pct_reason: null },
          { code: "SOCIAL_INS", name: "Страховые взносы", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SALARY_CTR", name: "Заработная плата + НДФЛ Центр", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SOCIAL_INS_CTR", name: "Страховые взносы Центр", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PERSONNEL",
        name: "Расходы по персоналу",
        kind: "expense",
        plan_level: "GROUP",
        fact: "0.00",
        plan: "100.00",
        variance_amount: "-100.00",
        variance_pct: "-100.00",
        progress_pct: "0.00", pct_reason: null,
        categories: [
          { code: "CATERING", name: "Услуги по организации питания", sort_order: 1, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ACCOMMODATION", name: "Услуги по проживанию", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "APARTMENT_RENT", name: "Аренда квартир", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PATENTS", name: "Патенты", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "MEDICINE", name: "Медицина", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PPE", name: "СИЗы", sort_order: 6, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "AIR_TICKETS", name: "Авиабилеты", sort_order: 7, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "WORKER_TRANSPORT", name: "Перевозка строителей", sort_order: 8, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PERSONNEL_OTHER", name: "Прочие расходы по персоналу", sort_order: 9, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PROJECT",
        name: "Проект",
        kind: "expense",
        plan_level: "GROUP",
        fact: "0.00",
        plan: "100.00",
        variance_amount: "-100.00",
        variance_pct: "-100.00",
        progress_pct: "0.00", pct_reason: null,
        categories: [
          { code: "MATERIALS", name: "Материалы", sort_order: 1, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EQUIPMENT", name: "Оборудование", sort_order: 2, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", sort_order: 4, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", sort_order: 5, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", sort_order: 6, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "FUEL", name: "Топливо", sort_order: 7, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OFFICE_RENT", name: "Аренда офиса и склада", sort_order: 8, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ELECTRICITY", name: "Электроэнергия", sort_order: 9, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SCAFFOLD_RENT", name: "Аренда лесов", sort_order: 10, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", sort_order: 11, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "OTHER",
        name: "Прочие расходы",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: "0.00",
        plan: "10.00",
        variance_amount: "-10.00",
        variance_pct: "-100.00",
        progress_pct: "0.00", pct_reason: null,
        categories: [
          { code: "LEASING", name: "Лизинг", sort_order: 1, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "VAT", name: "НДС", sort_order: 2, fact: "0.00", plan: "10.00", variance_amount: "-10.00", variance_pct: "-100.00", progress_pct: "0.00", pct_reason: null },
          { code: "OTHER_EXPENSES", name: "Прочие расходы", sort_order: 3, fact: "0.00", plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
    ],
  },
  cashflow: {
    opening_balance: "1600.00",
    opening_balance_confirmed: false,
    closing_balance: "1390.00",
    periods: [
      { period: "2025-04", status: "OPEN", preliminary: true, opening_balance: "1600.00", income: "100.00", expenses: "310.00", net_cashflow: "-210.00", closing_balance: "1390.00" },
    ],
  },
  structures: {
    expenses: {
      total: "310.00",
      items: [
        { code: "PAYROLL", name: "ФОТ", amount: "310.00", share_pct: "100.00" },
        { code: "PERSONNEL", name: "Расходы по персоналу", amount: "0.00", share_pct: "0.00" },
        { code: "PROJECT", name: "Проект", amount: "0.00", share_pct: "0.00" },
        { code: "OTHER", name: "Прочие расходы", amount: "0.00", share_pct: "0.00" },
      ],
    },
    income_categories: {
      total: "100.00",
      items: [
        { code: "ADV_SMR", name: "Авансы_СМР", amount: "100.00", share_pct: "100.00" },
        { code: "EXEC_SMR", name: "Выполнение_СМР", amount: "0.00", share_pct: "0.00" },
        { code: "ADV_PIR", name: "Авансы_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "EXEC_PIR", name: "Выполнение_ПИР", amount: "0.00", share_pct: "0.00" },
        { code: "OTHER_INCOME", name: "Прочие доходы", amount: "0.00", share_pct: "0.00" },
      ],
    },
    project_categories: {
      total: "0.00",
      items: [
        { code: "MATERIALS", name: "Материалы", amount: "0.00", share_pct: null },
        { code: "EQUIPMENT", name: "Оборудование", amount: "0.00", share_pct: null },
        { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", amount: "0.00", share_pct: null },
        { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", amount: "0.00", share_pct: null },
        { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", amount: "0.00", share_pct: null },
        { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", amount: "0.00", share_pct: null },
        { code: "FUEL", name: "Топливо", amount: "0.00", share_pct: null },
        { code: "OFFICE_RENT", name: "Аренда офиса и склада", amount: "0.00", share_pct: null },
        { code: "ELECTRICITY", name: "Электроэнергия", amount: "0.00", share_pct: null },
        { code: "SCAFFOLD_RENT", name: "Аренда лесов", amount: "0.00", share_pct: null },
        { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", amount: "0.00", share_pct: null },
      ],
    },
  },
  top_expenses: {
    limit: 20,
    total_expenses: "310.00",
    excluded_zero: 26,
    negative_included: 0,
    items: [
      { rank: 1, group_code: "PAYROLL", group_name: "ФОТ", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", amount: "310.00", share_pct: "100.00" },
    ],
  },
  dynamics: {
    periods: [
      { period: "2025-01", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "650.00", net_cashflow_fact: "350.00", income_plan: "1200.00", expenses_plan: "780.00", net_cashflow_plan: "420.00", closing_balance_fact: "1350.00", income_fact_cumulative: "1000.00", expenses_fact_cumulative: "650.00", net_cashflow_fact_cumulative: "350.00", income_plan_cumulative: "1200.00", expenses_plan_cumulative: "780.00", net_cashflow_plan_cumulative: "420.00" },
      { period: "2025-02", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "520.00", net_cashflow_fact: "480.00", income_plan: "900.00", expenses_plan: "700.00", net_cashflow_plan: "200.00", closing_balance_fact: "1830.00", income_fact_cumulative: "2000.00", expenses_fact_cumulative: "1170.00", net_cashflow_fact_cumulative: "830.00", income_plan_cumulative: "2100.00", expenses_plan_cumulative: "1480.00", net_cashflow_plan_cumulative: "620.00" },
      { period: "2025-03", status: "CLOSED", preliminary: false, income_fact: "500.00", expenses_fact: "730.00", net_cashflow_fact: "-230.00", income_plan: "600.00", expenses_plan: "940.00", net_cashflow_plan: "-340.00", closing_balance_fact: "1600.00", income_fact_cumulative: "2500.00", expenses_fact_cumulative: "1900.00", net_cashflow_fact_cumulative: "600.00", income_plan_cumulative: "2700.00", expenses_plan_cumulative: "2420.00", net_cashflow_plan_cumulative: "280.00" },
      { period: "2025-04", status: "OPEN", preliminary: true, income_fact: "100.00", expenses_fact: "310.00", net_cashflow_fact: "-210.00", income_plan: "100.00", expenses_plan: "510.00", net_cashflow_plan: "-410.00", closing_balance_fact: "1390.00", income_fact_cumulative: "2600.00", expenses_fact_cumulative: "2210.00", net_cashflow_fact_cumulative: "390.00", income_plan_cumulative: "2800.00", expenses_plan_cumulative: "2930.00", net_cashflow_plan_cumulative: "-130.00" },
      { period: "2025-05", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "3800.00", expenses_plan_cumulative: "3230.00", net_cashflow_plan_cumulative: "570.00" },
      { period: "2025-06", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "4800.00", expenses_plan_cumulative: "3530.00", net_cashflow_plan_cumulative: "1270.00" },
      { period: "2025-07", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "5800.00", expenses_plan_cumulative: "3830.00", net_cashflow_plan_cumulative: "1970.00" },
      { period: "2025-08", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "6800.00", expenses_plan_cumulative: "4130.00", net_cashflow_plan_cumulative: "2670.00" },
      { period: "2025-09", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "7800.00", expenses_plan_cumulative: "4430.00", net_cashflow_plan_cumulative: "3370.00" },
      { period: "2025-10", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "8800.00", expenses_plan_cumulative: "4730.00", net_cashflow_plan_cumulative: "4070.00" },
      { period: "2025-11", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "9800.00", expenses_plan_cumulative: "5030.00", net_cashflow_plan_cumulative: "4770.00" },
      { period: "2025-12", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "10800.00", expenses_plan_cumulative: "5330.00", net_cashflow_plan_cumulative: "5470.00" },
    ],
  },
  headcount: {
    requested_period_status: "OPEN",
    preliminary: true,
    last_closed_period: "2025-03",
    average_closed_actual: [
      { code: "WORKERS", average: "108.00" },
      { code: "WORKERS_BUILDERS", average: null },
      { code: "RSIS", average: "20.00" },
      { code: "WORKERS_DRIVERS", average: null },
    ],
    average_periods: ["2025-01", "2025-02", "2025-03"],
    periods: [
      {
        period: "2025-04",
        status: "OPEN",
        preliminary: true,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: 200, variance_count: 90, variance_pct: "81.82" },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: 25, variance_count: 5, variance_pct: "25.00" },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
    ],
  },
  limits: { available: false, reason: "NO_LIMITS_INPUT", details: "Для года нет применённой загрузки входных значений лимитов (LIMITS_INPUT): бюджеты, исторический факт и лимиты ГГЭ не заданы." },
  selected_period: aprilPeriod,
  ytd: ytdSummary,
  comparison: {
    available: true,
    reason: null,
    basis: "PREVIOUS",
    adjacent: true,
    current: aprilPeriod,
    previous: marchPeriod,
    totals: [
      { key: "income", name: "Доходы", kind: "income", current: "100.00", previous: "500.00", delta: "-400.00", delta_pct: "-80.00", direction: "DOWN", delta_pct_reason: null },
      { key: "expenses", name: "Расходы", kind: "expense", current: "310.00", previous: "730.00", delta: "-420.00", delta_pct: "-57.53", direction: "DOWN", delta_pct_reason: null },
      { key: "net_cashflow", name: "Денежный результат", kind: null, current: "-210.00", previous: "-230.00", delta: "20.00", delta_pct: "8.70", direction: "UP", delta_pct_reason: null },
    ],
    groups: [
      { key: "INCOME", name: "Доход", kind: "income", current: "100.00", previous: "500.00", delta: "-400.00", delta_pct: "-80.00", direction: "DOWN", delta_pct_reason: null },
      { key: "PAYROLL", name: "ФОТ", kind: "expense", current: "310.00", previous: "300.00", delta: "10.00", delta_pct: "3.33", direction: "UP", delta_pct_reason: null },
      { key: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", current: "0.00", previous: "0.00", delta: "0.00", delta_pct: null, direction: "FLAT", delta_pct_reason: "ZERO_BASE" },
      { key: "PROJECT", name: "Проект", kind: "expense", current: "0.00", previous: "400.00", delta: "-400.00", delta_pct: "-100.00", direction: "DOWN", delta_pct_reason: null },
      { key: "OTHER", name: "Прочие расходы", kind: "expense", current: "0.00", previous: "30.00", delta: "-30.00", delta_pct: "-100.00", direction: "DOWN", delta_pct_reason: null },
    ],
  },
  drivers: {
    variance: {
      kind: "VARIANCE",
      available: true,
      reason: null,
      total: "-200.00",
      attributed: "-200.00",
      unattributed: "0.00",
      items: [
        { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "50.00" },
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "50.00" },
        { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "300.00", current: "310.00", contribution: "10.00", share_pct: "-5.00" },
        { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "10.00", current: "0.00", contribution: "-10.00", share_pct: "5.00" },
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "100.00", contribution: "0.00", share_pct: "0.00" },
      ],
    },
    comparison: {
      kind: "COMPARISON",
      available: true,
      reason: null,
      total: "-820.00",
      attributed: "-820.00",
      unattributed: "0.00",
      items: [
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "ADV_SMR", category_name: "Авансы_СМР", level: "CATEGORY", base: "500.00", current: "100.00", contribution: "-400.00", share_pct: "48.78" },
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "400.00", current: "0.00", contribution: "-400.00", share_pct: "48.78" },
        { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "30.00", current: "0.00", contribution: "-30.00", share_pct: "3.66" },
        { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "300.00", current: "310.00", contribution: "10.00", share_pct: "-1.22" },
      ],
    },
  },
  rankings: {
    limit: 10,
    variance: [
      { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "50.00" },
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "50.00" },
      { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "300.00", current: "310.00", contribution: "10.00", share_pct: "-5.00" },
      { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "10.00", current: "0.00", contribution: "-10.00", share_pct: "5.00" },
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: null, category_name: null, level: "GROUP", base: "100.00", current: "100.00", contribution: "0.00", share_pct: "0.00" },
    ],
    growth: [
      { group_code: "PAYROLL", group_name: "ФОТ", kind: "expense", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", level: "CATEGORY", base: "300.00", current: "310.00", contribution: "10.00", share_pct: "-1.22" },
    ],
    decline: [
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "ADV_SMR", category_name: "Авансы_СМР", level: "CATEGORY", base: "500.00", current: "100.00", contribution: "-400.00", share_pct: "48.78" },
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "400.00", current: "0.00", contribution: "-400.00", share_pct: "48.78" },
      { group_code: "OTHER", group_name: "Прочие расходы", kind: "expense", category_code: "VAT", category_name: "НДС", level: "CATEGORY", base: "30.00", current: "0.00", contribution: "-30.00", share_pct: "3.66" },
    ],
  },
  data_quality: dataQuality,
  insights: [
    { code: "PERIOD_PRELIMINARY", severity: "INFO", values: { period: "2025-04", quarter: null } },
    { code: "PLAN_VARIANCE", severity: "INFO", values: { metric: "expenses", amount: "-200.00", pct: "-39.22", fact: "310.00", plan: "510.00", direction: "DOWN" } },
    { code: "PLAN_VARIANCE", severity: "INFO", values: { metric: "income", amount: "0.00", pct: "0.00", fact: "100.00", plan: "100.00", direction: "FLAT" } },
    { code: "COMPARISON_CHANGE", severity: "INFO", values: { metric: "expenses", amount: "-420.00", pct: "-57.53", current_period: "2025-04", previous_period: "2025-03", current_quarter: null, previous_quarter: null, direction: "DOWN" } },
    { code: "TOP_VARIANCE_DRIVER", severity: "INFO", values: { group_code: "PERSONNEL", group_name: "Расходы по персоналу", category_code: null, category_name: null, level: "GROUP", amount: "-100.00", share_pct: "50.00", direction: "DOWN" } },
  ],
  alerts: [
    { code: "PERIOD_PRELIMINARY", severity: "INFO", values: { period: "2025-04", quarter: null } },
    { code: "LARGE_PLAN_VARIANCE", severity: "ATTENTION", values: { metric: "expenses", amount: "-200.00", pct: "-39.22", threshold_pct: "10.00", direction: "DOWN" } },
    { code: "LARGE_COMPARISON_CHANGE", severity: "ATTENTION", values: { metric: "income", amount: "-400.00", pct: "-80.00", threshold_pct: "20.00", direction: "DOWN" } },
    { code: "LARGE_COMPARISON_CHANGE", severity: "ATTENTION", values: { metric: "expenses", amount: "-420.00", pct: "-57.53", threshold_pct: "20.00", direction: "DOWN" } },
    { code: "OPENING_BALANCE_UNCONFIRMED", severity: "INFO", values: { year: 2025 } },
  ],
  filters: { group: null, category: null },
};

export const noDataMonthDashboard: DashboardResponse = {
  meta: { year: 2025, month: 5, quarter: null, period_from: null, period_to: null, requested_period_statuses: [], mode: "MONTH", requested_period: "2025-05", requested_periods: ["2025-05"], requested_period_status: "NO_DATA", preliminary: false, last_closed_period: "2025-03", fact_through_period: "2025-03", plan_version_code: "SYNTH_2025_V1", opening_balance_confirmed: false, limits_available: false, limits_reason: "NO_LIMITS_INPUT", actualization: { status: "NONE", effective_date: null, missing_periods: [] } },
  finance_summary: {
    groups: [
      { code: "INCOME", name: "Доход", kind: "income", fact: null, plan: "1000.00", variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null, share_pct: null },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", fact: null, plan: "300.00", variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null, share_pct: null },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null, share_pct: null },
      { code: "PROJECT", name: "Проект", kind: "expense", fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null, share_pct: null },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null, share_pct: null },
    ],
    totals: {
      income: { fact: null, plan: "1000.00", variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
      expenses: { fact: null, plan: "300.00", variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
      net_cashflow: { fact: null, plan: "700.00", variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
    },
    full_year_plan: [
      { code: "INCOME", name: "Доход", kind: "income", plan: "10800.00" },
      { code: "PAYROLL", name: "ФОТ", kind: "expense", plan: "3760.00" },
      { code: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", plan: "420.00" },
      { code: "PROJECT", name: "Проект", kind: "expense", plan: "1100.00" },
      { code: "OTHER", name: "Прочие расходы", kind: "expense", plan: "50.00" },
    ],
  },
  plan_fact: {
    groups: [
      {
        code: "INCOME",
        name: "Доход",
        kind: "income",
        plan_level: "GROUP",
        fact: null,
        plan: "1000.00",
        variance_amount: null,
        variance_pct: null,
        progress_pct: null, pct_reason: null,
        categories: [
          { code: "ADV_SMR", name: "Авансы_СМР", sort_order: 1, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_SMR", name: "Выполнение_СМР", sort_order: 2, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ADV_PIR", name: "Авансы_ПИР", sort_order: 3, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EXEC_PIR", name: "Выполнение_ПИР", sort_order: 4, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OTHER_INCOME", name: "Прочие доходы", sort_order: 5, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PAYROLL",
        name: "ФОТ",
        kind: "expense",
        plan_level: "CATEGORY",
        fact: null,
        plan: "300.00",
        variance_amount: null,
        variance_pct: null,
        progress_pct: null, pct_reason: null,
        categories: [
          { code: "SALARY", name: "Заработная плата + НДФЛ", sort_order: 1, fact: null, plan: "300.00", variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SOCIAL_INS", name: "Страховые взносы", sort_order: 2, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SALARY_CTR", name: "Заработная плата + НДФЛ Центр", sort_order: 3, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SOCIAL_INS_CTR", name: "Страховые взносы Центр", sort_order: 4, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PERSONNEL",
        name: "Расходы по персоналу",
        kind: "expense",
        plan_level: "NONE",
        fact: null,
        plan: null,
        variance_amount: null,
        variance_pct: null,
        progress_pct: null, pct_reason: null,
        categories: [
          { code: "CATERING", name: "Услуги по организации питания", sort_order: 1, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ACCOMMODATION", name: "Услуги по проживанию", sort_order: 2, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "APARTMENT_RENT", name: "Аренда квартир", sort_order: 3, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PATENTS", name: "Патенты", sort_order: 4, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "MEDICINE", name: "Медицина", sort_order: 5, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PPE", name: "СИЗы", sort_order: 6, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "AIR_TICKETS", name: "Авиабилеты", sort_order: 7, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "WORKER_TRANSPORT", name: "Перевозка строителей", sort_order: 8, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "PERSONNEL_OTHER", name: "Прочие расходы по персоналу", sort_order: 9, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "PROJECT",
        name: "Проект",
        kind: "expense",
        plan_level: "NONE",
        fact: null,
        plan: null,
        variance_amount: null,
        variance_pct: null,
        progress_pct: null, pct_reason: null,
        categories: [
          { code: "MATERIALS", name: "Материалы", sort_order: 1, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "EQUIPMENT", name: "Оборудование", sort_order: 2, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_SMR", name: "Субподряд_СМР", sort_order: 3, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SUBCONTRACT_PIR", name: "Субподряд_ПИР", sort_order: 4, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPECIAL_MACHINERY", name: "Услуги спец техники", sort_order: 5, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SPARE_PARTS", name: "Запасные части и обслуживание транспорта", sort_order: 6, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "FUEL", name: "Топливо", sort_order: 7, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OFFICE_RENT", name: "Аренда офиса и склада", sort_order: 8, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "ELECTRICITY", name: "Электроэнергия", sort_order: 9, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SCAFFOLD_RENT", name: "Аренда лесов", sort_order: 10, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "SITE_MAINTENANCE", name: "Расходы на содержание офиса/площадки", sort_order: 11, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
      {
        code: "OTHER",
        name: "Прочие расходы",
        kind: "expense",
        plan_level: "NONE",
        fact: null,
        plan: null,
        variance_amount: null,
        variance_pct: null,
        progress_pct: null, pct_reason: null,
        categories: [
          { code: "LEASING", name: "Лизинг", sort_order: 1, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "VAT", name: "НДС", sort_order: 2, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
          { code: "OTHER_EXPENSES", name: "Прочие расходы", sort_order: 3, fact: null, plan: null, variance_amount: null, variance_pct: null, progress_pct: null, pct_reason: null },
        ],
      },
    ],
  },
  cashflow: {
    opening_balance: null,
    opening_balance_confirmed: false,
    closing_balance: null,
    periods: [],
  },
  structures: {
    expenses: {
      total: null,
      items: [],
    },
    income_categories: {
      total: null,
      items: [],
    },
    project_categories: {
      total: null,
      items: [],
    },
  },
  top_expenses: {
    limit: 20,
    total_expenses: null,
    excluded_zero: 0,
    negative_included: 0,
    items: [],
  },
  dynamics: {
    periods: [
      { period: "2025-01", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "650.00", net_cashflow_fact: "350.00", income_plan: "1200.00", expenses_plan: "780.00", net_cashflow_plan: "420.00", closing_balance_fact: "1350.00", income_fact_cumulative: "1000.00", expenses_fact_cumulative: "650.00", net_cashflow_fact_cumulative: "350.00", income_plan_cumulative: "1200.00", expenses_plan_cumulative: "780.00", net_cashflow_plan_cumulative: "420.00" },
      { period: "2025-02", status: "CLOSED", preliminary: false, income_fact: "1000.00", expenses_fact: "520.00", net_cashflow_fact: "480.00", income_plan: "900.00", expenses_plan: "700.00", net_cashflow_plan: "200.00", closing_balance_fact: "1830.00", income_fact_cumulative: "2000.00", expenses_fact_cumulative: "1170.00", net_cashflow_fact_cumulative: "830.00", income_plan_cumulative: "2100.00", expenses_plan_cumulative: "1480.00", net_cashflow_plan_cumulative: "620.00" },
      { period: "2025-03", status: "CLOSED", preliminary: false, income_fact: "500.00", expenses_fact: "730.00", net_cashflow_fact: "-230.00", income_plan: "600.00", expenses_plan: "940.00", net_cashflow_plan: "-340.00", closing_balance_fact: "1600.00", income_fact_cumulative: "2500.00", expenses_fact_cumulative: "1900.00", net_cashflow_fact_cumulative: "600.00", income_plan_cumulative: "2700.00", expenses_plan_cumulative: "2420.00", net_cashflow_plan_cumulative: "280.00" },
      { period: "2025-04", status: "OPEN", preliminary: true, income_fact: "100.00", expenses_fact: "310.00", net_cashflow_fact: "-210.00", income_plan: "100.00", expenses_plan: "510.00", net_cashflow_plan: "-410.00", closing_balance_fact: "1390.00", income_fact_cumulative: "2600.00", expenses_fact_cumulative: "2210.00", net_cashflow_fact_cumulative: "390.00", income_plan_cumulative: "2800.00", expenses_plan_cumulative: "2930.00", net_cashflow_plan_cumulative: "-130.00" },
      { period: "2025-05", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "3800.00", expenses_plan_cumulative: "3230.00", net_cashflow_plan_cumulative: "570.00" },
      { period: "2025-06", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "4800.00", expenses_plan_cumulative: "3530.00", net_cashflow_plan_cumulative: "1270.00" },
      { period: "2025-07", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "5800.00", expenses_plan_cumulative: "3830.00", net_cashflow_plan_cumulative: "1970.00" },
      { period: "2025-08", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "6800.00", expenses_plan_cumulative: "4130.00", net_cashflow_plan_cumulative: "2670.00" },
      { period: "2025-09", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "7800.00", expenses_plan_cumulative: "4430.00", net_cashflow_plan_cumulative: "3370.00" },
      { period: "2025-10", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "8800.00", expenses_plan_cumulative: "4730.00", net_cashflow_plan_cumulative: "4070.00" },
      { period: "2025-11", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "9800.00", expenses_plan_cumulative: "5030.00", net_cashflow_plan_cumulative: "4770.00" },
      { period: "2025-12", status: "NO_DATA", preliminary: false, income_fact: null, expenses_fact: null, net_cashflow_fact: null, income_plan: "1000.00", expenses_plan: "300.00", net_cashflow_plan: "700.00", closing_balance_fact: null, income_fact_cumulative: null, expenses_fact_cumulative: null, net_cashflow_fact_cumulative: null, income_plan_cumulative: "10800.00", expenses_plan_cumulative: "5330.00", net_cashflow_plan_cumulative: "5470.00" },
    ],
  },
  headcount: {
    requested_period_status: "NO_DATA",
    preliminary: false,
    last_closed_period: "2025-03",
    average_closed_actual: [
      { code: "WORKERS", average: "108.00" },
      { code: "WORKERS_BUILDERS", average: null },
      { code: "RSIS", average: "20.00" },
      { code: "WORKERS_DRIVERS", average: null },
    ],
    average_periods: ["2025-01", "2025-02", "2025-03"],
    periods: [
      {
        period: "2025-05",
        status: "NO_DATA",
        preliminary: false,
        groups: [
          { code: "WORKERS", name: "Рабочий персонал", parent_code: null, plan: 110, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_BUILDERS", name: "Строители", parent_code: "WORKERS", plan: 100, fact: null, variance_count: null, variance_pct: null },
          { code: "RSIS", name: "РСиС", parent_code: null, plan: 20, fact: null, variance_count: null, variance_pct: null },
          { code: "WORKERS_DRIVERS", name: "Водители", parent_code: "WORKERS", plan: 10, fact: null, variance_count: null, variance_pct: null },
        ],
      },
    ],
  },
  limits: { available: false, reason: "NO_LIMITS_INPUT", details: "Для года нет применённой загрузки входных значений лимитов (LIMITS_INPUT): бюджеты, исторический факт и лимиты ГГЭ не заданы." },
  selected_period: mayPeriod,
  ytd: ytdSummary,
  comparison: { available: false, reason: "CURRENT_PERIOD_NO_FACT", basis: "PREVIOUS", adjacent: true, current: mayPeriod, previous: aprilPeriod, totals: [], groups: [] },
  drivers: {
    variance: { kind: "VARIANCE", available: false, reason: "NO_FACT_IN_PERIOD", total: null, attributed: null, unattributed: null, items: [] },
    comparison: { kind: "COMPARISON", available: false, reason: "NO_FACT_IN_PERIOD", total: null, attributed: null, unattributed: null, items: [] },
  },
  rankings: { limit: 10, variance: [], growth: [], decline: [] },
  data_quality: dataQuality,
  insights: [
    { code: "PERIOD_NO_FACT", severity: "INFO", values: { period: "2025-05", status: "NO_DATA", quarter: null } },
  ],
  alerts: [
    { code: "PERIOD_NO_FACT", severity: "INFO", values: { period: "2025-05", status: "NO_DATA", quarter: null } },
    { code: "COMPARISON_UNAVAILABLE", severity: "INFO", values: { reason: "CURRENT_PERIOD_NO_FACT" } },
    { code: "OPENING_BALANCE_UNCONFIRMED", severity: "INFO", values: { year: 2025 } },
  ],
  filters: { group: null, category: null },
};

const januaryPeriod: PeriodRef = { mode: "MONTH", period: "2025-01", quarter: null, periods: ["2025-01"], status: "CLOSED", preliminary: false, has_fact: true };

/**
 * Март 2025 к январю 2025 — база сравнения выбрана пользователем (Phase 1.1). Значения — те же,
 * что backend отдаёт для синтетического года (`test_calculations_comparison_select.py`).
 */
export const selectedComparisonDashboard: DashboardResponse = {
  ...closedMonthDashboard,
  comparison: {
    available: true,
    reason: null,
    basis: "SELECTED",
    adjacent: false,
    current: marchPeriod,
    previous: januaryPeriod,
    totals: [
      { key: "income", name: "Доходы", kind: "income", current: "500.00", previous: "1000.00", delta: "-500.00", delta_pct: "-50.00", direction: "DOWN", delta_pct_reason: null },
      { key: "expenses", name: "Расходы", kind: "expense", current: "730.00", previous: "650.00", delta: "80.00", delta_pct: "12.31", direction: "UP", delta_pct_reason: null },
      { key: "net_cashflow", name: "Денежный результат", kind: null, current: "-230.00", previous: "350.00", delta: "-580.00", delta_pct: null, direction: "DOWN", delta_pct_reason: "SIGN_MISMATCH" },
    ],
    groups: [
      { key: "INCOME", name: "Доход", kind: "income", current: "500.00", previous: "1000.00", delta: "-500.00", delta_pct: "-50.00", direction: "DOWN", delta_pct_reason: null },
      { key: "PAYROLL", name: "ФОТ", kind: "expense", current: "300.00", previous: "300.00", delta: "0.00", delta_pct: "0.00", direction: "FLAT", delta_pct_reason: null },
      { key: "PERSONNEL", name: "Расходы по персоналу", kind: "expense", current: "0.00", previous: "100.00", delta: "-100.00", delta_pct: "-100.00", direction: "DOWN", delta_pct_reason: null },
      { key: "PROJECT", name: "Проект", kind: "expense", current: "400.00", previous: "200.00", delta: "200.00", delta_pct: "100.00", direction: "UP", delta_pct_reason: null },
      { key: "OTHER", name: "Прочие расходы", kind: "expense", current: "30.00", previous: "50.00", delta: "-20.00", delta_pct: "-40.00", direction: "DOWN", delta_pct_reason: null },
    ],
  },
  drivers: {
    variance: closedMonthDashboard.drivers!.variance,
    comparison: {
      kind: "COMPARISON",
      available: true,
      reason: null,
      total: "-420.00",
      attributed: "-420.00",
      unattributed: "0.00",
      items: [
        { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "ADV_SMR", category_name: "Авансы_СМР", level: "CATEGORY", base: "1000.00", current: "500.00", contribution: "-500.00", share_pct: "119.05" },
        { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "200.00", current: "400.00", contribution: "200.00", share_pct: "-47.62" },
        { group_code: "PERSONNEL", group_name: "Расходы по персоналу", kind: "expense", category_code: "CATERING", category_name: "Услуги по организации питания", level: "CATEGORY", base: "100.00", current: "0.00", contribution: "-100.00", share_pct: "23.81" },
      ],
    },
  },
  rankings: {
    limit: 10,
    variance: closedMonthDashboard.rankings!.variance,
    growth: [
      { group_code: "PROJECT", group_name: "Проект", kind: "expense", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", base: "200.00", current: "400.00", contribution: "200.00", share_pct: "-47.62" },
    ],
    decline: [
      { group_code: "INCOME", group_name: "Доход", kind: "income", category_code: "ADV_SMR", category_name: "Авансы_СМР", level: "CATEGORY", base: "1000.00", current: "500.00", contribution: "-500.00", share_pct: "119.05" },
    ],
  },
  insights: [
    { code: "COMPARISON_CHANGE", severity: "INFO", values: { metric: "expenses", amount: "80.00", pct: "12.31", basis: "SELECTED", current_period: "2025-03", previous_period: "2025-01", current_quarter: null, previous_quarter: null, current_year: 2025, previous_year: 2025, direction: "UP" } },
    { code: "TOP_GROWTH_DRIVER", severity: "INFO", values: { group_code: "PROJECT", group_name: "Проект", category_code: "MATERIALS", category_name: "Материалы", level: "CATEGORY", amount: "200.00", share_pct: "-47.62", direction: "UP", basis: "SELECTED", current_period: "2025-03", previous_period: "2025-01", current_quarter: null, previous_quarter: null, current_year: 2025, previous_year: 2025 } },
  ],
  alerts: [
    { code: "LARGE_COMPARISON_CHANGE", severity: "ATTENTION", values: { metric: "income", amount: "-500.00", pct: "-50.00", threshold_pct: "20.00", direction: "DOWN", basis: "SELECTED", current_period: "2025-03", previous_period: "2025-01", current_quarter: null, previous_quarter: null, current_year: 2025, previous_year: 2025 } },
  ],
};

/** Календарь периодов синтетического года: янв–мар CLOSED, апр OPEN, остальные NO_DATA. */
export const periodCatalog: PeriodCatalog = {
  dataset_type: "FIN_FACT",
  years: [2024, 2025, 2026].map((year) => ({
    year,
    has_fact: year === 2025,
    months: Array.from({ length: 12 }, (_, index) => {
      const month = index + 1;
      const status = year !== 2025 || month > 4 ? "NO_DATA" : month === 4 ? "OPEN" : "CLOSED";
      return {
        period: `${year}-${String(month).padStart(2, "0")}`,
        month,
        quarter: Math.floor(index / 3) + 1,
        status,
        has_fact: status !== "NO_DATA",
      } as const;
    }),
  })),
};

/** Год календаря: первые `closed` месяцев CLOSED, затем `open` (если есть), остальные NO_DATA. */
function catalogYear(year: number, closed: number, open: number | null = null): PeriodCatalog['years'][number] {
  const months = Array.from({ length: 12 }, (_, index) => {
    const month = index + 1;
    const status = month <= closed ? "CLOSED" : month === open ? "OPEN" : "NO_DATA";
    return {
      period: `${year}-${String(month).padStart(2, "0")}`,
      month,
      quarter: Math.floor(index / 3) + 1,
      status,
      has_fact: status !== "NO_DATA",
    } as const;
  });
  return { year, has_fact: months.some((item) => item.has_fact), months };
}

/** Календарь для примера: 2025–2027, факт только за 2026 (янв–авг, сентябрь открыт). */
export const dashboardPeriodCatalog: PeriodCatalog = {
  dataset_type: "FIN_FACT",
  years: [catalogYear(2025, 0), catalogYear(2026, 8, 9), catalogYear(2027, 0)],
};

/** Синтетический календарь нескольких лет: факт за весь 2025 и за 2026. */
export const multiYearPeriodCatalog: PeriodCatalog = {
  dataset_type: "FIN_FACT",
  years: [catalogYear(2025, 12), catalogYear(2026, 8, 9), catalogYear(2027, 0)],
};

export const yearNotAvailableBody: ApiErrorBody = {
  error: { code: "YEAR_NOT_AVAILABLE", message: "Requested year is not available" },
};

/**
 * I квартал 2025: три закрытых месяца. Числа финансовых блоков совпадают с YTD, потому что
 * непрерывная цепочка закрытых месяцев года — это и есть январь–март; отличаются режим,
 * состав периода и сравнение: предыдущего квартала в году нет.
 */
export const quarterDashboard: DashboardResponse = {
  ...ytdDashboard,
  meta: {
    ...ytdDashboard.meta,
    mode: "QUARTER",
    quarter: 1,
    requested_periods: ["2025-01", "2025-02", "2025-03"],
  },
  selected_period: firstQuarterPeriod,
  comparison: {
    available: false,
    reason: "NO_PREVIOUS_PERIOD_IN_YEAR",
    basis: "PREVIOUS",
    adjacent: false,
    current: firstQuarterPeriod,
    previous: null,
    totals: [],
    groups: [],
  },
  alerts: [
    { code: "LARGE_PLAN_VARIANCE", severity: "ATTENTION", values: { metric: "expenses", amount: "-520.00", pct: "-21.49", threshold_pct: "10.00", direction: "DOWN" } },
    { code: "COMPARISON_UNAVAILABLE", severity: "INFO", values: { reason: "NO_PREVIOUS_PERIOD_IN_YEAR" } },
    { code: "OPENING_BALANCE_UNCONFIRMED", severity: "INFO", values: { year: 2025 } },
  ],
};

const DETAIL_ROWS: FactDetailRow[] = [
  { period: "2025-03", operation_date: "2025-03-01", group_code: "PAYROLL", group_name: "ФОТ", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", site_code: "SITE_A", site_name: "Площадка А", amount: "200.00", source_ref: "BATCH-31", description: "Выплата за март" },
  { period: "2025-03", operation_date: "2025-03-01", group_code: "PAYROLL", group_name: "ФОТ", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", site_code: null, site_name: null, amount: "100.00", source_ref: null, description: null },
  { period: "2025-02", operation_date: "2025-02-01", group_code: "PAYROLL", group_name: "ФОТ", category_code: "SALARY", category_name: "Заработная плата + НДФЛ", site_code: "SITE_B", site_name: "Площадка Б", amount: "-50.00", source_ref: "BATCH-22", description: "Корректировка" },
];

/** Всего строк больше одной страницы: детализация проверяется вместе с постраничной выдачей. */
export const FACT_DETAILS_TOTAL_ROWS = 120;

/**
 * Страница детализации факта. Строки повторяются по кругу: важен не их состав, а то, что
 * страница берётся у backend по `limit`/`offset`, а не режется во frontend.
 */
export function factDetailsPage(offset: number, limit: number): FactDetailsResponse {
  const size = Math.max(0, Math.min(limit, FACT_DETAILS_TOTAL_ROWS - offset));
  return {
    selected_period: marchPeriod,
    total_rows: FACT_DETAILS_TOTAL_ROWS,
    limit,
    offset,
    filters: { group: "PAYROLL", category: "SALARY" },
    rows: Array.from({ length: size }, (_item, index) => {
      const row = DETAIL_ROWS[(offset + index) % DETAIL_ROWS.length];
      return { ...row, source_ref: row.source_ref === null ? null : `${row.source_ref}/${offset + index}` };
    }),
  };
}

export const factDetails: FactDetailsResponse = factDetailsPage(0, 50);
