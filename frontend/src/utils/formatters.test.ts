// Modified for the Nova BI demo edition. See NOTICE.
import { describe, expect, it } from 'vitest';

import {
  absDecimal,
  decimalSign,
  formatAverage,
  formatCompactMoney,
  formatDate,
  formatDateTime,
  formatInteger,
  formatCompactAmount,
  formatMoney,
  formatPeople,
  formatPercent,
  NO_VALUE,
} from './formatters';

const NBSP = ' ';
const MINUS = '−';
/** Ожидаемая строка с неразрывными пробелами вместо обычных. */
const text = (value: string) => value.replaceAll(' ', NBSP);

describe('formatMoney', () => {
  it.each([
    ['5615321000.00', '5 615 321 000,00 ₽'],
    ['0.00', '0,00 ₽'],
    ['12.5', '12,50 ₽'],
    ['-230.00', '−230,00 ₽'],
    ['361450000.00', '361 450 000,00 ₽'],
  ])('%s → %s', (value, expected) => {
    expect(formatMoney(value)).toBe(text(expected));
  });

  it('показывает знак отклонения текстом', () => {
    expect(formatMoney('320.00', { signed: true })).toBe(text('+320,00 ₽'));
    expect(formatMoney('-70.00', { signed: true })).toBe(text('−70,00 ₽'));
    expect(formatMoney('0.00', { signed: true })).toBe(text('0,00 ₽'));
  });

  it('не теряет точность: строка не превращается в number', () => {
    // 9007199254740993 не представимо в float64 — через Number получилось бы …992.
    expect(formatMoney('9007199254740993.01')).toBe(text('9 007 199 254 740 993,01 ₽'));
  });
});

describe('formatCompactMoney', () => {
  it.each([
    ['5615321000.00', '5,62 млрд ₽'],
    ['361450000.00', '361,5 млн ₽'],
    ['12345678000.00', '12,3 млрд ₽'],
    ['654321000.00', '654,3 млн ₽'],
    ['-123456000.00', '−123,5 млн ₽'],
    ['1500.00', '1,50 тыс. ₽'],
    ['950.40', '950 ₽'],
    ['0.00', '0 ₽'],
  ])('%s → %s', (value, expected) => {
    expect(formatCompactMoney(value)).toBe(text(expected));
  });

  it('при переполнении шкалы переходит к следующей', () => {
    expect(formatCompactMoney('999960000.00')).toBe(text('1,00 млрд ₽'));
  });

  it('округляет половину вверх', () => {
    expect(formatCompactMoney('5615000000.00')).toBe(text('5,62 млрд ₽'));
    expect(formatCompactMoney('5614999999.99')).toBe(text('5,61 млрд ₽'));
  });
});

describe('formatPercent', () => {
  it.each([
    ['44.03', '44,03 %'],
    ['0.00', '0,00 %'],
    ['214.29', '214,29 %'],
    ['-7.41', '−7,41 %'],
  ])('%s → %s', (value, expected) => {
    expect(formatPercent(value)).toBe(text(expected));
  });

  it('знак отклонения', () => {
    expect(formatPercent('50.00', { signed: true })).toBe(text('+50,00 %'));
  });
});

describe('численность', () => {
  it('целые и люди', () => {
    expect(formatInteger(1876)).toBe(text('1 876'));
    expect(formatInteger(-5, { signed: true })).toBe('−5');
    expect(formatInteger(90, { signed: true })).toBe('+90');
    expect(formatPeople(1876)).toBe(text('1 876 чел.'));
  });

  it('средняя численность', () => {
    expect(formatAverage('1875.50')).toBe(text('1 876 чел.'));
    expect(formatAverage('1875.50', { places: 2 })).toBe(text('1 875,50 чел.'));
    expect(formatAverage('123.45')).toBe(text('123 чел.'));
  });
});

describe('null и отсутствие данных', () => {
  it('null → «—», а не ноль', () => {
    expect(formatMoney(null)).toBe(NO_VALUE);
    expect(formatCompactMoney(null)).toBe(NO_VALUE);
    expect(formatPercent(null)).toBe(NO_VALUE);
    expect(formatInteger(null)).toBe(NO_VALUE);
    expect(formatPeople(null)).toBe(NO_VALUE);
    expect(formatAverage(null)).toBe(NO_VALUE);
    expect(NO_VALUE).toBe('—');
  });

  it('некорректная строка не выдаётся за число', () => {
    expect(formatMoney('abc')).toBe(NO_VALUE);
    expect(formatPercent('1e3')).toBe(NO_VALUE);
  });
});

describe('decimalSign', () => {
  it('знак по строке', () => {
    expect(decimalSign('-20.00')).toBe('negative');
    expect(decimalSign('0.00')).toBe('zero');
    expect(decimalSign('-0.00')).toBe('zero');
    expect(decimalSign('0.01')).toBe('positive');
    expect(decimalSign(null)).toBeNull();
  });
});

describe('absDecimal', () => {
  it('снимает знак, не трогая цифры', () => {
    expect(absDecimal('-520.00')).toBe('520.00');
    expect(absDecimal('520.00')).toBe('520.00');
    expect(absDecimal('-9007199254740993.01')).toBe('9007199254740993.01');
    expect(absDecimal(null)).toBeNull();
  });
});

describe('даты', () => {
  it('момент импорта — дата и время локали, а не строка ISO', () => {
    // Часовой пояс задаёт окружение, поэтому проверяется форма, а не конкретное время.
    expect(formatDateTime('2025-04-11T09:20:00Z')).toMatch(/^\d{2}\.\d{2}\.\d{4}, \d{2}:\d{2}$/);
    expect(formatDate('2025-03-01')).toBe('01.03.2025');
  });

  it('отсутствие и мусор — «—», а не «Invalid Date»', () => {
    expect(formatDateTime(null)).toBe(NO_VALUE);
    expect(formatDate('не дата')).toBe(NO_VALUE);
  });
});

describe('канонический денежный формат (2.5P)', () => {
  it.each([
    ['850.00', `850${NBSP}₽`],
    ['999.00', `999${NBSP}₽`],
    ['1000.00', `1,00${NBSP}тыс.${NBSP}₽`],
    ['125400.00', `125,4${NBSP}тыс.${NBSP}₽`],
    ['640265432.24', `640,3${NBSP}млн${NBSP}₽`],
    ['7720000000.00', `7,72${NBSP}млрд${NBSP}₽`],
    ['18600000000.00', `18,6${NBSP}млрд${NBSP}₽`],
  ])('%s → %s', (value, expected) => {
    expect(formatCompactMoney(value)).toBe(expected);
  });

  it('отрицательные значения считаются по той же шкале', () => {
    expect(formatCompactMoney('-106300000.00')).toBe(`${MINUS}106,3${NBSP}млн${NBSP}₽`);
    expect(formatCompactMoney('-850.00')).toBe(`${MINUS}850${NBSP}₽`);
  });

  it('бессмысленных хвостов не бывает', () => {
    expect(formatCompactMoney('640265432.24')).not.toContain('640,26');
    expect(formatCompactMoney('640265432.24').split(',')[1]).toBe(`3${NBSP}млн${NBSP}₽`);
  });

  it('ноль и отсутствие значения различимы', () => {
    expect(formatCompactMoney('0.00')).toBe(`0${NBSP}₽`);
    expect(formatCompactMoney(null)).toBe(NO_VALUE);
  });

  it('точность не зависит от float', () => {
    expect(formatCompactMoney('9007199254740993.01')).toBe(
      `9${NBSP}007${NBSP}199,3${NBSP}млрд${NBSP}₽`,
    );
  });

  it('подпись оси — то же число без символа валюты', () => {
    expect(formatCompactAmount('780000000.00')).toBe(`780,0${NBSP}млн`);
    expect(formatCompactAmount('7720000000.00')).toBe(`7,72${NBSP}млрд`);
    expect(formatCompactAmount('850.00')).toBe('850');
  });
});

describe('проценты с одним знаком', () => {
  it('доля расходов округляется до десятых', () => {
    expect(formatPercent('24.75', { places: 1 })).toBe(`24,8${NBSP}%`);
    expect(formatPercent('24.75')).toBe(`24,75${NBSP}%`);
  });
});
