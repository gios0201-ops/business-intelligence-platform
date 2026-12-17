/**
 * Периоды, названия месяцев и состояние выбора данных в URL (D56).
 */

import type { DashboardPeriod } from '../api/dashboard';
import type { PeriodCatalog, PeriodRef, PeriodString } from '../api/types';

/** Годы основного фильтра и год по умолчанию — из календаря периодов backend. */
export interface DashboardYears {
  /** По возрастанию; не пустой. */
  years: readonly number[];
  defaultYear: number;
}

/**
 * Годы фильтра Dashboard из календаря `GET /api/v1/periods` — единственного источника периодов
 * (тот же календарь предлагает базу сравнения).
 *
 * Год доступен, если в нём есть хотя бы один месяц с фактом (`has_fact`: статус `OPEN` или
 * `CLOSED`, определение backend). Строки `dim_period` без факта — ещё не данные: пустой 2025 не
 * показывается, но появится сам, как только за него загрузят факт. По умолчанию — последний
 * год с фактом.
 *
 * Если факта нет ни в одном году (новая установка), доступны все годы календаря, а по умолчанию —
 * текущий календарный год, если он есть в календаре: Dashboard покажет план и явное «нет данных»,
 * а не пустую страницу. Пустой календарь — `null`: показать нечего.
 */
export function dashboardYears(catalog: PeriodCatalog, today: Date = new Date()): DashboardYears | null {
  const calendar = catalog.years.map((item) => item.year).sort((a, b) => a - b);
  if (calendar.length === 0) {
    return null;
  }
  const withFact = catalog.years
    .filter((item) => item.has_fact)
    .map((item) => item.year)
    .sort((a, b) => a - b);
  if (withFact.length > 0) {
    return { years: withFact, defaultYear: withFact[withFact.length - 1] };
  }
  const current = today.getFullYear();
  return {
    years: calendar,
    defaultYear: calendar.includes(current) ? current : calendar[calendar.length - 1],
  };
}

const MONTHS_NOMINATIVE = [
  'январь',
  'февраль',
  'март',
  'апрель',
  'май',
  'июнь',
  'июль',
  'август',
  'сентябрь',
  'октябрь',
  'ноябрь',
  'декабрь',
] as const;

const MONTHS_GENITIVE = [
  'января',
  'февраля',
  'марта',
  'апреля',
  'мая',
  'июня',
  'июля',
  'августа',
  'сентября',
  'октября',
  'ноября',
  'декабря',
] as const;

/** Дательный падеж: «к марту 2026» — подпись сравнения с предыдущим периодом. */
const MONTHS_DATIVE = [
  'январю',
  'февралю',
  'марту',
  'апрелю',
  'маю',
  'июню',
  'июлю',
  'августу',
  'сентябрю',
  'октябрю',
  'ноябрю',
  'декабрю',
] as const;

/** Предложный падеж: «чем в августе 2026» — фразы сравнения с предыдущим периодом. */
const MONTHS_PREPOSITIONAL = [
  'январе',
  'феврале',
  'марте',
  'апреле',
  'мае',
  'июне',
  'июле',
  'августе',
  'сентябре',
  'октябре',
  'ноябре',
  'декабре',
] as const;

const MONTHS_SHORT = [
  'янв',
  'фев',
  'мар',
  'апр',
  'май',
  'июн',
  'июл',
  'авг',
  'сен',
  'окт',
  'ноя',
  'дек',
] as const;

const PERIOD_PATTERN = /^(\d{4})-(0[1-9]|1[0-2])$/;

const NO_PERIOD = '—';

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export interface PeriodOption {
  label: string;
  /** `null` — «Весь год». */
  value: number | null;
}

export const PERIOD_OPTIONS: readonly PeriodOption[] = [
  { label: 'Весь год', value: null },
  ...MONTHS_NOMINATIVE.map((name, index) => ({ label: capitalize(name), value: index + 1 })),
];

/** Только месяцы: режим «Весь год» вынесен в отдельный переключатель. */
export const MONTH_OPTIONS: readonly { label: string; value: number }[] = PERIOD_OPTIONS.flatMap(
  (option) => (option.value === null ? [] : [{ label: option.label, value: option.value }]),
);

/** Режим периода. Месяц и квартал взаимоисключающие — backend на оба сразу отвечает отказом. */
export type PeriodMode = 'MONTH' | 'QUARTER' | 'YTD' | 'RANGE';

const QUARTER_NUMERALS = ['I', 'II', 'III', 'IV'] as const;

export const QUARTER_OPTIONS: readonly { label: string; value: number }[] = QUARTER_NUMERALS.map(
  (numeral, index) => ({ label: `${numeral} квартал`, value: index + 1 }),
);

export const PERIOD_MODE_OPTIONS: readonly { label: string; value: PeriodMode }[] = [
  { label: 'Месяц', value: 'MONTH' },
  { label: 'Квартал', value: 'QUARTER' },
  { label: 'Диапазон', value: 'RANGE' },
  { label: 'Весь год', value: 'YTD' },
];

/** Режим выводится из выбора, а не хранится отдельно: два источника истины разошлись бы. */
export function periodModeOf(period: DashboardPeriod): PeriodMode {
  if (period.periodFrom != null && period.periodTo != null) {
    return 'RANGE';
  }
  if (period.quarter != null) {
    return 'QUARTER';
  }
  return period.month === null ? 'YTD' : 'MONTH';
}

/** Месяцы диапазона включительно: `('2026-04', '2026-07')` → четыре периода. */
export function rangeMonths(from: PeriodString, to: PeriodString): PeriodString[] {
  const first = Number.parseInt(from.slice(5, 7), 10);
  const last = Number.parseInt(to.slice(5, 7), 10);
  const year = from.slice(0, 4);
  const months: PeriodString[] = [];
  for (let month = Math.min(first, last); month <= Math.max(first, last); month += 1) {
    months.push(`${year}-${String(month).padStart(2, '0')}` as PeriodString);
  }
  return months;
}

/** `(2026, 4)` → `"2026-04"`: месяц года как период API. */
export function monthPeriod(year: number, month: number): PeriodString {
  return `${year}-${String(month).padStart(2, '0')}` as PeriodString;
}

/** Двенадцать месяцев года как варианты выбора границ диапазона. */
export function monthPeriodOptions(year: number): { label: string; value: PeriodString }[] {
  return MONTH_OPTIONS.map((option) => ({
    label: option.label,
    value: monthPeriod(year, option.value),
  }));
}

/** Квартал месяца: 1–3 → 1, 4–6 → 2 и так далее. */
export function quarterOfMonth(month: number): number {
  return Math.floor((month - 1) / 3) + 1;
}

/** `2` → `"II квартал"`, с годом — `"II квартал 2026"`. */
export function formatQuarter(quarter: number | null, year?: number | null): string {
  const numeral = quarter === null ? undefined : QUARTER_NUMERALS[quarter - 1];
  if (!numeral) {
    return NO_PERIOD;
  }
  return year == null ? `${numeral} квартал` : `${numeral} квартал ${year}`;
}

function parts(period: PeriodString): { year: string; monthIndex: number } | null {
  const match = PERIOD_PATTERN.exec(period);
  if (!match) {
    return null;
  }
  return { year: match[1], monthIndex: Number.parseInt(match[2], 10) - 1 };
}

/** `"2026-08"` → `"август 2026"`. */
export function formatPeriod(period: PeriodString | null): string {
  const parsed = period ? parts(period) : null;
  return parsed ? `${MONTHS_NOMINATIVE[parsed.monthIndex]} ${parsed.year}` : NO_PERIOD;
}

/** `"2026-08"` → `"августа 2026"` («на конец августа 2026»). */
export function formatPeriodGenitive(period: PeriodString | null): string {
  const parsed = period ? parts(period) : null;
  return parsed ? `${MONTHS_GENITIVE[parsed.monthIndex]} ${parsed.year}` : NO_PERIOD;
}

/** `"2026-08"` → `"в августе 2026"`. */
export function formatPeriodIn(period: PeriodString | null): string {
  const parsed = period ? parts(period) : null;
  return parsed ? `в ${MONTHS_PREPOSITIONAL[parsed.monthIndex]} ${parsed.year}` : NO_PERIOD;
}

/** `2` → `"во II квартале"`: «во втором», остальные — «в I, III, IV квартале»; с годом — «во II квартале 2026». */
export function formatQuarterIn(quarter: number | null, year?: number | null): string {
  const numeral = quarter === null ? undefined : QUARTER_NUMERALS[quarter - 1];
  if (!numeral) {
    return NO_PERIOD;
  }
  const suffix = year == null ? '' : ` ${year}`;
  return `${quarter === 2 ? 'во' : 'в'} ${numeral} квартале${suffix}`;
}

/** `"2026-03"` → `"марту 2026"`: «к марту 2026» — изменение к периоду сравнения. */
export function formatPeriodDative(period: PeriodString | null): string {
  const parsed = period ? parts(period) : null;
  return parsed ? `${MONTHS_DATIVE[parsed.monthIndex]} ${parsed.year}` : NO_PERIOD;
}

/** `2` → `"II кварталу"`, с годом — `"II кварталу 2026"`. */
export function formatQuarterDative(quarter: number | null, year?: number | null): string {
  const numeral = quarter === null ? undefined : QUARTER_NUMERALS[quarter - 1];
  if (!numeral) {
    return NO_PERIOD;
  }
  return year == null ? `${numeral} кварталу` : `${numeral} кварталу ${year}`;
}

/** `"2026-08"` → `"авг"` для оси графика. */
export function formatPeriodShort(period: PeriodString): string {
  const parsed = parts(period);
  return parsed ? MONTHS_SHORT[parsed.monthIndex] : period;
}

/** `["2026-01", …, "2026-08"]` → `"январь–август 2026"`. */
export function formatPeriodRange(periods: readonly PeriodString[]): string | null {
  if (periods.length === 0) {
    return null;
  }
  const first = parts(periods[0]);
  const last = parts(periods[periods.length - 1]);
  if (!first || !last) {
    return null;
  }
  if (periods.length === 1) {
    return formatPeriod(periods[0]);
  }
  const yearSuffix = first.year === last.year ? '' : ` ${first.year}`;
  return `${MONTHS_NOMINATIVE[first.monthIndex]}${yearSuffix}–${MONTHS_NOMINATIVE[last.monthIndex]} ${last.year}`;
}

/** Название периода расчёта из ответа API: месяц, квартал или диапазон «весь год». */
export function formatPeriodRef(ref: PeriodRef | null): string {
  if (!ref) {
    return NO_PERIOD;
  }
  if (ref.mode === 'QUARTER') {
    const year = ref.periods.length > 0 ? parts(ref.periods[0])?.year : undefined;
    return formatQuarter(ref.quarter, year === undefined ? null : Number.parseInt(year, 10));
  }
  if (ref.mode === 'MONTH') {
    return formatPeriod(ref.period);
  }
  return formatPeriodRange(ref.periods) ?? 'весь год';
}

/**
 * «К марту 2026», «к I кварталу 2026» — подпись изменения к предыдущему периоду.
 * Для диапазона и неизвестного периода — «к предыдущему периоду», без выдуманной даты.
 */
export function formatComparedTo(ref: PeriodRef | null): string {
  if (ref?.mode === 'MONTH' && ref.period) {
    const parsed = parts(ref.period);
    if (parsed) {
      return `К ${MONTHS_DATIVE[parsed.monthIndex]} ${parsed.year}`;
    }
  }
  if (ref?.mode === 'QUARTER' && ref.quarter !== null) {
    const numeral = QUARTER_NUMERALS[ref.quarter - 1];
    const year = ref.periods.length > 0 ? parts(ref.periods[0])?.year : undefined;
    if (numeral) {
      return year ? `К ${numeral} кварталу ${year}` : `К ${numeral} кварталу`;
    }
  }
  return 'К предыдущему периоду';
}

// --- состояние выбора в URL ---------------------------------------------------------------

export interface ParsedDashboardQuery {
  period: DashboardPeriod;
  /** В URL были некорректные или неизвестные значения — адрес нужно исправить. */
  corrected: boolean;
  /** Год из адреса, за который данных нет (заменён годом по умолчанию); иначе `null`. */
  unavailableYear: number | null;
}

const INTEGER_PATTERN = /^\d{1,4}$/;
/** Коды справочника backend: латиница, цифры и подчёркивание. Длина — предел параметра API. */
const GROUP_CODE_PATTERN = /^[A-Za-z0-9_-]{1,32}$/;
const CATEGORY_CODE_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

interface Bounded {
  min: number;
  max: number;
}

/** Целое из URL в заданных границах; всё остальное — повод исправить адрес. */
function boundedNumber(raw: string | null, { min, max }: Bounded): { value: number | null; corrected: boolean } {
  if (raw === null) {
    return { value: null, corrected: false };
  }
  const candidate = INTEGER_PATTERN.test(raw) ? Number.parseInt(raw, 10) : NaN;
  if (Number.isInteger(candidate) && candidate >= min && candidate <= max) {
    return { value: candidate, corrected: false };
  }
  return { value: null, corrected: true };
}

function code(raw: string | null, pattern: RegExp): { value: string | null; corrected: boolean } {
  if (raw === null) {
    return { value: null, corrected: false };
  }
  return pattern.test(raw) ? { value: raw, corrected: false } : { value: null, corrected: true };
}

/**
 * `?year=2026&month=8&group=PAYROLL` → выбор данных. Некорректные значения в запрос к API не
 * уходят: вместо них — «Весь год», год по умолчанию и снятый фильтр.
 *
 * Год проверяется по доступным годам календаря (`dashboardYears`). Корректный, но недоступный
 * год (за него нет данных) заменяется годом по умолчанию, а сам запрошенный год возвращается
 * в `unavailableYear`, чтобы страница сказала об этом явно, а не показала другой год молча.
 *
 * Месяц и квартал вместе — противоречие, а не приоритет: backend отвечает на такой запрос 422,
 * поэтому в адресе остаётся месяц, а квартал отбрасывается с пометкой «адрес исправлен».
 */
export function parseDashboardQuery(search: string, available: DashboardYears): ParsedDashboardQuery {
  const params = new URLSearchParams(search);
  const rawYear = params.get('year');

  let corrected = false;
  let unavailableYear: number | null = null;
  let year = available.defaultYear;
  if (rawYear !== null && INTEGER_PATTERN.test(rawYear)) {
    const candidate = Number.parseInt(rawYear, 10);
    if (available.years.includes(candidate)) {
      year = candidate;
    } else {
      corrected = true;
      unavailableYear = candidate;
    }
  } else {
    corrected = true;
  }

  const month = boundedNumber(params.get('month'), { min: 1, max: 12 });
  const quarter = boundedNumber(params.get('quarter'), { min: 1, max: 4 });
  const group = code(params.get('group'), GROUP_CODE_PATTERN);
  const category = code(params.get('category'), CATEGORY_CODE_PATTERN);
  corrected = corrected || month.corrected || quarter.corrected || group.corrected || category.corrected;

  let selectedQuarter = quarter.value;
  if (month.value !== null && selectedQuarter !== null) {
    selectedQuarter = null;
    corrected = true;
  }

  // Диапазон месяцев (2.5C): обе границы, один год, начало не позже конца. Неполный или
  // противоречивый диапазон в API не уходит — адрес исправляется на безопасный.
  const range = rangeFromQuery(params, year);
  corrected = corrected || range.corrected;
  let selectedRange = range.value;
  if (selectedRange !== null && (month.value !== null || selectedQuarter !== null)) {
    selectedRange = null;
    corrected = true;
  }

  const compareYear = boundedNumber(params.get('compare_year'), YEAR_BOUNDS);
  const compareMonth = boundedNumber(params.get('compare_month'), { min: 1, max: 12 });
  const compareQuarter = boundedNumber(params.get('compare_quarter'), { min: 1, max: 4 });
  const base: DashboardPeriod = {
    year,
    month: month.value,
    quarter: selectedQuarter,
    periodFrom: selectedRange?.from ?? null,
    periodTo: selectedRange?.to ?? null,
    group: group.value,
    category: category.value,
  };
  // Недопустимый год сравнения не заменяется годом основного периода: это был бы другой
  // период, а не запрошенный. Такое сравнение отбрасывается целиком.
  const compared = compareYear.corrected
    ? base
    : withComparison(base, {
        compareYear: compareYear.value,
        compareMonth: compareMonth.value,
        compareQuarter: compareQuarter.value,
      });
  const requested = [compareYear.value, compareMonth.value, compareQuarter.value].filter(
    (value) => value !== null,
  ).length;
  const kept = [compared.compareYear, compared.compareMonth, compared.compareQuarter].filter(
    (value) => value != null,
  ).length;
  corrected =
    corrected ||
    compareYear.corrected ||
    compareMonth.corrected ||
    compareQuarter.corrected ||
    kept < requested;

  return { period: compared, corrected, unavailableYear };
}

interface RangeFromQuery {
  value: { from: PeriodString; to: PeriodString } | null;
  corrected: boolean;
}

/** Границы диапазона из адреса: обе, одного года и по возрастанию — иначе диапазона нет. */
function rangeFromQuery(params: URLSearchParams, year: number): RangeFromQuery {
  const from = params.get('period_from');
  const to = params.get('period_to');
  if (from === null && to === null) {
    return { value: null, corrected: false };
  }
  if (from === null || to === null || !PERIOD_PATTERN.test(from) || !PERIOD_PATTERN.test(to)) {
    return { value: null, corrected: true };
  }
  const sameYear = from.slice(0, 4) === String(year) && to.slice(0, 4) === String(year);
  if (!sameYear || from > to) {
    return { value: null, corrected: true };
  }
  return { value: { from, to }, corrected: false };
}

/** Технические границы года — те же, что у календаря backend (`dim_period`). */
const YEAR_BOUNDS: Bounded = { min: 2000, max: 2100 };

export interface ComparisonTarget {
  year: number;
  month?: number | null;
  quarter?: number | null;
}

/**
 * Выбор с периодом сравнения, если он допустим; иначе — выбор без него (сравнение с
 * предыдущим периодом). Месяц сравнивается только с месяцем, квартал — только с кварталом,
 * в режиме «весь год» сравнения нет, период не сравнивается сам с собой. Поля сравнения в
 * выборе появляются только когда сравнение выбрано: старые ссылки дают прежний выбор.
 */
export function withComparison(
  period: DashboardPeriod,
  target: { compareYear?: number | null; compareMonth?: number | null; compareQuarter?: number | null },
): DashboardPeriod {
  const {
    compareYear: _year,
    compareMonth: _month,
    compareQuarter: _quarter,
    ...rest
  } = period;
  const year = target.compareYear ?? period.year;
  if (period.month !== null && target.compareMonth != null && target.compareQuarter == null) {
    if (year === period.year && target.compareMonth === period.month) {
      return rest;
    }
    return { ...rest, compareYear: year, compareMonth: target.compareMonth };
  }
  if (
    period.month === null &&
    period.quarter != null &&
    target.compareQuarter != null &&
    target.compareMonth == null
  ) {
    if (year === period.year && target.compareQuarter === period.quarter) {
      return rest;
    }
    return { ...rest, compareYear: year, compareQuarter: target.compareQuarter };
  }
  return rest;
}

/** Выбран ли период сравнения вручную (а не предыдущий по умолчанию). */
export function hasSelectedComparison(period: DashboardPeriod): boolean {
  return period.compareMonth != null || period.compareQuarter != null;
}

/** Выбор → `?year=2026`, `?year=2026&month=8` или `?year=2026&quarter=2&group=PAYROLL`. */
export function buildDashboardQuery(period: DashboardPeriod): string {
  const params = new URLSearchParams({ year: String(period.year) });
  if (period.month !== null) {
    params.set('month', String(period.month));
  } else if (period.quarter != null) {
    params.set('quarter', String(period.quarter));
  } else if (period.periodFrom != null && period.periodTo != null) {
    params.set('period_from', period.periodFrom);
    params.set('period_to', period.periodTo);
  }
  if (period.group != null) {
    params.set('group', period.group);
  }
  if (period.category != null) {
    params.set('category', period.category);
  }
  // Недопустимое сравнение в адрес не попадает: смена месяца или режима его сбрасывает.
  const compared = withComparison(period, period);
  if (compared.compareMonth != null || compared.compareQuarter != null) {
    params.set('compare_year', String(compared.compareYear));
    if (compared.compareMonth != null) {
      params.set('compare_month', String(compared.compareMonth));
    } else {
      params.set('compare_quarter', String(compared.compareQuarter));
    }
  }
  return `?${params.toString()}`;
}

/** Выбран ли хоть один фильтр справочника — для действия «Сбросить фильтры». */
export function hasDimensionFilter(period: DashboardPeriod): boolean {
  return period.group != null || period.category != null;
}
