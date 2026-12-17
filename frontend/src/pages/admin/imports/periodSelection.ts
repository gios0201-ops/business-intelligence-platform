/**
 * Выбор периодов активации (2.5C): режимы интерфейса сводятся к одному каноническому списку
 * месяцев `гггг-мм`, который и уходит в backend.
 *
 * Выбор всегда пересекается со scope версии: месяца, в котором версия никогда не была активной,
 * в списке не будет, поэтому отказ `OUT_OF_SCOPE` возможен только при расхождении с backend
 * (например, версию успели переключить в другой вкладке) — этот случай объясняется отдельно.
 */

import type { PeriodString } from '../../../api/types';
import { formatPeriod, formatQuarter, quarterOfMonth } from '../../../utils/periods';

export type SelectionMode = 'MONTH' | 'QUARTER' | 'YEAR' | 'RANGE';

export interface PeriodSelection {
  mode: SelectionMode;
  /** Номера месяцев 1–12 для режима «Месяц» (допускается несколько). */
  months: number[];
  /** Номера кварталов 1–4 для режима «Квартал» (допускается несколько). */
  quarters: number[];
  /** Границы режима «Диапазон» включительно. */
  from: PeriodString | null;
  to: PeriodString | null;
}

export const SELECTION_MODE_OPTIONS: readonly { label: string; value: SelectionMode }[] = [
  { label: 'Год', value: 'YEAR' },
  { label: 'Месяц', value: 'MONTH' },
  { label: 'Квартал', value: 'QUARTER' },
  { label: 'Диапазон', value: 'RANGE' },
];

/** Номер месяца периода: `"2026-04"` → `4`. */
export function monthOf(period: PeriodString): number {
  return Number.parseInt(period.slice(5, 7), 10);
}

/** Весь scope: выбор по умолчанию — вся область версии, как в 2.5B. */
export function wholeScope(scope: readonly PeriodString[]): PeriodSelection {
  return {
    mode: 'YEAR',
    months: scope.map(monthOf),
    quarters: [...new Set(scope.map((period) => quarterOfMonth(monthOf(period))))],
    from: scope[0] ?? null,
    to: scope.length > 0 ? scope[scope.length - 1] : null,
  };
}

/** Месяцы scope как варианты выбора. */
export function monthOptions(
  scope: readonly PeriodString[],
): { label: string; value: number }[] {
  return scope.map((period) => ({ label: capitalize(formatPeriod(period)), value: monthOf(period) }));
}

/** Кварталы, в которые попадает хотя бы один месяц scope. */
export function quarterOptions(
  scope: readonly PeriodString[],
): { label: string; value: number }[] {
  const quarters = [...new Set(scope.map((period) => quarterOfMonth(monthOf(period))))].sort(
    (first, second) => first - second,
  );
  return quarters.map((quarter) => ({ label: formatQuarter(quarter), value: quarter }));
}

/** Канонический список периодов выбора: всегда подмножество scope, по возрастанию. */
export function expandSelection(
  selection: PeriodSelection,
  scope: readonly PeriodString[],
): PeriodString[] {
  const inScope = [...scope].sort();
  switch (selection.mode) {
    case 'YEAR':
      return inScope;
    case 'MONTH': {
      const months = new Set(selection.months);
      return inScope.filter((period) => months.has(monthOf(period)));
    }
    case 'QUARTER': {
      const quarters = new Set(selection.quarters);
      return inScope.filter((period) => quarters.has(quarterOfMonth(monthOf(period))));
    }
    case 'RANGE': {
      if (selection.from === null || selection.to === null) {
        return [];
      }
      const [first, last] =
        selection.from <= selection.to
          ? [selection.from, selection.to]
          : [selection.to, selection.from];
      return inScope.filter((period) => period >= first && period <= last);
    }
  }
}

/** Человеческое описание выбора: «апрель 2026 — июль 2026» или «3 месяца». */
export function selectionText(periods: readonly PeriodString[]): string {
  if (periods.length === 0) {
    return 'период не выбран';
  }
  if (periods.length === 1) {
    return capitalize(formatPeriod(periods[0]));
  }
  const continuous = periods.every(
    (period, index) => index === 0 || monthOf(period) === monthOf(periods[index - 1]) + 1,
  );
  return continuous
    ? `${capitalize(formatPeriod(periods[0]))} — ${formatPeriod(periods[periods.length - 1])}`
    : periods.map((period) => formatPeriod(period)).join(', ');
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
