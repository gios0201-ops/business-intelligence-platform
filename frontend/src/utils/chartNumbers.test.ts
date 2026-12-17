// Modified for the Nova BI demo edition. See NOTICE.
import { describe, expect, it } from 'vitest';

import { buildDynamicsOption } from '../components/dashboard/MonthlyDynamicsChart';
import { buildStructureOption, drawableSlices } from '../components/dashboard/StructureChart';
import { buildTopExpensesOption } from '../components/dashboard/TopExpensesChart';
import { noDataMonthDashboard, ytdDashboard } from '../test/fixtures/dashboard';
import { toChartNumber } from './chartNumbers';

function seriesData(option: ReturnType<typeof buildDynamicsOption>, index: number): unknown[] {
  const series = Array.isArray(option.series) ? option.series[index] : undefined;
  return (series?.data as unknown[]) ?? [];
}

function tooltipText(option: { tooltip?: unknown }, dataIndex: number): string {
  const tooltip = option.tooltip as { formatter: (params: unknown) => string };
  return tooltip.formatter([{ dataIndex }]);
}

describe('toChartNumber', () => {
  it('строка → координата графика; null остаётся null', () => {
    expect(toChartNumber('5615321000.00')).toBe(5615321000);
    expect(toChartNumber('-20.00')).toBe(-20);
    expect(toChartNumber(null)).toBeNull();
    expect(toChartNumber('not a number')).toBeNull();
  });
});

describe('динамика по месяцам', () => {
  const option = buildDynamicsOption(ytdDashboard.dynamics.periods);

  it('NO_DATA — разрыв, а не ноль', () => {
    const income = seriesData(option, 0) as { value: number | null }[];
    const net = seriesData(option, 2) as (number | null)[];

    expect(income).toHaveLength(12);
    expect(income[0]?.value).toBe(1000);
    // Май–декабрь синтетического года — NO_DATA.
    expect(income.slice(4).every((point) => point.value === null)).toBe(true);
    expect(net.slice(4).every((point) => point === null)).toBe(true);
    expect(net).not.toContain(0);
  });

  it('открытый месяц отмечен в подписи и подсказке', () => {
    const labels = (option.xAxis as { data: string[] }).data;
    expect(labels[3]).toBe('апр*');
    expect(tooltipText(option, 3)).toContain('Предварительные данные');
    expect(tooltipText(option, 5)).toContain('Нет данных');
  });

  it('подсказка берёт значения из строк API в каноническом формате', () => {
    // 1 000 ₽ по канонической шкале — тысячи; сырой рублёвой строки в подсказке нет.
    expect(tooltipText(option, 0)).toContain('1,00 тыс. ₽' );
    expect(tooltipText(option, 0)).not.toContain('1 000,00 ₽');
  });
});

describe('Топ расходов', () => {
  it('порядок API сохраняется, первый ранг сверху через inverse', () => {
    const items = ytdDashboard.top_expenses.items;
    const option = buildTopExpensesOption(items);
    const axis = option.yAxis as { inverse: boolean; data: string[] };

    expect(axis.inverse).toBe(true);
    expect(axis.data).toEqual(items.map((item) => item.category_name));
    expect(tooltipText(option, 0)).toContain('1. Заработная плата');
    expect(tooltipText(option, 0)).toContain('Доля в расходах');
  });
});

describe('структуры', () => {
  it('рисуются только положительные суммы, подсказка — доля из API', () => {
    const slices = drawableSlices(ytdDashboard.structures.project_categories);
    const option = buildStructureOption(slices);

    expect(slices.map((slice) => slice.item.code)).toEqual(['MATERIALS', 'FUEL']);
    expect(tooltipText(option, 1)).toContain('20,00 %');
  });

  it('месяц без данных — нечего рисовать', () => {
    expect(drawableSlices(noDataMonthDashboard.structures.expenses)).toEqual([]);
  });
});
