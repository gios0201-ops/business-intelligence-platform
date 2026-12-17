// Modified for the Nova BI demo edition. See NOTICE.
import { describe, expect, it } from 'vitest';

import type { PeriodCatalog } from '../api/types';

import {
  formatComparedTo,
  buildDashboardQuery,
  dashboardYears,
  formatPeriod,
  formatPeriodGenitive,
  formatPeriodDative,
  formatPeriodIn,
  formatQuarterDative,
  formatQuarterIn,
  hasSelectedComparison,
  withComparison,
  formatPeriodRange,
  monthPeriod,
  monthPeriodOptions,
  parseDashboardQuery,
  periodModeOf,
  PERIOD_OPTIONS,
  rangeMonths,
} from './periods';

/** Календарь с фактом только за 2026 год — для примера. */
const ONLY_2026 = { years: [2026], defaultYear: 2026 };

/**
 * Выбор без квартала, диапазона и фильтров: их отсутствие — явный `null`, а не пропущенное
 * поле. Границы диапазона (2.5C) в разборе адреса всегда присутствуют парой.
 */
const NOTHING_SELECTED = {
  quarter: null,
  periodFrom: null,
  periodTo: null,
  group: null,
  category: null,
};

describe('URL периода', () => {
  it('year=2026 — весь год', () => {
    expect(parseDashboardQuery('?year=2026', ONLY_2026)).toEqual({
      period: { year: 2026, month: null, ...NOTHING_SELECTED },
      corrected: false,
      unavailableYear: null,
    });
    expect(buildDashboardQuery({ year: 2026, month: null })).toBe('?year=2026');
  });

  it('year=2026&month=8 — август', () => {
    expect(parseDashboardQuery('?year=2026&month=8', ONLY_2026)).toEqual({
      period: { year: 2026, month: 8, ...NOTHING_SELECTED },
      corrected: false,
      unavailableYear: null,
    });
    expect(buildDashboardQuery({ year: 2026, month: 8 })).toBe('?year=2026&month=8');
  });

  it.each(['0', '13', 'abc', '8.5', '-1', ''])('некорректный месяц «%s» → весь год', (month) => {
    expect(parseDashboardQuery(`?year=2026&month=${month}`, ONLY_2026)).toEqual({
      period: { year: 2026, month: null, ...NOTHING_SELECTED },
      corrected: true,
      unavailableYear: null,
    });
  });

  it('год без данных или отсутствующий год → год по умолчанию; год без данных назван', () => {
    expect(parseDashboardQuery('?year=2025&month=3', ONLY_2026)).toEqual({
      period: { year: 2026, month: 3, ...NOTHING_SELECTED },
      corrected: true,
      unavailableYear: 2025,
    });
    expect(parseDashboardQuery('', ONLY_2026)).toMatchObject({ corrected: true, unavailableYear: null });
    expect(parseDashboardQuery('?year=abc', ONLY_2026)).toMatchObject({
      period: { year: 2026 },
      unavailableYear: null,
    });
  });

  it('несколько лет с данными: 2025 принимается как есть', () => {
    const years = { years: [2025, 2026], defaultYear: 2026 };

    expect(parseDashboardQuery('?year=2025&month=3', years)).toMatchObject({
      period: { year: 2025, month: 3 },
      corrected: false,
      unavailableYear: null,
    });
  });
});

describe('названия периодов', () => {
  it('фильтр периодов', () => {
    expect(PERIOD_OPTIONS).toHaveLength(13);
    expect(PERIOD_OPTIONS[0]).toEqual({ label: 'Весь год', value: null });
    expect(PERIOD_OPTIONS[8]).toEqual({ label: 'Август', value: 8 });
  });

  it('форматы', () => {
    expect(formatPeriod('2026-08')).toBe('август 2026');
    expect(formatPeriodGenitive('2026-08')).toBe('августа 2026');
    expect(formatPeriodIn('2026-08')).toBe('в августе 2026');
    expect(formatPeriodIn(null)).toBe('—');
    expect(formatQuarterIn(2)).toBe('во II квартале');
    expect(formatQuarterIn(3)).toBe('в III квартале');
    expect(formatQuarterIn(null)).toBe('—');
    expect(formatPeriodRange(['2026-01', '2026-02', '2026-08'])).toBe('январь–август 2026');
    expect(formatPeriodRange([])).toBeNull();
    expect(formatPeriod(null)).toBe('—');
  });
});

describe('formatComparedTo', () => {
  it('ставит месяц и квартал в дательный падеж', () => {
    expect(
      formatComparedTo({ mode: 'MONTH', period: '2026-08', quarter: null, periods: ['2026-08'], status: 'CLOSED', preliminary: false, has_fact: true }),
    ).toBe('К августу 2026');
    expect(
      formatComparedTo({ mode: 'QUARTER', period: null, quarter: 2, periods: ['2026-04', '2026-05', '2026-06'], status: null, preliminary: false, has_fact: true }),
    ).toBe('К II кварталу 2026');
    expect(formatComparedTo(null)).toBe('К предыдущему периоду');
  });
});

describe('URL: период сравнения (Phase 1.1)', () => {
  it('старая ссылка — сравнение с предыдущим периодом, полей сравнения нет', () => {
    const parsed = parseDashboardQuery('?year=2026&month=8', ONLY_2026);

    expect(parsed.corrected).toBe(false);
    expect(hasSelectedComparison(parsed.period)).toBe(false);
    expect(parsed.period).not.toHaveProperty('compareMonth');
    expect(buildDashboardQuery(parsed.period)).toBe('?year=2026&month=8');
  });

  it('выбранная база переживает перезагрузку: разбор и сборка адреса совпадают', () => {
    const search = '?year=2026&month=8&compare_year=2026&compare_month=3';
    const parsed = parseDashboardQuery(search, ONLY_2026);

    expect(parsed.corrected).toBe(false);
    expect(parsed.period).toMatchObject({ month: 8, compareYear: 2026, compareMonth: 3 });
    expect(buildDashboardQuery(parsed.period)).toBe(search);
  });

  it('квартал сравнивается с кварталом, в том числе другого года', () => {
    const parsed = parseDashboardQuery('?year=2026&quarter=3&compare_year=2025&compare_quarter=3', ONLY_2026);

    expect(parsed.period).toMatchObject({ quarter: 3, compareYear: 2025, compareQuarter: 3 });
  });

  it('без года сравнения берётся год основного периода, и адрес дописывается', () => {
    const parsed = parseDashboardQuery('?year=2026&month=8&compare_month=1', ONLY_2026);

    expect(parsed.period).toMatchObject({ compareYear: 2026, compareMonth: 1 });
    expect(buildDashboardQuery(parsed.period)).toBe(
      '?year=2026&month=8&compare_year=2026&compare_month=1',
    );
  });

  it.each([
    ['?year=2026&month=8&compare_quarter=1', 'месяц с кварталом'],
    ['?year=2026&quarter=3&compare_month=1', 'квартал с месяцем'],
    ['?year=2026&compare_month=1', 'режим «весь год»'],
    ['?year=2026&month=8&compare_year=2026&compare_month=8', 'период сам с собой'],
    ['?year=2026&month=8&compare_month=13', 'месяц вне диапазона'],
    ['?year=2026&month=8&compare_year=1999&compare_month=3', 'год вне календаря'],
  ])('недопустимое сравнение отбрасывается и адрес исправляется: %s (%s)', (search) => {
    const parsed = parseDashboardQuery(search, ONLY_2026);

    expect(parsed.corrected).toBe(true);
    expect(hasSelectedComparison(parsed.period)).toBe(false);
  });

  it('смена месяца сохраняет выбранную базу, смена режима — сбрасывает', () => {
    const selected = withComparison(
      { year: 2026, month: 8, quarter: null },
      { compareYear: 2026, compareMonth: 3 },
    );

    expect(buildDashboardQuery({ ...selected, month: 9 })).toBe(
      '?year=2026&month=9&compare_year=2026&compare_month=3',
    );
    expect(buildDashboardQuery({ ...selected, month: 3 })).toBe('?year=2026&month=3');
    expect(buildDashboardQuery({ ...selected, month: null, quarter: 3 })).toBe('?year=2026&quarter=3');
  });

  it('сброс — это выбор без базы', () => {
    const selected = withComparison(
      { year: 2026, month: 8, quarter: null },
      { compareYear: 2026, compareMonth: 3 },
    );

    expect(withComparison(selected, {})).not.toHaveProperty('compareMonth');
  });

  it('дательный падеж базы: «к марту 2026», «к II кварталу 2026»', () => {
    expect(formatPeriodDative('2026-03')).toBe('марту 2026');
    expect(formatQuarterDative(2, 2026)).toBe('II кварталу 2026');
    expect(formatQuarterIn(3, 2025)).toBe('в III квартале 2025');
  });
});

describe('Годы фильтра из календаря периодов', () => {
  function catalog(years: Record<number, boolean>): PeriodCatalog {
    return {
      dataset_type: 'FIN_FACT',
      years: Object.entries(years).map(([year, hasFact]) => ({
        year: Number(year),
        has_fact: hasFact,
        months: [],
      })),
    };
  }

  it('сейчас: календарь 2025–2027, факт только за 2026 → виден один 2026', () => {
    expect(dashboardYears(catalog({ 2025: false, 2026: true, 2027: false }))).toEqual({
      years: [2026],
      defaultYear: 2026,
    });
  });

  it('факт появился за 2025 → 2025 и 2026, по умолчанию последний год с фактом', () => {
    expect(dashboardYears(catalog({ 2025: true, 2026: true, 2027: false }))).toEqual({
      years: [2025, 2026],
      defaultYear: 2026,
    });
  });

  it('факта нет нигде → все годы календаря, по умолчанию текущий календарный', () => {
    const today = new Date('2026-09-21T00:00:00Z');

    expect(dashboardYears(catalog({ 2025: false, 2026: false, 2027: false }), today)).toEqual({
      years: [2025, 2026, 2027],
      defaultYear: 2026,
    });
    expect(dashboardYears(catalog({}))).toBeNull();
  });

  it('в исходниках нет жёсткого списка лет', () => {
    const sources = import.meta.glob<string>(
      ['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../test/**'],
      { query: '?raw', import: 'default', eager: true },
    );
    const offenders = Object.entries(sources)
      .filter(([, text]) => /AVAILABLE_YEARS|DEFAULT_YEAR|years\s*[:=]\s*\[\s*20\d\d/.test(text))
      .map(([path]) => path);

    expect(Object.keys(sources).length).toBeGreaterThan(20);
    expect(offenders).toEqual([]);
  });
});

describe('URL диапазона месяцев (2.5C)', () => {
  it('period_from и period_to дают режим RANGE и не теряются при сборке адреса', () => {
    const parsed = parseDashboardQuery('?year=2026&period_from=2026-04&period_to=2026-07', ONLY_2026);

    expect(parsed).toEqual({
      period: {
        year: 2026,
        month: null,
        quarter: null,
        periodFrom: '2026-04',
        periodTo: '2026-07',
        group: null,
        category: null,
      },
      corrected: false,
      unavailableYear: null,
    });
    expect(periodModeOf(parsed.period)).toBe('RANGE');
    expect(buildDashboardQuery(parsed.period)).toBe(
      '?year=2026&period_from=2026-04&period_to=2026-07',
    );
  });

  it('месяц диапазона разворачивается в список периодов', () => {
    expect(rangeMonths('2026-04', '2026-07')).toEqual(['2026-04', '2026-05', '2026-06', '2026-07']);
    expect(rangeMonths('2026-03', '2026-03')).toEqual(['2026-03']);
  });

  it.each([
    ['?year=2026&period_from=2026-04', 'только одна граница'],
    ['?year=2026&period_to=2026-07', 'только одна граница'],
    ['?year=2026&period_from=2026-07&period_to=2026-04', 'конец раньше начала'],
    ['?year=2026&period_from=2025-12&period_to=2026-03', 'через границу года'],
    ['?year=2026&period_from=2026-13&period_to=2026-14', 'месяца не существует'],
    ['?year=2026&period_from=04.2026&period_to=07.2026', 'чужой формат'],
  ])('некорректный диапазон «%s» (%s) отбрасывается целиком', (search) => {
    const parsed = parseDashboardQuery(search, ONLY_2026);

    expect(parsed.period.periodFrom).toBeNull();
    expect(parsed.period.periodTo).toBeNull();
    expect(parsed.corrected).toBe(true);
    expect(periodModeOf(parsed.period)).toBe('YTD');
  });

  it('диапазон вместе с месяцем или кварталом не применяется', () => {
    const withMonth = parseDashboardQuery(
      '?year=2026&month=8&period_from=2026-04&period_to=2026-07',
      ONLY_2026,
    );
    const withQuarter = parseDashboardQuery(
      '?year=2026&quarter=2&period_from=2026-04&period_to=2026-07',
      ONLY_2026,
    );

    expect(periodModeOf(withMonth.period)).toBe('MONTH');
    expect(withMonth.period.periodFrom).toBeNull();
    expect(withMonth.corrected).toBe(true);
    expect(periodModeOf(withQuarter.period)).toBe('QUARTER');
    expect(withQuarter.period.periodFrom).toBeNull();
  });

  it('границы диапазона предлагаются месяцами выбранного года', () => {
    const options = monthPeriodOptions(2026);

    expect(options).toHaveLength(12);
    expect(options[0]).toEqual({ label: 'Январь', value: '2026-01' });
    expect(options[11]).toEqual({ label: 'Декабрь', value: '2026-12' });
    expect(monthPeriod(2026, 4)).toBe('2026-04');
  });
});
