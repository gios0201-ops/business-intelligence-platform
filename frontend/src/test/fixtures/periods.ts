/**
 * Синтетические ответы `GET /api/v1/admin/periods` (фаза 2.1A). Последствия действий
 * (`close_effect` / `reopen_effect`) заполнены так, как их считает backend по правилу D46:
 * итог с начала года — непрерывная цепочка закрытых месяцев от января. Фикстура только
 * воспроизводит ответ backend; во frontend-коде это правило не повторяется.
 */

import type {
  AdminPeriod,
  AdminPeriodList,
  PeriodActionEffect,
  PeriodDatasetState,
  PeriodStatus,
  DatasetType,
} from '../../api/types';

export const PERIODS_YEAR = 2026;

const period = (month: number): string => `${PERIODS_YEAR}-${String(month).padStart(2, '0')}`;

function chain(statuses: readonly PeriodStatus[]): string[] {
  const result: string[] = [];
  for (const [index, status] of statuses.entries()) {
    if (status !== 'CLOSED') {
      break;
    }
    result.push(period(index + 1));
  }
  return result;
}

function effect(statuses: readonly PeriodStatus[], month: number, to: PeriodStatus): PeriodActionEffect {
  const before = chain(statuses);
  const after = chain(statuses.map((status, index) => (index === month - 1 ? to : status)));
  const blockingIndex = to === 'CLOSED' ? statuses.slice(0, month - 1).findIndex((status) => status !== 'CLOSED') : -1;
  return {
    ytd_through_before: before.at(-1) ?? null,
    ytd_through_after: after.at(-1) ?? null,
    enters_ytd: after.includes(period(month)) && !before.includes(period(month)),
    blocking_period: blockingIndex >= 0 ? period(blockingIndex + 1) : null,
    leaves_ytd: before.filter((item) => !after.includes(item)),
  };
}

function state(dataset: DatasetType, statuses: readonly PeriodStatus[], month: number): PeriodDatasetState {
  const status = statuses[month - 1];
  const changed = status !== 'NO_DATA';
  return {
    dataset_type: dataset,
    status,
    changed_at: changed ? '2026-09-14T06:47:53+00:00' : null,
    changed_by: changed ? 'admin@example.test' : null,
    reason: changed ? (status === 'CLOSED' ? 'Месяц сверен' : 'Применена загрузка данных') : null,
    can_close: status === 'OPEN',
    close_block_reason: status === 'OPEN' ? null : status === 'CLOSED' ? 'ALREADY_CLOSED' : 'NO_DATA',
    can_reopen: status === 'CLOSED',
    reopen_block_reason: status === 'CLOSED' ? null : status === 'OPEN' ? 'ALREADY_OPEN' : 'NO_DATA',
    close_effect: status === 'OPEN' ? effect(statuses, month, 'CLOSED') : null,
    reopen_effect: status === 'CLOSED' ? effect(statuses, month, 'OPEN') : null,
  };
}

export function periodList(
  finFact: readonly PeriodStatus[],
  headcountFact: readonly PeriodStatus[],
  years: number[] = [2025, 2026, 2027],
): AdminPeriodList {
  const items: AdminPeriod[] = finFact.map((_, index) => ({
    period: period(index + 1),
    year: PERIODS_YEAR,
    month: index + 1,
    // Даты по умолчанию нет: её ставит применение загрузки или администратор (2.5K).
    actualization_date: null,
    fin_fact: state('FIN_FACT', finFact, index + 1),
    headcount_fact: state('HEADCOUNT_FACT', headcountFact, index + 1),
  }));
  return {
    year: PERIODS_YEAR,
    years,
    fin_fact_ytd_through: chain(finFact).at(-1) ?? null,
    headcount_fact_ytd_through: chain(headcountFact).at(-1) ?? null,
    items,
  };
}

const CLOSED_JAN_AUG: PeriodStatus[] = Array.from({ length: 8 }, () => 'CLOSED');

/** Январь–август закрыты, сентябрь и октябрь открыты (октябрь — вне очереди), ноябрь–декабрь без данных. */
export const FIN_FACT_STATUSES: PeriodStatus[] = [...CLOSED_JAN_AUG, 'OPEN', 'OPEN', 'NO_DATA', 'NO_DATA'];
/** Численность: январь–август закрыты, сентябрь открыт, дальше данных нет. */
export const HEADCOUNT_STATUSES: PeriodStatus[] = [...CLOSED_JAN_AUG, 'OPEN', 'NO_DATA', 'NO_DATA', 'NO_DATA'];

export const PERIODS_2026 = periodList(FIN_FACT_STATUSES, HEADCOUNT_STATUSES);

/** После закрытия сентября финансового факта. */
export const PERIODS_2026_SEP_CLOSED = periodList(
  [...CLOSED_JAN_AUG, 'CLOSED', 'OPEN', 'NO_DATA', 'NO_DATA'],
  HEADCOUNT_STATUSES,
);

/** Январь финансового факта уже актуализирован: предпросмотр показывает прежнюю дату. */
export const PERIODS_2026_JANUARY_DATED: AdminPeriodList = {
  ...PERIODS_2026,
  items: PERIODS_2026.items.map((item) =>
    item.period === '2026-01' ? { ...item, actualization_date: '2026-09-25' } : item,
  ),
};
