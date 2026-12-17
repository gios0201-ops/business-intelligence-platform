// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Форматирование значений API для показа (D54).
 *
 * Деньги, проценты и средние приходят десятичными строками. Здесь они НЕ превращаются в
 * `number`: разбор строки, группировка разрядов и округление для показа выполняются над
 * цифрами строки и точной целочисленной арифметикой `BigInt`. Поэтому
 * `"9007199254740993.01"` показывается точно, а не с погрешностью float.
 *
 * Для координат графиков — отдельный адаптер `utils/chartNumbers.ts`.
 */

import type { DecimalString } from '../api/types';

export const NO_VALUE = '—';

const NBSP = ' ';
const MINUS = '−';
const RUBLE = '₽';
const DECIMAL_PATTERN = /^(-)?(\d+)(?:\.(\d+))?$/;

interface ParsedDecimal {
  negative: boolean;
  integer: string;
  fraction: string;
}

export interface SignOptions {
  /** Показывать «+» у положительных значений (отклонения). */
  signed?: boolean;
}

function parseDecimal(value: DecimalString): ParsedDecimal | null {
  const match = DECIMAL_PATTERN.exec(value.trim());
  if (!match) {
    return null;
  }
  return {
    negative: match[1] === '-',
    integer: match[2].replace(/^0+(?=\d)/, ''),
    fraction: match[3] ?? '',
  };
}

function isZeroDigits(digits: string): boolean {
  return /^0*$/.test(digits);
}

/** Округление до `places` знаков по правилу half-up — точно, без float. */
function roundDecimal(parsed: ParsedDecimal, places: number): ParsedDecimal {
  const scale = parsed.fraction.length;
  let magnitude = BigInt(parsed.integer + parsed.fraction);
  if (scale > places) {
    const divisor = 10n ** BigInt(scale - places);
    const remainder = magnitude % divisor;
    magnitude /= divisor;
    if (remainder * 2n >= divisor) {
      magnitude += 1n;
    }
  } else if (scale < places) {
    magnitude *= 10n ** BigInt(places - scale);
  }
  const digits = magnitude.toString().padStart(places + 1, '0');
  const integer = places === 0 ? digits : digits.slice(0, -places);
  const fraction = places === 0 ? '' : digits.slice(-places);
  return { negative: parsed.negative && magnitude !== 0n, integer, fraction };
}

/** Сдвиг запятой влево на `power` разрядов: 5615321000.00 → 5.61532100000 (power = 9). */
function shiftLeft(parsed: ParsedDecimal, power: number): ParsedDecimal {
  const padded = parsed.integer.padStart(power + 1, '0');
  return {
    negative: parsed.negative,
    integer: padded.slice(0, -power).replace(/^0+(?=\d)/, ''),
    fraction: padded.slice(-power) + parsed.fraction,
  };
}

function groupDigits(integer: string): string {
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
}

function signOf(parsed: ParsedDecimal, options: SignOptions): string {
  if (isZeroDigits(parsed.integer + parsed.fraction)) {
    return '';
  }
  if (parsed.negative) {
    return MINUS;
  }
  return options.signed ? '+' : '';
}

function render(parsed: ParsedDecimal, options: SignOptions): string {
  const fraction = parsed.fraction ? `,${parsed.fraction}` : '';
  return `${signOf(parsed, options)}${groupDigits(parsed.integer)}${fraction}`;
}

/** Точная сумма: `"5615321000.00"` → `"5 615 321 000,00 ₽"`. */
export function formatMoney(value: DecimalString | null, options: SignOptions = {}): string {
  if (value === null) {
    return NO_VALUE;
  }
  const parsed = parseDecimal(value);
  if (!parsed) {
    return NO_VALUE;
  }
  return `${render(roundDecimal(parsed, 2), options)}${NBSP}${RUBLE}`;
}

const COMPACT_SCALES = [
  { power: 9, unit: 'млрд' },
  { power: 6, unit: 'млн' },
  { power: 3, unit: 'тыс.' },
] as const;

/**
 * Канонический денежный формат BI: одна шкала для всего интерфейса.
 *
 * | Величина | Показывается |
 * |---|---|
 * | меньше 1 000 ₽ | точное число рублей |
 * | от 1 000 ₽ | тыс. ₽ |
 * | от 1 000 000 ₽ | млн ₽ |
 * | от 1 000 000 000 ₽ | млрд ₽ |
 *
 * Знаков после запятой ровно столько, сколько несёт смысл: одна значащая цифра до запятой —
 * два знака после, две-три — один. Хвостов вроде «640,26543724 млн ₽» не бывает.
 *
 * Этим форматом показываются ВСЕ видимые пользователю деньги: карточки, таблицы, подписи и
 * подсказки графиков. Точная сумма остаётся рядом — в подсказке, строке детализации или
 * атрибуте `title` (`formatMoney`). Выгрузки XLSX не форматируются вовсе: там числа.
 */
export function formatCompactMoney(value: DecimalString | null, options: SignOptions = {}): string {
  const text = formatCompactAmount(value, options);
  return text === NO_VALUE ? NO_VALUE : `${text}${NBSP}${RUBLE}`;
}

/**
 * То же число в той же шкале, но без символа валюты: подпись деления оси, где рубль назван
 * один раз в названии оси. Шкала та же, что у `formatCompactMoney`, поэтому ось и подсказка
 * одного графика не могут разойтись.
 */
export function formatCompactAmount(
  value: DecimalString | null,
  options: SignOptions = {},
): string {
  if (value === null) {
    return NO_VALUE;
  }
  const parsed = parseDecimal(value);
  if (!parsed) {
    return NO_VALUE;
  }
  for (const [index, scale] of COMPACT_SCALES.entries()) {
    if (parsed.integer.length <= scale.power) {
      continue;
    }
    const shifted = shiftLeft(parsed, scale.power);
    const rounded = roundDecimal(shifted, shifted.integer.length === 1 ? 2 : 1);
    // 999,96 млн после округления — это уже 1 000,0 млн: берём следующую шкалу.
    if (rounded.integer.length > 3 && index > 0) {
      const larger = COMPACT_SCALES[index - 1];
      const again = roundDecimal(shiftLeft(parsed, larger.power), 2);
      return `${render(again, options)}${NBSP}${larger.unit}`;
    }
    return `${render(rounded, options)}${NBSP}${scale.unit}`;
  }
  return render(roundDecimal(parsed, 0), options);
}

/**
 * Процент: `"44.03"` → `"44,03 %"`; с `places: 1` — `"44,0 %"`.
 *
 * Два знака — канонический формат процентов отклонения и выполнения. Один знак нужен там,
 * где процент стоит рядом с короткой суммой в одну строку (доля расходов, D157): второй
 * знак там не несёт смысла и удлиняет строку.
 */
export function formatPercent(
  value: DecimalString | null,
  options: SignOptions & { places?: 0 | 1 | 2 } = {},
): string {
  if (value === null) {
    return NO_VALUE;
  }
  const parsed = parseDecimal(value);
  if (!parsed) {
    return NO_VALUE;
  }
  return `${render(roundDecimal(parsed, options.places ?? 2), options)}${NBSP}%`;
}

/** Целое число (численность из API приходит целым): `1876` → `"1 876"`. */
export function formatInteger(value: number | null, options: SignOptions = {}): string {
  if (value === null || !Number.isInteger(value)) {
    return NO_VALUE;
  }
  const parsed: ParsedDecimal = {
    negative: value < 0,
    integer: String(Math.abs(value)),
    fraction: '',
  };
  return render(parsed, options);
}

/** Численность людей: `1876` → `"1 876 чел."`. */
export function formatPeople(value: number | null, options: SignOptions = {}): string {
  const text = formatInteger(value, options);
  return text === NO_VALUE ? NO_VALUE : `${text}${NBSP}чел.`;
}

/**
 * Средняя численность: `"1875.50"` → `"1 876 чел."` (по умолчанию до целых),
 * `formatAverage("1875.50", { places: 2 })` → `"1 875,50 чел."`.
 */
export function formatAverage(value: DecimalString | null, options: { places?: 0 | 1 | 2 } = {}): string {
  if (value === null) {
    return NO_VALUE;
  }
  const parsed = parseDecimal(value);
  if (!parsed) {
    return NO_VALUE;
  }
  return `${render(roundDecimal(parsed, options.places ?? 0), {})}${NBSP}чел.`;
}

/** Значение без знака: `"-520.00"` → `"520.00"`. Строка, а не вычисление. */
export function absDecimal(value: DecimalString | null): DecimalString | null {
  if (value === null) {
    return null;
  }
  const trimmed = value.trim();
  return trimmed.startsWith('-') ? trimmed.slice(1) : trimmed;
}

const DATE_TIME_FORMAT = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
const DATE_FORMAT = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short' });

function formatMoment(value: string | null, format: Intl.DateTimeFormat): string {
  if (value === null) {
    return NO_VALUE;
  }
  const moment = new Date(value);
  return Number.isNaN(moment.getTime()) ? NO_VALUE : format.format(moment);
}

/** Момент времени из API (ISO 8601) → `"17.09.26, 14:03"`. */
export function formatDateTime(value: string | null): string {
  return formatMoment(value, DATE_TIME_FORMAT);
}

/** Дата из API (`"2026-09-01"`) → `"01.09.2026"` в коротком виде локали. */
export function formatDate(value: string | null): string {
  return formatMoment(value, DATE_FORMAT);
}

export type DecimalSign = 'positive' | 'negative' | 'zero';

/** Знак значения по строке — для оттенка текста, не для вычислений. */
export function decimalSign(value: DecimalString | null): DecimalSign | null {
  if (value === null) {
    return null;
  }
  const parsed = parseDecimal(value);
  if (!parsed) {
    return null;
  }
  if (isZeroDigits(parsed.integer + parsed.fraction)) {
    return 'zero';
  }
  return parsed.negative ? 'negative' : 'positive';
}
