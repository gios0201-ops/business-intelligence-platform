/**
 * Данные «Справки» для тестов (2.5E). Числа синтетические и подобраны так, чтобы доли
 * считались нацело: итог расходов 2000, ФОТ 1000 — ровно половина.
 */

import type { ReferenceResponse } from '../../api/types';

const META = {
  year: 2026,
  month: 8,
  quarter: null,
  period_from: null,
  period_to: null,
  requested_period_statuses: [{ period: '2026-08', status: 'CLOSED' as const }],
  mode: 'MONTH' as const,
  requested_period: '2026-08',
  requested_periods: ['2026-08'],
  requested_period_status: 'CLOSED' as const,
  preliminary: false,
  last_closed_period: '2026-08',
  fact_through_period: '2026-08',
  plan_version_code: 'SYNTH_2026_V1',
  opening_balance_confirmed: true,
  limits_available: false,
  limits_reason: 'NO_LIMITS_INPUT',
  actualization: { status: 'NONE' as const, effective_date: null, missing_periods: [] },
};

/** Месяц с данными: полный состав, доли считаются от итога своего раздела. */
export const monthReference: ReferenceResponse = {
  meta: META,
  income: {
    kind: 'INCOME',
    total: '4000.00',
    groups: [
      {
        code: 'INCOME',
        name: 'Доход',
        amount: '4000.00',
        share_pct: '100.00',
        items: [
          { code: 'EXEC_SMR', name: 'Выполнение_СМР', amount: '3000.00', share_pct: '75.00' },
          { code: 'ADV_SMR', name: 'Авансы_СМР', amount: '1000.00', share_pct: '25.00' },
        ],
      },
    ],
  },
  expenses: {
    kind: 'EXPENSES',
    total: '2000.00',
    groups: [
      {
        code: 'PAYROLL',
        name: 'ФОТ',
        amount: '1000.00',
        share_pct: '50.00',
        items: [
          { code: 'SALARY', name: 'Заработная плата + НДФЛ', amount: '800.00', share_pct: '40.00' },
          { code: 'SOCIAL_INS', name: 'Страховые взносы', amount: '200.00', share_pct: '10.00' },
        ],
      },
      {
        code: 'PERSONNEL',
        name: 'Расходы по персоналу',
        amount: '600.00',
        share_pct: '30.00',
        items: [
          { code: 'CATERING', name: 'Услуги по организации питания', amount: '600.00', share_pct: '30.00' },
        ],
      },
      {
        code: 'PROJECT',
        name: 'Проект',
        amount: '400.00',
        share_pct: '20.00',
        items: [{ code: 'FUEL', name: 'Топливо', amount: '400.00', share_pct: '20.00' }],
      },
      // Группа без факта: сумма и доля отсутствуют — это не ноль (D45).
      { code: 'OTHER', name: 'Прочие расходы', amount: null, share_pct: null, items: [] },
    ],
  },
};

/** Диапазон месяцев (2.5C): период называют метаданные ответа, а не выбор на странице. */
export const rangeReference: ReferenceResponse = {
  ...monthReference,
  meta: {
    ...META,
    month: null,
    mode: 'RANGE',
    period_from: '2026-04',
    period_to: '2026-06',
    requested_period: null,
    requested_periods: ['2026-04', '2026-05', '2026-06'],
    requested_period_statuses: [
      { period: '2026-04', status: 'CLOSED' },
      { period: '2026-05', status: 'CLOSED' },
      { period: '2026-06', status: 'OPEN' },
    ],
    requested_period_status: 'OPEN',
    preliminary: true,
  },
};

/** Нулевой итог расходов: доли не определены, и нулём их подменять нельзя (D59, D144). */
export const zeroExpensesReference: ReferenceResponse = {
  ...monthReference,
  expenses: {
    kind: 'EXPENSES',
    total: '0.00',
    groups: [
      {
        code: 'PAYROLL',
        name: 'ФОТ',
        amount: '0.00',
        share_pct: null,
        items: [{ code: 'SALARY', name: 'Заработная плата + НДФЛ', amount: '0.00', share_pct: null }],
      },
    ],
  },
};
