// Modified for the Nova BI demo edition. See NOTICE.
/** Синтетические версии плана для тестов (коды и суммы выдуманы, год 2027). */

import type { AdminPlanVersion, AdminPlanVersionList } from '../../api/types';

const FULL_YEAR = Array.from({ length: 12 }, (_, index) => `2027-${String(index + 1).padStart(2, '0')}`);

export function planVersion(overrides: Partial<AdminPlanVersion> = {}): AdminPlanVersion {
  return {
    id: 11,
    year: 2027,
    code: 'SYNTH_2027_V1',
    name: 'Синтетический план V1',
    status: 'DRAFT',
    is_active: false,
    activated_at: null,
    activated_by: null,
    coverage: {
      first_period: '2027-01',
      last_period: '2027-12',
      covered_months: 12,
      covered_periods: FULL_YEAR,
      is_complete: true,
      plan_rows: 60,
    },
    has_applied_data: true,
    can_activate: true,
    activation_block_reason: null,
    ...overrides,
  };
}

export const V1_ACTIVE = planVersion({
  status: 'ACTIVE',
  is_active: true,
  activated_at: '2026-09-14T09:00:00Z',
  activated_by: 'admin@nova.test',
  can_activate: false,
  activation_block_reason: 'ALREADY_ACTIVE',
});

export const V2_READY = planVersion({ id: 12, code: 'SYNTH_2027_V2', name: 'Синтетический план V2' });

export const V3_PARTIAL = planVersion({
  id: 13,
  code: 'SYNTH_2027_Q1',
  name: 'Синтетический план I квартала',
  coverage: {
    first_period: '2027-01',
    last_period: '2027-03',
    covered_months: 3,
    covered_periods: ['2027-01', '2027-02', '2027-03'],
    is_complete: false,
    plan_rows: 15,
  },
});

export const V4_EMPTY = planVersion({
  id: 14,
  code: 'SYNTH_2027_EMPTY',
  name: 'Синтетический план без данных',
  coverage: {
    first_period: null,
    last_period: null,
    covered_months: 0,
    covered_periods: [],
    is_complete: false,
    plan_rows: 0,
  },
  has_applied_data: false,
  can_activate: false,
  activation_block_reason: 'NO_APPLIED_DATA',
});

export const V2026_ACTIVE = planVersion({
  id: 5,
  year: 2026,
  code: 'SYNTH_2026_V1',
  name: 'Синтетический план 2026',
  status: 'ACTIVE',
  is_active: true,
  can_activate: false,
  activation_block_reason: 'ALREADY_ACTIVE',
  coverage: {
    first_period: '2026-01',
    last_period: '2026-12',
    covered_months: 12,
    covered_periods: Array.from({ length: 12 }, (_, index) => `2026-${String(index + 1).padStart(2, '0')}`),
    is_complete: true,
    plan_rows: 60,
  },
});

export function planList(items: AdminPlanVersion[]): AdminPlanVersionList {
  return { years: [2025, 2026, 2027], items };
}
