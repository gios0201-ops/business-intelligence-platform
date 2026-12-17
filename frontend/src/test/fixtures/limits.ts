/**
 * Синтетические ответы API лимитов и ГГЭ (фаза 2.3C) для тестов frontend. Суммы выдуманы и
 * корпоративных данных не содержат; форма — как у ответов backend, типы сверяет `tsc`.
 *
 * Статьи: в лимите, остаток ровно 10 % (без предупреждения), остаток меньше 10 % официально и
 * превышение предварительно, превышение, нет бюджета (NO_DATA), реальный ноль факта.
 * Группы ГГЭ: с корректировкой (уже учтена в лимите) и неполная (статья без данных).
 */

import type {
  GgeGroup,
  GgeGroupDetail,
  LimitArticle,
  LimitArticleDetail,
  LimitsMeta,
  LimitsReport,
} from '../../api/types';

export const LIMITS_YEAR = 2026;

export const limitsMeta: LimitsMeta = {
  year: LIMITS_YEAR,
  actualization: { status: 'COMPLETE', effective_date: '2026-09-25', missing_periods: [] },
  as_of_period: null,
  available: true,
  reason: null,
  limits_input_batch_id: 7,
  limits_input_version_no: 2,
  limits_as_of_date: '2026-06-30',
  historical_actual_date: '2026-06-30',
  official_actual_through: '2026-07',
  preliminary_actual_through: '2026-08',
  official_periods: ['2026-07'],
  preliminary_periods: ['2026-07', '2026-08'],
};

const NO_DATA_MEASURES = {
  current_actual_rub: null,
  accumulated_rub: null,
  remaining_rub: null,
  remaining_pct: null,
  utilization_pct: null,
  exceedance_pct: null,
  warning: null,
  through_period: null,
} as const;

function article(
  base: Pick<LimitArticle, 'code' | 'name' | 'section' | 'sort_order' | 'gge_group_code'> & Partial<LimitArticle>,
): LimitArticle {
  return {
    in_limits_input: true,
    budget_rub: null,
    historical_actual_rub: null,
    historical_actual_date: '2026-06-30',
    note: null,
    flags: [],
    official_current_actual_rub: NO_DATA_MEASURES.current_actual_rub,
    official_accumulated_rub: NO_DATA_MEASURES.accumulated_rub,
    official_remaining_rub: NO_DATA_MEASURES.remaining_rub,
    official_remaining_pct: NO_DATA_MEASURES.remaining_pct,
    official_utilization_pct: NO_DATA_MEASURES.utilization_pct,
    official_exceedance_pct: NO_DATA_MEASURES.exceedance_pct,
    official_status: 'NO_DATA',
    official_status_reason: 'NO_BUDGET',
    official_warning: NO_DATA_MEASURES.warning,
    official_through_period: NO_DATA_MEASURES.through_period,
    preliminary_current_actual_rub: NO_DATA_MEASURES.current_actual_rub,
    preliminary_accumulated_rub: NO_DATA_MEASURES.accumulated_rub,
    preliminary_remaining_rub: NO_DATA_MEASURES.remaining_rub,
    preliminary_remaining_pct: NO_DATA_MEASURES.remaining_pct,
    preliminary_utilization_pct: NO_DATA_MEASURES.utilization_pct,
    preliminary_exceedance_pct: NO_DATA_MEASURES.exceedance_pct,
    preliminary_status: 'NO_DATA',
    preliminary_status_reason: 'NO_BUDGET',
    preliminary_warning: NO_DATA_MEASURES.warning,
    preliminary_through_period: NO_DATA_MEASURES.through_period,
    ...base,
  };
}

/** В лимите: официально 700 из 1000, предварительно 750 — наборы различаются. */
export const withinArticle = article({
  code: 'SYN_WITHIN',
  name: 'Материалы синтетические',
  section: 'TMC',
  sort_order: 1,
  gge_group_code: 'SYN_GGE_MAT',
  budget_rub: '1000.00',
  historical_actual_rub: '600.00',
  official_current_actual_rub: '100.00',
  official_accumulated_rub: '700.00',
  official_remaining_rub: '300.00',
  official_remaining_pct: '30.00',
  official_utilization_pct: '70.00',
  official_exceedance_pct: '0.00',
  official_status: 'WITHIN_LIMIT',
  official_status_reason: null,
  official_warning: false,
  official_through_period: '2026-07',
  preliminary_current_actual_rub: '150.00',
  preliminary_accumulated_rub: '750.00',
  preliminary_remaining_rub: '250.00',
  preliminary_remaining_pct: '25.00',
  preliminary_utilization_pct: '75.00',
  preliminary_exceedance_pct: '0.00',
  preliminary_status: 'WITHIN_LIMIT',
  preliminary_status_reason: null,
  preliminary_warning: false,
  preliminary_through_period: '2026-08',
});

/** Остаток ровно 10,00 % — предупреждения нет (признак backend `false`). */
export const tenPercentArticle = article({
  code: 'SYN_TEN',
  name: 'Спецодежда синтетическая',
  section: 'TMC',
  sort_order: 2,
  gge_group_code: 'SYN_GGE_MAT',
  budget_rub: '400.00',
  historical_actual_rub: '300.00',
  official_current_actual_rub: '60.00',
  official_accumulated_rub: '360.00',
  official_remaining_rub: '40.00',
  official_remaining_pct: '10.00',
  official_utilization_pct: '90.00',
  official_exceedance_pct: '0.00',
  official_status: 'WITHIN_LIMIT',
  official_status_reason: null,
  official_warning: false,
  official_through_period: '2026-07',
  preliminary_current_actual_rub: '60.00',
  preliminary_accumulated_rub: '360.00',
  preliminary_remaining_rub: '40.00',
  preliminary_remaining_pct: '10.00',
  preliminary_utilization_pct: '90.00',
  preliminary_exceedance_pct: '0.00',
  preliminary_status: 'WITHIN_LIMIT',
  preliminary_status_reason: null,
  preliminary_warning: false,
  preliminary_through_period: '2026-08',
});

/** Официально остаток 9,50 % (предупреждение), предварительно — превышение 4,00 %. */
export const warningArticle = article({
  code: 'SYN_WARN',
  name: 'Инструмент синтетический',
  section: 'TMC',
  sort_order: 3,
  gge_group_code: 'SYN_GGE_MAT',
  budget_rub: '200.00',
  historical_actual_rub: '150.00',
  official_current_actual_rub: '31.00',
  official_accumulated_rub: '181.00',
  official_remaining_rub: '19.00',
  official_remaining_pct: '9.50',
  official_utilization_pct: '90.50',
  official_exceedance_pct: '0.00',
  official_status: 'WITHIN_LIMIT',
  official_status_reason: null,
  official_warning: true,
  official_through_period: '2026-07',
  preliminary_current_actual_rub: '58.00',
  preliminary_accumulated_rub: '208.00',
  preliminary_remaining_rub: '-8.00',
  preliminary_remaining_pct: '-4.00',
  preliminary_utilization_pct: '104.00',
  preliminary_exceedance_pct: '4.00',
  preliminary_status: 'EXCEEDED',
  preliminary_status_reason: null,
  preliminary_warning: true,
  preliminary_through_period: '2026-08',
});

/** Превышение в обоих наборах: процент превышения — из ответа. */
export const exceededArticle = article({
  code: 'SYN_OVER',
  name: 'Субподряд синтетический',
  section: 'SUBCONTRACT',
  sort_order: 4,
  gge_group_code: null,
  budget_rub: '300.00',
  historical_actual_rub: '250.00',
  official_current_actual_rub: '125.00',
  official_accumulated_rub: '375.00',
  official_remaining_rub: '-75.00',
  official_remaining_pct: '-25.00',
  official_utilization_pct: '125.00',
  official_exceedance_pct: '25.00',
  official_status: 'EXCEEDED',
  official_status_reason: null,
  official_warning: true,
  official_through_period: '2026-07',
  preliminary_current_actual_rub: '140.00',
  preliminary_accumulated_rub: '390.00',
  preliminary_remaining_rub: '-90.00',
  preliminary_remaining_pct: '-30.00',
  preliminary_utilization_pct: '130.00',
  preliminary_exceedance_pct: '30.00',
  preliminary_status: 'EXCEEDED',
  preliminary_status_reason: null,
  preliminary_warning: true,
  preliminary_through_period: '2026-08',
});

/** Бюджет не задан — NO_DATA: значений нет, это не ноль. */
export const noBudgetArticle = article({
  code: 'SYN_NOBUDGET',
  name: 'Аренда синтетическая',
  section: 'OTHER',
  sort_order: 5,
  gge_group_code: 'SYN_GGE_OVH',
  flags: ['HISTORICAL_DATE_MISSING'],
  historical_actual_date: null,
});

/** Реальный ноль: факт есть и равен нулю — показывается как 0,00, группу не блокирует. */
export const zeroFactArticle = article({
  code: 'SYN_ZERO',
  name: 'Связь синтетическая',
  section: 'OTHER',
  sort_order: 6,
  gge_group_code: 'SYN_GGE_OVH',
  budget_rub: '100.00',
  historical_actual_rub: '0.00',
  official_current_actual_rub: '0.00',
  official_accumulated_rub: '0.00',
  official_remaining_rub: '100.00',
  official_remaining_pct: '100.00',
  official_utilization_pct: '0.00',
  official_exceedance_pct: '0.00',
  official_status: 'WITHIN_LIMIT',
  official_status_reason: null,
  official_warning: false,
  official_through_period: '2026-07',
  preliminary_current_actual_rub: '0.00',
  preliminary_accumulated_rub: '0.00',
  preliminary_remaining_rub: '100.00',
  preliminary_remaining_pct: '100.00',
  preliminary_utilization_pct: '0.00',
  preliminary_exceedance_pct: '0.00',
  preliminary_status: 'WITHIN_LIMIT',
  preliminary_status_reason: null,
  preliminary_warning: false,
  preliminary_through_period: '2026-08',
});

/** Группа с корректировкой: лимит 1500 уже итоговый, корректировка −100 — только справочно. */
export const materialsGroup: GgeGroup = {
  code: 'SYN_GGE_MAT',
  name: 'Материалы ГГЭ синтетические',
  sort_order: 1,
  members: ['SYN_WITHIN', 'SYN_TEN', 'SYN_WARN'],
  limit_rub: '1500.00',
  adjustment_rub: '-100.00',
  adjustment_note: 'Синтетическая корректировка',
  official_current_actual_rub: '191.00',
  official_accumulated_rub: '1241.00',
  official_remaining_rub: '259.00',
  official_utilization_pct: '82.73',
  official_exceedance_pct: '0.00',
  official_status: 'WITHIN_LIMIT',
  official_status_reason: null,
  official_missing_members: [],
  preliminary_current_actual_rub: '268.00',
  preliminary_accumulated_rub: '1318.00',
  preliminary_remaining_rub: '182.00',
  preliminary_utilization_pct: '87.87',
  preliminary_exceedance_pct: '0.00',
  preliminary_status: 'WITHIN_LIMIT',
  preliminary_status_reason: null,
  preliminary_missing_members: [],
};

/** Неполная группа: по одной статье данных нет — у группы NO_DATA, статья названа. */
export const overheadGroup: GgeGroup = {
  code: 'SYN_GGE_OVH',
  name: 'Накладные ГГЭ синтетические',
  sort_order: 2,
  members: ['SYN_NOBUDGET', 'SYN_ZERO'],
  limit_rub: '500.00',
  adjustment_rub: null,
  adjustment_note: null,
  official_current_actual_rub: null,
  official_accumulated_rub: null,
  official_remaining_rub: null,
  official_utilization_pct: null,
  official_exceedance_pct: null,
  official_status: 'NO_DATA',
  official_status_reason: 'MEMBER_NO_DATA',
  official_missing_members: ['SYN_NOBUDGET'],
  preliminary_current_actual_rub: null,
  preliminary_accumulated_rub: null,
  preliminary_remaining_rub: null,
  preliminary_utilization_pct: null,
  preliminary_exceedance_pct: null,
  preliminary_status: 'NO_DATA',
  preliminary_status_reason: 'MEMBER_NO_DATA',
  preliminary_missing_members: ['SYN_NOBUDGET'],
};

export const limitsReport: LimitsReport = {
  meta: limitsMeta,
  articles: [withinArticle, tenPercentArticle, warningArticle, exceededArticle, noBudgetArticle, zeroFactArticle],
  gge_groups: [materialsGroup, overheadGroup],
};

/** Отчёт другого года — для проверки смены года. */
export function limitsReportFor(year: number): LimitsReport {
  return { ...limitsReport, meta: { ...limitsMeta, year } };
}

/** Год без загрузки лимитов: бизнес-состояние, ответ 200. */
export function noLimitsInputReport(year: number = LIMITS_YEAR): LimitsReport {
  const empty = (code: string, name: string, sort: number): LimitArticle =>
    article({
      code,
      name,
      section: 'OTHER',
      sort_order: sort,
      gge_group_code: null,
      in_limits_input: false,
      historical_actual_date: null,
      official_status_reason: 'NO_LIMITS_INPUT',
      preliminary_status_reason: 'NO_LIMITS_INPUT',
    });
  return {
    meta: {
      year,
      actualization: { status: 'NONE', effective_date: null, missing_periods: [] },
      as_of_period: null,
      available: false,
      reason: 'NO_LIMITS_INPUT',
      limits_input_batch_id: null,
      limits_input_version_no: null,
      limits_as_of_date: null,
      historical_actual_date: null,
      official_actual_through: '2026-07',
      preliminary_actual_through: '2026-08',
      official_periods: [],
      preliminary_periods: [],
    },
    articles: [empty('SYN_WITHIN', 'Материалы синтетические', 1), empty('SYN_ZERO', 'Связь синтетическая', 2)],
    gge_groups: [
      {
        ...overheadGroup,
        limit_rub: null,
        official_status_reason: 'NO_LIMITS_INPUT',
        official_missing_members: [],
        preliminary_status_reason: 'NO_LIMITS_INPUT',
        preliminary_missing_members: [],
      },
    ],
  };
}

export const withinArticleDetail: LimitArticleDetail = {
  meta: limitsMeta,
  article: withinArticle,
  mapping: [
    {
      category_code: 'SYN_CAT_MAT',
      category_name: 'Материалы в факте',
      share: '1.0000',
      site_code: null,
      valid_from: '2026-01-01',
      valid_to: null,
    },
  ],
  months: [
    {
      period: '2026-06',
      status: 'CLOSED',
      in_window: false,
      in_official: false,
      in_preliminary: false,
      current_actual_rub: null,
      categories: [],
    },
    {
      period: '2026-07',
      status: 'CLOSED',
      in_window: true,
      in_official: true,
      in_preliminary: true,
      current_actual_rub: '100.00',
      categories: [{ category_code: 'SYN_CAT_MAT', category_name: 'Материалы в факте', amount_rub: '100.00' }],
    },
    {
      period: '2026-08',
      status: 'OPEN',
      in_window: true,
      in_official: false,
      in_preliminary: true,
      current_actual_rub: '50.00',
      categories: [{ category_code: 'SYN_CAT_MAT', category_name: 'Материалы в факте', amount_rub: '50.00' }],
    },
    {
      period: '2026-09',
      status: 'NO_DATA',
      in_window: true,
      in_official: false,
      in_preliminary: false,
      current_actual_rub: null,
      categories: [],
    },
  ],
};

export const overheadGroupDetail: GgeGroupDetail = {
  meta: limitsMeta,
  group: overheadGroup,
  members: [noBudgetArticle, zeroFactArticle],
};
