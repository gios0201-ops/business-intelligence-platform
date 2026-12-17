// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ytdDashboard } from '../../test/fixtures/dashboard';
import { MonthlyDynamicsChart, buildDynamicsOption, type DynamicsView } from './MonthlyDynamicsChart';

const periods = ytdDashboard.dynamics.periods;

function series(view: DynamicsView, index: number): unknown[] {
  const option = buildDynamicsOption(periods, view);
  const item = Array.isArray(option.series) ? option.series[index] : undefined;
  return (item?.data as unknown[]) ?? [];
}

function seriesName(view: DynamicsView, index: number): string | undefined {
  const option = buildDynamicsOption(periods, view);
  const item = Array.isArray(option.series) ? option.series[index] : undefined;
  return item?.name as string | undefined;
}

function values(view: DynamicsView, index: number): (number | null)[] {
  return series(view, index).map((point) =>
    typeof point === 'object' && point !== null
      ? ((point as { value: number | null }).value ?? null)
      : ((point as number | null) ?? null),
  );
}

describe('динамика: план линией', () => {
  it('план доходов и расходов — отдельные ряды поверх столбцов факта', () => {
    expect(seriesName('MONTHLY', 0)).toBe('Доходы, факт');
    expect(seriesName('MONTHLY', 3)).toBe('Доходы, план');
    expect(seriesName('MONTHLY', 4)).toBe('Расходы, план');
    // План известен на все 12 месяцев, факт — только по апрель.
    expect(values('MONTHLY', 3)).toEqual([1200, 900, 600, 100, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000]);
    expect(values('MONTHLY', 0).slice(4).every((point) => point === null)).toBe(true);
  });
});

describe('динамика: легенда на узком экране', () => {
  it('переносится по строкам, а не прокручивается, и получает место под графиком', () => {
    const wide = buildDynamicsOption(periods, 'MONTHLY');
    const narrow = buildDynamicsOption(periods, 'MONTHLY', { narrow: true });
    const legendType = (option: typeof wide) => (option.legend as { type: string }).type;
    const gridBottom = (option: typeof wide) => (option.grid as { bottom: number }).bottom;

    expect(legendType(wide)).toBe('scroll');
    expect(legendType(narrow)).toBe('plain');
    expect(gridBottom(narrow)).toBeGreaterThan(gridBottom(wide));
  });
});

describe('динамика: накопительный итог', () => {
  it('значения берутся из полей API, а не суммируются во frontend', () => {
    expect(values('CUMULATIVE', 0).slice(0, 4)).toEqual([1000, 2000, 2500, 2600]);
    expect(values('CUMULATIVE', 2).slice(0, 4)).toEqual([350, 830, 600, 390]);
    expect(values('MONTHLY', 0).slice(0, 4)).toEqual([1000, 1000, 500, 100]);
  });

  it('месяц без факта остаётся разрывом и дальше накопление не продолжается', () => {
    const income = values('CUMULATIVE', 0);
    const net = values('CUMULATIVE', 2);

    expect(income).toHaveLength(12);
    expect(income.slice(4).every((point) => point === null)).toBe(true);
    expect(net.slice(4).every((point) => point === null)).toBe(true);
    expect(income).not.toContain(0);
    // Накопительный план обрыва не знает: план задан на весь год.
    expect(values('CUMULATIVE', 3).at(-1)).toBe(10800);
  });

  it('подсказка накопительного вида говорит об итоге с начала года', () => {
    const option = buildDynamicsOption(periods, 'CUMULATIVE');
    const tooltip = option.tooltip as { formatter: (params: unknown) => string };

    expect(tooltip.formatter([{ dataIndex: 2 }])).toContain('накопительно');
    // Синтетический год мелкий: 2 500 ₽ — это тысячи по канонической шкале (2.5P).
    expect(tooltip.formatter([{ dataIndex: 2 }])).toContain('тыс.\u00A0₽');
    expect(tooltip.formatter([{ dataIndex: 2 }])).not.toContain('2\u00A0500,00\u00A0₽');
  });
});

describe('динамика: переключатель вида', () => {
  it('«Накопительно» меняет график и предупреждает о разрыве', () => {
    render(<MonthlyDynamicsChart periods={periods} />);

    expect(
      screen.getByLabelText('Доходы, расходы и денежный результат по месяцам'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Накопительный факт обрывается/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('radio', { name: 'Накопительно' }));

    expect(
      screen.getByLabelText('Накопительные доходы, расходы и денежный результат по месяцам'),
    ).toBeInTheDocument();
    expect(screen.getByText(/Накопительный факт обрывается на первом месяце без данных/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('radio', { name: 'Помесячно' }));
    expect(
      screen.getByLabelText('Доходы, расходы и денежный результат по месяцам'),
    ).toBeInTheDocument();
  });
});

describe('динамика: канонический денежный формат (2.5P)', () => {
  it('ось названа рублём, а деления считаются по канонической шкале', () => {
    const option = buildDynamicsOption(periods, 'MONTHLY');
    const axis = option.yAxis as {
      name: string;
      axisLabel: { formatter: (tick: number) => string };
    };

    expect(axis.name).toBe('₽');
    expect(axis.axisLabel.formatter(780_000_000)).toBe('780,0\u00A0млн');
    expect(axis.axisLabel.formatter(7_720_000_000)).toBe('7,72\u00A0млрд');
    expect(axis.axisLabel.formatter(125_400)).toBe('125,4\u00A0тыс.');
  });

  it('подсказка считает тем же форматом, что карточки и таблицы', () => {
    const option = buildDynamicsOption(
      [{ ...periods[0], income_fact: '640265432.24', expenses_fact: '7720000000.00' }],
      'MONTHLY',
    );
    const tooltip = option.tooltip as { formatter: (params: unknown) => string };
    const text = tooltip.formatter([{ dataIndex: 0 }]);

    expect(text).toContain('640,3\u00A0млн\u00A0₽');
    expect(text).toContain('7,72\u00A0млрд\u00A0₽');
    // Сырых рублёвых строк в подсказке нет.
    expect(text).not.toContain('780\u00A0264\u00A0867,24');
  });
});
