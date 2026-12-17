import { describe, expect, it } from 'vitest';

import type { PeriodString } from '../../../api/types';
import {
  expandSelection,
  monthOf,
  monthOptions,
  quarterOptions,
  selectionText,
  wholeScope,
  type PeriodSelection,
} from './periodSelection';

const YEAR: PeriodString[] = Array.from(
  { length: 12 },
  (_, index) => `2027-${String(index + 1).padStart(2, '0')}` as PeriodString,
);
const HALF: PeriodString[] = YEAR.slice(0, 6);

function selection(overrides: Partial<PeriodSelection>): PeriodSelection {
  return { mode: 'YEAR', months: [], quarters: [], from: null, to: null, ...overrides };
}

describe('Выбор периодов активации (2.5C)', () => {
  it('месяц периода и варианты выбора берутся из scope версии', () => {
    expect(monthOf('2027-04')).toBe(4);
    expect(monthOptions(HALF).map((option) => option.value)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(monthOptions(HALF)[3].label).toBe('Апрель 2027');
    // Кварталы предлагаются только те, чьи месяцы есть в scope.
    expect(quarterOptions(HALF).map((option) => option.value)).toEqual([1, 2]);
    expect(quarterOptions(YEAR)).toHaveLength(4);
  });

  it('по умолчанию выбран весь scope', () => {
    const whole = wholeScope(HALF);
    expect(whole.mode).toBe('YEAR');
    expect(expandSelection(whole, HALF)).toEqual(HALF);
  });

  it('один месяц и несколько месяцев', () => {
    expect(expandSelection(selection({ mode: 'MONTH', months: [3] }), YEAR)).toEqual(['2027-03']);
    expect(expandSelection(selection({ mode: 'MONTH', months: [9, 5] }), YEAR)).toEqual([
      '2027-05',
      '2027-09',
    ]);
  });

  it('квартал и несколько кварталов разворачиваются в месяцы', () => {
    expect(expandSelection(selection({ mode: 'QUARTER', quarters: [2] }), YEAR)).toEqual([
      '2027-04',
      '2027-05',
      '2027-06',
    ]);
    expect(expandSelection(selection({ mode: 'QUARTER', quarters: [3, 4] }), YEAR)).toHaveLength(6);
  });

  it('год — это весь scope, даже неполный', () => {
    expect(expandSelection(selection({ mode: 'YEAR' }), HALF)).toEqual(HALF);
  });

  it('диапазон включает границы и не зависит от их порядка', () => {
    const forward = selection({ mode: 'RANGE', from: '2027-04', to: '2027-07' });
    const backward = selection({ mode: 'RANGE', from: '2027-07', to: '2027-04' });
    const expected = ['2027-04', '2027-05', '2027-06', '2027-07'];
    expect(expandSelection(forward, YEAR)).toEqual(expected);
    expect(expandSelection(backward, YEAR)).toEqual(expected);
    expect(expandSelection(selection({ mode: 'RANGE', from: null, to: '2027-04' }), YEAR)).toEqual(
      [],
    );
  });

  it('выбор никогда не выходит за scope версии', () => {
    // Месяцы вне scope просто не попадают в список: отказ OUT_OF_SCOPE невозможен по построению.
    expect(expandSelection(selection({ mode: 'MONTH', months: [11] }), HALF)).toEqual([]);
    expect(expandSelection(selection({ mode: 'QUARTER', quarters: [4] }), HALF)).toEqual([]);
    expect(
      expandSelection(selection({ mode: 'RANGE', from: '2027-05', to: '2027-12' }), HALF),
    ).toEqual(['2027-05', '2027-06']);
  });

  it('описание выбора: месяц, непрерывный диапазон и разрозненные месяцы', () => {
    expect(selectionText([])).toBe('период не выбран');
    expect(selectionText(['2027-03'])).toBe('Март 2027');
    expect(selectionText(['2027-04', '2027-05', '2027-06'])).toBe('Апрель 2027 — июнь 2027');
    expect(selectionText(['2027-02', '2027-09'])).toBe('февраль 2027, сентябрь 2027');
  });
});
