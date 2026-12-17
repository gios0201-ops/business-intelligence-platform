import { Card, Empty, Typography } from 'antd';
import { useMemo } from 'react';

import type { Structure, StructureItem } from '../../api/types';
import { toChartNumber } from '../../utils/chartNumbers';
import { decimalSign, formatCompactMoney, formatPercent } from '../../utils/formatters';
import { EChart, type ChartOption } from '../charts/EChart';
import { CATEGORICAL_COLORS, LEGEND_STYLE, TOOLTIP_STYLE } from '../charts/palette';
import { tooltipDataIndex, tooltipHtml } from '../charts/tooltip';
import { CompactMoney } from './values';

export interface StructureSlice {
  item: StructureItem;
  /** Координата для ECharts; подписи и подсказки берут `item`. */
  value: number;
}

/** Доли, которые можно нарисовать на круге: только положительные суммы. */
export function drawableSlices(structure: Structure): StructureSlice[] {
  return structure.items.flatMap((item) => {
    const value = decimalSign(item.amount) === 'positive' ? toChartNumber(item.amount) : null;
    return value === null ? [] : [{ item, value }];
  });
}

/** Donut по факту; доли и суммы в подсказке — строки API, доли не пересчитываются. */
export function buildStructureOption(slices: readonly StructureSlice[]): ChartOption {
  return {
    aria: { enabled: true },
    color: [...CATEGORICAL_COLORS],
    legend: { ...LEGEND_STYLE, type: 'scroll' },
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'item',
      formatter: (params: unknown) => {
        const index = tooltipDataIndex(params);
        const item = index === null ? undefined : slices[index]?.item;
        if (!item) {
          return '';
        }
        return tooltipHtml(item.name, [
          { label: 'Сумма', value: formatCompactMoney(item.amount) },
          { label: 'Доля', value: formatPercent(item.share_pct) },
        ]);
      },
    },
    series: [
      {
        type: 'pie',
        radius: ['52%', '74%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        itemStyle: { borderColor: '#FFFFFF', borderWidth: 2 },
        label: { show: false },
        data: slices.map((slice) => ({ name: slice.item.name, value: slice.value })),
      },
    ],
  };
}

interface StructureChartProps {
  title: string;
  structure: Structure;
}

export function StructureChart({ title, structure }: StructureChartProps) {
  const slices = useMemo(() => drawableSlices(structure), [structure]);
  const option = useMemo(() => buildStructureOption(slices), [slices]);
  const hidden = structure.items.length - slices.length;
  const hasNegative = structure.items.some((item) => decimalSign(item.amount) === 'negative');

  return (
    <Card title={title} style={{ height: '100%' }}>
      {structure.total === null || slices.length === 0 ? (
        // «Нет данных» — факта нет (total = null); «нет движения» — факт есть, но сумм больше нуля нет.
        <Empty
          description={structure.total === null ? 'Нет данных за период' : 'Нет движения за период'}
        />
      ) : (
        <>
          <EChart option={option} height={280} ariaLabel={`${title}: доли по факту`} />
          <Typography.Text type="secondary">
            Итого: <CompactMoney value={structure.total} />
            {hasNegative && '. Отрицательные суммы на диаграмме не показаны.'}
            {!hasNegative && hidden > 0 && `. Статьи без движения скрыты: ${hidden}.`}
          </Typography.Text>
        </>
      )}
    </Card>
  );
}
