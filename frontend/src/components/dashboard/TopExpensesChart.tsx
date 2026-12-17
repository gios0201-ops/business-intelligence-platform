import { Empty, Typography } from 'antd';
import { useMemo } from 'react';

import type { TopExpenseItem, TopExpenses } from '../../api/types';
import { formatAxisMoney, toChartNumber } from '../../utils/chartNumbers';
import { formatCompactMoney, formatPercent } from '../../utils/formatters';
import { EChart, type ChartOption } from '../charts/EChart';
import {
  AXIS_LABEL_STYLE,
  AXIS_LINE,
  CHART_COLORS,
  SPLIT_LINE,
  TOOLTIP_STYLE,
} from '../charts/palette';
import { tooltipDataIndex, tooltipHtml } from '../charts/tooltip';
import { CompactMoney } from './values';

const BAR_HEIGHT = 28;

/**
 * Горизонтальные столбцы в порядке API. Данные не пересортировываются: первый ранг сверху
 * обеспечивает `yAxis.inverse`, а не перестановка элементов.
 */
export function buildTopExpensesOption(items: readonly TopExpenseItem[]): ChartOption {
  return {
    aria: { enabled: true },
    grid: { left: 8, right: 32, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: unknown) => {
        const index = tooltipDataIndex(params);
        const item = index === null ? undefined : items[index];
        if (!item) {
          return '';
        }
        return tooltipHtml(`${item.rank}. ${item.category_name}`, [
          { label: 'Группа', value: item.group_name },
          { label: 'Сумма', value: formatCompactMoney(item.amount) },
          { label: 'Доля в расходах', value: formatPercent(item.share_pct) },
        ]);
      },
    },
    xAxis: {
      type: 'value',
      axisLabel: { ...AXIS_LABEL_STYLE, formatter: formatAxisMoney },
      splitLine: SPLIT_LINE,
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: items.map((item) => item.category_name),
      axisLabel: { ...AXIS_LABEL_STYLE, width: 200, overflow: 'truncate' },
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        name: 'Расходы',
        barMaxWidth: 18,
        itemStyle: { color: CHART_COLORS.income, borderRadius: [0, 4, 4, 0] },
        data: items.map((item) => toChartNumber(item.amount)),
      },
    ],
  };
}

/**
 * Содержимое блока крупнейших расходов без карточки: карточку и вкладки даёт `RankingsPanel`,
 * чтобы рейтинги не превращались в четыре одинаковые карточки подряд.
 */
export function TopExpensesChart({ top }: { top: TopExpenses }) {
  const option = useMemo(() => buildTopExpensesOption(top.items), [top.items]);

  if (top.items.length === 0) {
    return (
      <Empty
        description={top.total_expenses === null ? 'Нет данных за период' : 'Нет расходов за период'}
      />
    );
  }

  return (
    <>
      <EChart
        option={option}
        height={Math.max(160, top.items.length * BAR_HEIGHT + 40)}
        ariaLabel={`Крупнейшие статьи расходов, ${top.items.length}`}
      />
      <Typography.Text type="secondary">
        Всего расходов: <CompactMoney value={top.total_expenses} />
        {top.negative_included > 0 && `. Отрицательных статей: ${top.negative_included}.`}
      </Typography.Text>
    </>
  );
}
