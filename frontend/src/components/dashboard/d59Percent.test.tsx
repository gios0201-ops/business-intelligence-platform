import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { Comparison, DashboardResponse, MetricValues, PlanFact } from '../../api/types';
import { closedMonthDashboard, selectedComparisonDashboard } from '../../test/fixtures/dashboard';
import { KpiCards } from './KpiCards';
import { PeriodComparisonPanel } from './PeriodComparisonPanel';
import { PlanFactTable } from './PlanFactTable';
import { NOT_MEANINGFUL_TEXT, notMeaningfulHint, PercentValue } from './values';

// Testing Library приводит неразрывные пробелы форматтеров к обычным.
const SPACE = ' ';
const SIGN_HINT = 'Процент не рассчитывается: план и факт несопоставимы по знаку';
const ZERO_HINT = 'Процент не рассчитывается для нулевой или несопоставимой базы';

function cardOf(title: string): HTMLElement {
  const card = screen.getByText(title).closest('.ant-card');
  if (!(card instanceof HTMLElement)) {
    throw new Error(`карточка «${title}» не найдена`);
  }
  return card;
}

/** Доходы: план −100, факт +50 — разные знаки (синтетика). */
const SIGN_MISMATCH: MetricValues = {
  fact: '50.00',
  plan: '-100.00',
  variance_amount: '150.00',
  variance_pct: null,
  progress_pct: null,
  pct_reason: 'SIGN_MISMATCH',
};

/** Обе величины отрицательные: (−120 + 100) / |−100| = −20 %, выполнение 120 %. */
const BOTH_NEGATIVE: MetricValues = {
  fact: '-120.00',
  plan: '-100.00',
  variance_amount: '-20.00',
  variance_pct: '-20.00',
  progress_pct: '120.00',
  pct_reason: null,
};

function withIncome(income: MetricValues, ytdIncome: MetricValues): DashboardResponse {
  const base = closedMonthDashboard;
  return {
    ...base,
    finance_summary: { ...base.finance_summary, totals: { ...base.finance_summary.totals, income } },
    ytd: base.ytd && { ...base.ytd, totals: { ...base.ytd.totals, income: ytdIncome } },
  };
}

describe('D59: «н/з» вместо вводящего в заблуждение процента', () => {
  it('PercentValue: «н/з» с подсказкой по причине, обычный процент и «—» без причины', () => {
    render(
      <>
        <span data-testid="sign">
          <PercentValue value={null} reason="SIGN_MISMATCH" signed />
        </span>
        <span data-testid="zero">
          <PercentValue value={null} reason="ZERO_BASE" />
        </span>
        <span data-testid="comparison">
          <PercentValue value={null} reason="SIGN_MISMATCH" context="comparison" />
        </span>
        <span data-testid="value">
          <PercentValue value="-5.52" reason={null} signed />
        </span>
        <span data-testid="missing">
          <PercentValue value={null} reason={null} />
        </span>
      </>,
    );

    expect(screen.getByTestId('sign')).toHaveTextContent(NOT_MEANINGFUL_TEXT);
    expect(screen.getByLabelText(`н/з: ${SIGN_HINT}`)).toBeInTheDocument();
    expect(screen.getByLabelText(`н/з: ${ZERO_HINT}`)).toBeInTheDocument();
    expect(screen.getByTestId('comparison').querySelector('[aria-label]')?.getAttribute('aria-label')).toBe(
      `н/з: ${notMeaningfulHint('SIGN_MISMATCH', 'comparison')}`,
    );
    expect(screen.getByTestId('value')).toHaveTextContent(`−5,52${SPACE}%`);
    // Нет плана или данных — это не D59: остаётся «—», а не «н/з».
    expect(screen.getByTestId('missing')).toHaveTextContent('—');
  });

  it('KPI «Доходы»: рубли остаются, проценты — «н/з»; обе отрицательные — числа', () => {
    render(<KpiCards data={withIncome(SIGN_MISMATCH, BOTH_NEGATIVE)} />);

    const card = cardOf('Доходы');
    expect(card).toHaveTextContent(`+150${SPACE}₽ (н/з)`);
    // Изменение к февралю: −230 против +480 — смена знака, процента нет (раньше −147,92 %).
    expect(card).not.toHaveTextContent('147,92');
    // Отклонение к плану: «Выполнение» пользователю больше не показывается (2.5A), поэтому
    // маркер «н/з» в карточке ровно один.
    expect(within(card).getAllByLabelText(`н/з: ${SIGN_HINT}`)).toHaveLength(1);
    const ytd = within(card).getByTestId('kpi-ytd');
    expect(ytd).toHaveTextContent(`−20${SPACE}₽ (−20,00${SPACE}%)`);
    expect(ytd).not.toHaveTextContent('н/з');
  });

  it('таблица план-факт: колонки «Выполнение, %» нет, остальные на месте (2.5A)', () => {
    const planFact: PlanFact = {
      groups: [
        {
          code: 'PERSONNEL',
          name: 'Расходы по персоналу',
          kind: 'expense',
          plan_level: 'CATEGORY',
          fact: '1.00',
          plan: '2.00',
          variance_amount: '-1.00',
          variance_pct: '-50.00',
          progress_pct: '50.00',
          pct_reason: null,
          categories: [],
        },
      ],
    };
    render(<PlanFactTable planFact={planFact} fullYearPlan={null} />);

    const headers = Array.from(document.querySelectorAll('th')).map((cell) => cell.textContent?.trim());
    expect(headers).toContain('План');
    expect(headers).toContain('Факт');
    expect(headers).toContain('Отклонение');
    expect(headers).toContain('Отклонение, %');
    expect(headers).not.toContain('Выполнение, %');
  });

  it('таблица план-факт: «н/з» в обоих процентах строки, суммы без изменений', () => {
    const planFact: PlanFact = {
      groups: [
        {
          code: 'PERSONNEL',
          name: 'Расходы по персоналу',
          kind: 'expense',
          plan_level: 'CATEGORY',
          fact: '1.00',
          plan: '-2.00',
          variance_amount: '3.00',
          variance_pct: null,
          progress_pct: null,
          pct_reason: 'SIGN_MISMATCH',
          categories: [
            {
              code: 'APARTMENT_RENT',
              name: 'Аренда квартир',
              sort_order: 3,
              fact: '1.00',
              plan: '-2.00',
              variance_amount: '3.00',
              variance_pct: null,
              progress_pct: null,
              pct_reason: 'SIGN_MISMATCH',
            },
            {
              code: 'PATENTS',
              name: 'Патенты',
              sort_order: 4,
              fact: '5.00',
              plan: '0.00',
              variance_amount: '5.00',
              variance_pct: null,
              progress_pct: null,
              pct_reason: 'ZERO_BASE',
            },
          ],
        },
      ],
    };

    render(<PlanFactTable planFact={planFact} fullYearPlan={null} />);

    const group = screen.getByText('Расходы по персоналу').closest('tr') as HTMLElement;
    // Суммы в таблице короткие (2.5G); точное значение остаётся в подсказке ячейки.
    expect(group).toHaveTextContent('+3');
    // В строке таблицы остался только «Отклонение, %»: колонку «Выполнение, %» убрали (2.5A).
    expect(within(group).getAllByLabelText(`н/з: ${SIGN_HINT}`)).toHaveLength(1);
  });

  it('сравнение периодов: смена знака — «н/з» с подсказкой про периоды, изменение в рублях есть', () => {
    const base = selectedComparisonDashboard.comparison as Comparison;
    const comparison: Comparison = {
      ...base,
      totals: base.totals.map((metric) =>
        metric.key === 'net_cashflow'
          ? { ...metric, delta_pct: null, delta_pct_reason: 'SIGN_MISMATCH' as const }
          : metric,
      ),
    };

    render(<PeriodComparisonPanel comparison={comparison} />);

    expect(
      screen.getAllByLabelText(`н/з: ${notMeaningfulHint('SIGN_MISMATCH', 'comparison')}`),
    ).not.toHaveLength(0);
    expect(screen.queryByText(/22\s?901/)).not.toBeInTheDocument();
  });
});
