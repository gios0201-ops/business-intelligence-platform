import { describe, expect, it } from 'vitest';

import type { Statement } from '../../api/types';
import { closedMonthDashboard, ytdDashboard } from '../../test/fixtures/dashboard';
import {
  comparisonReasonText,
  driverReasonText,
  statementPhrases,
  statementText,
} from './statements';

const NBSP = '\u00A0';
/** Форматтеры отделяют единицу измерения неразрывным пробелом; остальные пробелы обычные. */
const text = (value: string) => value.replace(/ (₽|%)/g, `${NBSP}$1`);

function statement(code: string, values: Statement['values']): Statement {
  return { code, severity: 'INFO', values };
}

describe('фразы утверждений', () => {
  it('отклонение от плана: направление словом, сумма и процент — по модулю', () => {
    const phrase = statementText(
      statement('PLAN_VARIANCE', {
        metric: 'expenses',
        amount: '-520.00',
        pct: '-21.49',
        fact: '1900.00',
        plan: '2420.00',
        direction: 'DOWN',
      }),
    );

    expect(phrase).toBe(text('Расходы ниже плана на 520 ₽ (21,49 %)'));
  });

  it('совпадение с планом не превращается в «отклонение 0»', () => {
    const phrase = statementText(
      statement('PLAN_VARIANCE', {
        metric: 'income',
        amount: '0.00',
        pct: '0.00',
        fact: '100.00',
        plan: '100.00',
        direction: 'FLAT',
      }),
    );

    expect(phrase).toBe('Доходы совпадают с планом');
  });

  it('изменение к предыдущему периоду называет период сравнения', () => {
    const phrase = statementText(
      statement('COMPARISON_CHANGE', {
        metric: 'expenses',
        amount: '210.00',
        pct: '40.38',
        current_period: '2025-03',
        previous_period: '2025-02',
        current_quarter: null,
        previous_quarter: null,
        direction: 'UP',
      }),
    );

    // Названы оба периода: база может быть несоседней, поэтому «за месяц» не говорится.
    expect(phrase).toBe(text('Расходы в марте 2025 больше, чем в феврале 2025, на 210 ₽ (40,38 %)'));
  });

  it('квартал сравнения — в предложном падеже, равенство — без нулевой суммы', () => {
    const values = {
      metric: 'income',
      amount: '0.00',
      pct: '0.00',
      current_period: null,
      previous_period: null,
      current_quarter: 3,
      previous_quarter: 2,
      direction: 'FLAT',
    };
    expect(statementText(statement('COMPARISON_CHANGE', values))).toBe(
      'Доходы в III квартале — как во II квартале, без изменений',
    );
    expect(
      statementText(
        statement('COMPARISON_CHANGE', {
          ...values,
          amount: '-50.00',
          pct: '-10.00',
          current_quarter: 2,
          previous_quarter: 1,
          direction: 'DOWN',
        }),
      ),
    ).toBe(text('Доходы во II квартале меньше, чем в I квартале, на 50 ₽ (10,00 %)'));
  });

  it('квартал в значениях важнее месяца', () => {
    expect(statementText(statement('PERIOD_PRELIMINARY', { period: null, quarter: 2 }))).toBe(
      'II квартал: период открыт, данные предварительные',
    );
    expect(
      statementText(statement('PERIOD_NO_FACT', { period: '2025-05', status: 'NO_DATA', quarter: null })),
    ).toBe('За май 2025 фактических данных нет');
  });

  it('драйвер называется категорией, а при плане группы — группой', () => {
    expect(
      statementText(
        statement('TOP_VARIANCE_DRIVER', {
          group_code: 'PROJECT',
          group_name: 'Проект',
          category_code: 'MATERIALS',
          category_name: 'Материалы',
          level: 'CATEGORY',
          amount: '-499.00',
          share_pct: '69.31',
          direction: 'DOWN',
        }),
      ),
    ).toBe(text('Наибольший вклад в отклонение от плана — Материалы (−499 ₽, 69,31 % итога)'));

    expect(
      statementText(
        statement('TOP_GROWTH_DRIVER', {
          group_code: 'PERSONNEL',
          group_name: 'Расходы по персоналу',
          category_code: null,
          category_name: null,
          level: 'GROUP',
          amount: '100.00',
          share_pct: null,
          direction: 'UP',
        }),
      ),
    ).toBe(text('Наибольший рост к предыдущему периоду — Расходы по персоналу (+100 ₽)'));
  });

  it('нераскрытая часть отклонения объясняется отсутствием плана', () => {
    expect(statementText(statement('VARIANCE_UNATTRIBUTED', { amount: '179.00', total: '-720.00' }))).toBe(
      text('Часть отклонения не раскладывается по категориям: +179 ₽ — у этих статей нет плана'),
    );
  });

  it('порог внимания показывается числом, без оценки «хорошо / плохо»', () => {
    const phrase = statementText(
      statement('LARGE_PLAN_VARIANCE', {
        metric: 'expenses',
        amount: '-520.00',
        pct: '-21.49',
        threshold_pct: '10.00',
        direction: 'DOWN',
      }),
    );

    expect(phrase).toBe(text('Отклонение расходов от плана — 21,49 % (порог внимания — 10,00 %)'));
    expect(phrase).not.toMatch(/хорош|плох|риск/i);
  });

  it('неизвестный код пропускается молча, а не показывается кодом', () => {
    expect(statementText(statement('SOME_FUTURE_CODE', { amount: '1.00' }))).toBeNull();

    const phrases = statementPhrases([
      statement('SOME_FUTURE_CODE', { amount: '1.00' }),
      statement('OPENING_BALANCE_UNCONFIRMED', { year: 2025 }),
    ]);

    expect(phrases).toHaveLength(1);
    expect(phrases[0]?.text).toBe('Начальный остаток года не подтверждён бизнесом');
  });

  it('утверждению без нужных значений сказать нечего', () => {
    expect(statementText(statement('PLAN_VARIANCE', { metric: 'expenses', amount: null }))).toBeNull();
    expect(statementText(statement('PLAN_MISSING', { metric: 'unknown_metric', period: '2025-05' }))).toBeNull();
  });

  it('все утверждения фикстур получают текст', () => {
    for (const fixture of [ytdDashboard, closedMonthDashboard]) {
      expect(statementPhrases(fixture.insights)).toHaveLength(fixture.insights.length);
      expect(statementPhrases(fixture.alerts)).toHaveLength(fixture.alerts.length);
    }
  });
});

describe('причины недоступности', () => {
  it.each([
    ['NOT_APPLICABLE_FOR_YTD', 'Для режима «Весь год» сопоставимого периода нет'],
    ['NO_PREVIOUS_PERIOD_IN_YEAR', 'Нет предыдущего периода в этом году'],
    ['PREVIOUS_PERIOD_NO_FACT', 'Нет данных для сравнения: в предыдущем периоде нет факта'],
    ['CURRENT_PERIOD_NO_FACT', 'Нет данных для сравнения: в выбранном периоде нет факта'],
  ])('сравнение: %s', (reason, expected) => {
    expect(comparisonReasonText(reason)).toBe(expected);
  });

  it.each([
    ['NO_FACT_IN_PERIOD', 'За выбранный период нет факта — раскладывать нечего'],
    ['NO_PLAN_FOR_PERIOD', 'За выбранный период нет плана — отклонение не считается'],
    ['NO_COMPARABLE_PERIOD', 'Сопоставимого периода для сравнения нет'],
    ['NO_FACT_IN_COMPARISON_PERIOD', 'В периоде сравнения нет факта — раскладывать нечего'],
  ])('драйверы: %s', (reason, expected) => {
    expect(driverReasonText(reason)).toBe(expected);
  });

  it('неизвестная причина не показывается кодом', () => {
    expect(comparisonReasonText('SOMETHING_NEW')).toBe('Расчёт за этот период недоступен');
    expect(driverReasonText(null)).toBe('Расчёт за этот период недоступен');
  });
});
