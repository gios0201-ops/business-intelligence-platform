// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Синтетические ответы Admin API загрузок: год 2027, суммы и имена файлов выдуманы. Каталог
 * наборов намеренно короче backend-списка — страница обязана брать его из ответа API.
 */

import type {
  ActivationPreview,
  ImportCatalog,
  ImportDetails,
  ImportHistoryItem,
  PeriodString,
  RollbackPreview,
} from '../../api/types';

export const CATALOG: ImportCatalog = {
  datasets: [
    {
      dataset_type: 'FIN_FACT',
      title: 'Финансовый факт',
      requires_plan_version: false,
      requires_year: false,
      supports_partial_periods: true,
      can_apply: true,
    },
    {
      dataset_type: 'FIN_PLAN',
      title: 'Финансовый план',
      requires_plan_version: true,
      requires_year: false,
      supports_partial_periods: true,
      can_apply: true,
    },
    {
      dataset_type: 'LIMITS_INPUT',
      title: 'Лимиты',
      requires_plan_version: false,
      requires_year: true,
      supports_partial_periods: false,
      can_apply: true,
    },
    {
      dataset_type: 'LIMITS_ACTUAL_SNAPSHOT',
      title: 'Лимиты — факт текущего года',
      requires_plan_version: false,
      requires_year: false,
      supports_partial_periods: false,
      can_apply: false,
    },
  ],
  plan_versions: [
    { code: 'SYNTHETIC_2027_V1', name: 'Синтетический план 2027', year: 2027, status: 'DRAFT' },
  ],
  max_file_size_bytes: 25 * 1024 * 1024,
  years: [2026, 2027],
};

export function importItem(overrides: Partial<ImportHistoryItem> = {}): ImportHistoryItem {
  return {
    batch_id: 41,
    dataset_type: 'FIN_FACT',
    status: 'VALIDATED',
    source_system: 'EXCEL',
    original_filename: 'Синтетика 2027.xlsx',
    created_at: '2026-09-14T09:00:00Z',
    created_by: 'admin@nova.test',
    applied_at: null,
    year: 2027,
    version_no: 2,
    period_from: '2027-01',
    period_to: '2027-02',
    counts: {
      source_rows: 3,
      accepted_rows: 3,
      rejected_rows: 0,
      skipped_rows: 0,
      errors: 0,
      warnings: 1,
    },
    // Проверенная, не применённая загрузка откатить нельзя: причина — статус.
    can_rollback: false,
    rollback_block_reason: 'STATUS',
    // Данные этой версии ещё не применялись: активировать нечего, а файл можно отменить.
    active_periods: [],
    scope_periods: [],
    is_fully_active: false,
    can_activate: false,
    activation_block_reason: 'STATUS',
    can_cancel: true,
    cancel_block_reason: null,
    file_deleted: false,
    ...overrides,
  };
}

export function importDetails(overrides: Partial<ImportDetails> = {}): ImportDetails {
  return {
    ...importItem(),
    can_delete_file: true,
    file_delete_block_reason: null,
    validated_at: '2026-09-14T09:00:01Z',
    applied_by: null,
    unit: 'MLN_RUB',
    plan_version: null,
    can_apply: true,
    apply_block_reason: null,
    can_rollback: false,
    rollback_block_reason: 'STATUS',
    summary: {
      dimension: 'GROUP',
      measure: 'AMOUNT',
      periods: ['2027-01', '2027-02'],
      total_amount_rub: '3750000.00',
      lines: [
        { label: 'Доход', amount_rub: '1500000.00', values: 1 },
        { label: 'ФОТ', amount_rub: '2250000.00', values: 2 },
      ],
      as_of_dates: [],
      empty_values: 0,
    },
    active_periods: [],
    replaced_versions: [{ period: '2027-02', batch_id: 40 }],
    closed_periods: [],
    issues: [
      {
        severity: 'WARNING',
        code: 'DUPLICATE_ROW',
        message: 'Строка повторяет строку 2',
        sheet: 'Финансовый факт',
        row: 4,
        column: null,
        value: null,
      },
    ],
    ...overrides,
  };
}

export const APPLIED = importDetails({
  status: 'APPLIED',
  applied_at: '2026-09-14T09:05:00Z',
  applied_by: 'admin@nova.test',
  can_apply: false,
  apply_block_reason: 'STATUS',
  can_rollback: true,
  rollback_block_reason: null,
  active_periods: ['2027-01', '2027-02'],
  scope_periods: ['2027-01', '2027-02'],
  is_fully_active: true,
  can_activate: true,
  activation_block_reason: null,
  can_cancel: false,
  cancel_block_reason: 'APPLIED',
  replaced_versions: [],
});

export const FAILED = importDetails({
  status: 'VALIDATION_FAILED',
  can_apply: false,
  apply_block_reason: 'HAS_ERRORS',
  summary: null,
  replaced_versions: [],
  counts: { source_rows: 3, accepted_rows: 2, rejected_rows: 1, skipped_rows: 0, errors: 1, warnings: 1 },
  issues: [
    {
      severity: 'ERROR',
      code: 'UNKNOWN_CATEGORY',
      message: 'Категория не найдена в справочнике',
      sheet: 'Финансовый факт',
      row: 3,
      column: 'Категория',
      value: 'Нет такой категории',
    },
    {
      severity: 'WARNING',
      code: 'DUPLICATE_ROW',
      message: 'Строка повторяет строку 2',
      sheet: 'Финансовый факт',
      row: 4,
      column: null,
      value: null,
    },
  ],
});

/** Строка истории применённой загрузки 41: активна в обоих периодах, её можно откатить. */
export const APPLIED_ROW = importItem({
  status: 'APPLIED',
  applied_at: '2026-09-14T09:05:00Z',
  can_rollback: true,
  rollback_block_reason: null,
  active_periods: ['2027-01', '2027-02'],
  scope_periods: ['2027-01', '2027-02'],
  is_fully_active: true,
  can_activate: true,
  activation_block_reason: null,
  can_cancel: false,
  cancel_block_reason: 'APPLIED',
});

/**
 * Откаченная версия 1 той же серии: её строки остались в базе, поэтому версию можно сделать
 * активной снова, не загружая файл заново (2.5B).
 */
export const ROLLED_BACK_ROW = importItem({
  batch_id: 30,
  version_no: 1,
  status: 'ROLLED_BACK',
  original_filename: 'Факт январь 2027.xlsx',
  created_at: '2026-09-10T07:00:00Z',
  applied_at: '2026-09-10T08:00:00Z',
  period_from: '2027-01',
  period_to: '2027-01',
  can_rollback: false,
  rollback_block_reason: 'STATUS',
  active_periods: [],
  is_fully_active: false,
  can_activate: true,
  activation_block_reason: null,
  can_cancel: false,
  cancel_block_reason: 'APPLIED',
});

/** Карточка той же откаченной версии: нужна окну активации. */
export const ROLLED_BACK_DETAILS = importDetails({
  ...ROLLED_BACK_ROW,
  applied_by: 'admin@nova.test',
  can_apply: false,
  apply_block_reason: 'STATUS',
  replaced_versions: [],
  issues: [],
});

/** Что сделает активация версии 30: январь вернётся к ней с загрузки 41. */
export const ACTIVATION_PREVIEW: ActivationPreview = {
  batch_id: 30,
  dataset_type: 'FIN_FACT',
  version_no: 1,
  original_filename: 'Факт январь 2027.xlsx',
  can_activate: true,
  activation_block_reason: null,
  is_fully_active: false,
  supports_partial: true,
  periods: [
    {
      period: '2027-01',
      current: {
        batch_id: 41,
        version_no: 2,
        original_filename: 'Синтетика 2027.xlsx',
        applied_at: '2026-09-14T09:05:00Z',
        status: 'APPLIED',
      },
      already_active: false,
      closed: false,
      selected: true,
    },
  ],
  scope_periods: ['2027-01'],
  selected_periods: ['2027-01'],
  switching_periods: ['2027-01'],
  no_op_periods: [],
  closed_periods: [],
  out_of_scope: [],
};

/** Что сделает откат загрузки 41: январь вернётся к загрузке 30, февраль останется без данных. */
export const ROLLBACK_PREVIEW: RollbackPreview = {
  batch_id: 41,
  can_rollback: true,
  rollback_block_reason: null,
  periods: [
    {
      period: '2027-01',
      restores: {
        batch_id: 30,
        version_no: 1,
        original_filename: 'Факт январь 2027.xlsx',
        applied_at: '2026-09-10T08:00:00Z',
        status: 'SUPERSEDED',
      },
    },
    { period: '2027-02', restores: null },
  ],
};

/** Проверенный файл лимитов v2: статьи и лимиты ГГЭ групп (фаза 2.3B). Суммы синтетические. */
export const LIMITS_DETAILS = importDetails({
  dataset_type: 'LIMITS_INPUT',
  period_from: '2026-01',
  period_to: '2026-01',
  replaced_versions: [],
  summary: {
    dimension: 'LIMIT_ARTICLE',
    measure: 'BUDGET',
    periods: ['2026-01'],
    total_amount_rub: '12000000.00',
    lines: [{ label: 'Материалы', amount_rub: '12000000.00', values: 1 }],
    as_of_dates: ['2026-09-21'],
    empty_values: 0,
    limits: {
      as_of_date: '2026-09-21',
      articles_count: 2,
      gge_groups_count: 1,
      budget_total_rub: '12000000.00',
      articles: [
        {
          code: 'MATERIALS',
          name: 'Материалы',
          section: 'TMC',
          gge_group: 'Материалы',
          budget_rub: '12000000.00',
          historical_actual_rub: '5000000.00',
          historical_actual_as_of: '2026-01-01',
          note: 'по данным экономистов',
          mapping_status: 'CONFIRMED',
          categories: ['Материалы'],
        },
        {
          code: 'SUBCONTRACT_SMR',
          name: 'СМР',
          section: 'SUBCONTRACT',
          gge_group: null,
          budget_rub: null,
          historical_actual_rub: null,
          historical_actual_as_of: null,
          note: null,
          mapping_status: 'CONFIRMED',
          categories: ['Субподряд_СМР'],
        },
      ],
      gge_groups: [
        {
          code: 'MATERIALS',
          name: 'Материалы',
          limit_rub: '90600000.00',
          adjustment_rub: '150900000.00',
          adjustment_note: 'материалы субподрядчиков',
          members: ['Материалы'],
        },
      ],
    },
  },
  issues: [
    {
      severity: 'WARNING',
      code: 'GGE_ADJUSTMENT',
      message: 'у группы «Материалы» есть корректировка лимита ГГЭ: проверьте сумму и комментарий',
      sheet: 'Лимиты ГГЭ',
      row: 2,
      column: 'Корректировка, млн ₽',
      value: '150900000.00',
    },
  ],
});

/** Версия на весь 2027 год: на ней проверяется выбор месяцев, кварталов и диапазонов (2.5C). */
export const YEAR_SCOPE: PeriodString[] = Array.from({ length: 12 }, (_, index) =>
  `2027-${String(index + 1).padStart(2, '0')}`,
) as PeriodString[];

/** Версия 1 года: сейчас активна только в январе–марте, то есть частично. */
export const PARTIAL_ROW = importItem({
  batch_id: 50,
  version_no: 1,
  status: 'APPLIED',
  original_filename: 'Факт 2027 версия 1.xlsx',
  period_from: '2027-01',
  period_to: '2027-12',
  applied_at: '2026-09-10T08:00:00Z',
  can_rollback: false,
  rollback_block_reason: 'NOT_LATEST_VERSION',
  active_periods: ['2027-01', '2027-02', '2027-03'],
  scope_periods: YEAR_SCOPE,
  is_fully_active: false,
  can_activate: true,
  activation_block_reason: null,
  can_cancel: false,
  cancel_block_reason: 'APPLIED',
});

/** Версия 2 года: активна в апреле–декабре. */
export const LATEST_YEAR_ROW = importItem({
  batch_id: 51,
  version_no: 2,
  status: 'APPLIED',
  original_filename: 'Факт 2027 версия 2.xlsx',
  period_from: '2027-01',
  period_to: '2027-12',
  applied_at: '2026-09-12T08:00:00Z',
  can_rollback: true,
  rollback_block_reason: null,
  active_periods: YEAR_SCOPE.slice(3),
  scope_periods: YEAR_SCOPE,
  is_fully_active: false,
  can_activate: true,
  activation_block_reason: null,
  can_cancel: false,
  cancel_block_reason: 'APPLIED',
});

export const PARTIAL_DETAILS = importDetails({
  ...PARTIAL_ROW,
  applied_by: 'admin@nova.test',
  can_apply: false,
  apply_block_reason: 'STATUS',
  replaced_versions: [],
  issues: [],
});

/**
 * Предпросмотр активации версии 1 для выбранных месяцев: январь–март у неё уже активны,
 * остальные месяцы сейчас за версией 2.
 */
export function yearPreview(
  selected: readonly string[],
  overrides: Partial<ActivationPreview> = {},
): ActivationPreview {
  const chosen = new Set(selected);
  const own = new Set(['2027-01', '2027-02', '2027-03']);
  const periods = YEAR_SCOPE.map((period) => ({
    period,
    current: own.has(period)
      ? {
          batch_id: 50,
          version_no: 1,
          original_filename: 'Факт 2027 версия 1.xlsx',
          applied_at: '2026-09-10T08:00:00Z',
          status: 'APPLIED' as const,
        }
      : {
          batch_id: 51,
          version_no: 2,
          original_filename: 'Факт 2027 версия 2.xlsx',
          applied_at: '2026-09-12T08:00:00Z',
          status: 'APPLIED' as const,
        },
    already_active: own.has(period),
    closed: false,
    selected: chosen.has(period),
  }));
  const selectedPeriods = periods.filter((item) => item.selected);
  return {
    batch_id: 50,
    dataset_type: 'FIN_FACT',
    version_no: 1,
    original_filename: 'Факт 2027 версия 1.xlsx',
    can_activate: true,
    activation_block_reason: null,
    is_fully_active: false,
    supports_partial: true,
    periods,
    scope_periods: YEAR_SCOPE,
    selected_periods: selectedPeriods.map((item) => item.period),
    switching_periods: selectedPeriods
      .filter((item) => !item.already_active)
      .map((item) => item.period),
    no_op_periods: selectedPeriods.filter((item) => item.already_active).map((item) => item.period),
    closed_periods: [],
    out_of_scope: [],
    ...overrides,
  };
}
