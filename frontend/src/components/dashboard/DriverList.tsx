import { Empty, Flex, Grid, Table, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo } from 'react';

import type { DecimalString, DriverItem } from '../../api/types';
import { BRAND } from '../../theme';
import { formatAxisMoney, toChartNumber } from '../../utils/chartNumbers';
import { decimalSign, formatCompactMoney, formatPercent } from '../../utils/formatters';
import { EChart, type ChartOption } from '../charts/EChart';
import {
  AXIS_LABEL_STYLE,
  AXIS_LINE,
  SPLIT_LINE,
  TOOLTIP_STYLE,
} from '../charts/palette';
import { tooltipDataIndex, tooltipHtml } from '../charts/tooltip';
import { CompactMoney } from './values';

const BAR_HEIGHT = 30;
/** Больше строк на горизонтальных столбцах не читается: остальное видно в таблице. */
const CHART_LIMIT = 10;

/** Категория точнее группы, но у группового плана категорий нет — тогда остаётся группа. */
export function driverLabel(item: DriverItem): string {
  return item.category_name ?? item.group_name;
}

function barColor(value: DecimalString): string {
  return decimalSign(value) === 'negative' ? BRAND.red : BRAND.closed;
}

/**
 * На узком экране подписи статей короче, а делений оси меньше: иначе подписи наезжают друг на
 * друга, а сами столбцы сжимаются до нескольких пикселей.
 */
export function buildDriversOption(
  items: readonly DriverItem[],
  baseLabel: string,
  { narrow = false }: { narrow?: boolean } = {},
): ChartOption {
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
        return tooltipHtml(driverLabel(item), [
          { label: 'Группа', value: item.group_name },
          { label: baseLabel, value: formatCompactMoney(item.base) },
          { label: 'Факт периода', value: formatCompactMoney(item.current) },
          { label: 'Вклад', value: formatCompactMoney(item.contribution, { signed: true }) },
          { label: 'Доля', value: formatPercent(item.share_pct) },
        ]);
      },
    },
    xAxis: {
      type: 'value',
      splitNumber: narrow ? 2 : 5,
      axisLabel: { ...AXIS_LABEL_STYLE, formatter: formatAxisMoney, hideOverlap: true },
      splitLine: SPLIT_LINE,
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: items.map(driverLabel),
      axisLabel: { ...AXIS_LABEL_STYLE, width: narrow ? 130 : 200, overflow: 'truncate' },
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        name: 'Вклад',
        barMaxWidth: 18,
        data: items.map((item) => ({
          value: toChartNumber(item.contribution),
          itemStyle: { color: barColor(item.contribution), borderRadius: [0, 4, 4, 0] },
        })),
      },
    ],
  };
}

interface DriverRow {
  key: string;
  name: string;
  group: string;
  contribution: DecimalString;
  sharePct: DecimalString | null;
  item: DriverItem;
}

function buildDriverRows(items: readonly DriverItem[]): DriverRow[] {
  return items.map((item, index) => ({
    key: `${item.group_code}/${item.category_code ?? ''}#${index}`,
    name: driverLabel(item),
    group: item.group_name,
    contribution: item.contribution,
    sharePct: item.share_pct,
    item,
  }));
}

function columns(onSelect?: (item: DriverItem) => void): ColumnsType<DriverRow> {
  return [
    {
      title: 'Наименование',
      dataIndex: 'name',
      // Без этого на телефоне заголовок переносится посреди слова: «Наименова-ние».
      onHeaderCell: () => ({ style: { whiteSpace: 'nowrap' } }),
      render: (name: string, row) =>
        onSelect ? (
          <Typography.Link onClick={() => onSelect(row.item)}>{name}</Typography.Link>
        ) : (
          name
        ),
    },
    { title: 'Группа', dataIndex: 'group', responsive: ['lg'] },
    {
      title: 'Вклад',
      dataIndex: 'contribution',
      align: 'right',
      // Компактно, точная сумма — в подсказке: иначе вклад уходит за край карточки.
      render: (value: DecimalString) => (
        <span style={{ color: barColor(value) }}>
          <CompactMoney value={value} signed />
        </span>
      ),
    },
    {
      title: 'Доля',
      dataIndex: 'sharePct',
      align: 'right',
      render: (value: DecimalString | null) => (
        <span style={{ whiteSpace: 'nowrap' }}>{formatPercent(value)}</span>
      ),
    },
  ];
}

interface DriverListProps {
  items: readonly DriverItem[];
  /** Что означает `base` у строки: план периода или факт предыдущего периода. */
  baseLabel: string;
  emptyText: string;
  ariaLabel: string;
  onSelect?: (item: DriverItem) => void;
}

/**
 * Разложение вклада по строкам справочника: столбцы для порядка величин и таблица для чисел.
 * Отрицательные вклады не отбрасываются и не прячутся — они такая же часть суммы (DQ-13).
 */
export function DriverList({ items, baseLabel, emptyText, ariaLabel, onSelect }: DriverListProps) {
  const screens = Grid.useBreakpoint();
  const narrow = screens.sm === false;
  const charted = useMemo(() => items.slice(0, CHART_LIMIT), [items]);
  const option = useMemo(
    () => buildDriversOption(charted, baseLabel, { narrow }),
    [charted, baseLabel, narrow],
  );
  const rows = useMemo(() => buildDriverRows(items), [items]);

  if (items.length === 0) {
    return <Empty description={emptyText} />;
  }

  return (
    <Flex vertical gap="small">
      <EChart
        option={option}
        height={Math.max(140, charted.length * BAR_HEIGHT + 24)}
        ariaLabel={ariaLabel}
      />
      {items.length > charted.length && (
        <Typography.Text type="secondary">
          На графике — {charted.length} наибольших по модулю вклада; в таблице ниже все{' '}
          {items.length}.
        </Typography.Text>
      )}
      <Table<DriverRow>
        size="small"
        rowKey="key"
        columns={columns(onSelect)}
        dataSource={rows}
        pagination={false}
        scroll={{ y: 320 }}
      />
    </Flex>
  );
}
