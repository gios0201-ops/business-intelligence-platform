import { Card, Empty, Flex, Table, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo } from 'react';

import type { DecimalString, Headcount, HeadcountGroup, HeadcountPeriod } from '../../api/types';
import { formatAxisCount } from '../../utils/chartNumbers';
import { formatAverage, formatInteger, formatPercent, NO_VALUE } from '../../utils/formatters';
import { formatPeriod, formatPeriodRange, formatPeriodShort } from '../../utils/periods';
import { EChart, type ChartOption } from '../charts/EChart';
import {
  AXIS_LABEL_STYLE,
  AXIS_LINE,
  CATEGORICAL_COLORS,
  LEGEND_STYLE,
  SPLIT_LINE,
  TOOLTIP_STYLE,
} from '../charts/palette';
import { tooltipDataIndex, tooltipHtml } from '../charts/tooltip';
import { PeriodStatusTag, PreliminaryTag } from './values';

interface GroupRow {
  key: string;
  name: string;
  group: HeadcountGroup;
}

/**
 * Строки таблицы численности: только верхний уровень справочника — «Рабочий персонал» и «РСиС».
 *
 * Дочерние группы (строители, водители) остаются в базе и в ответе API: план собирается из них, а
 * факт родителя при отсутствии собственной строки считается их суммой. Пользователю эта
 * детализация не показывается, поэтому дерево здесь не строится, а значения берутся из ответа
 * как есть — frontend ничего не пересчитывает (D54).
 */
function groupRows(groups: readonly HeadcountGroup[]): GroupRow[] {
  return groups
    .filter((group) => group.parent_code === null)
    .map((group) => ({ key: group.code, name: group.name, group }));
}

const MONTH_COLUMNS: ColumnsType<GroupRow> = [
  { title: 'Группа', dataIndex: 'name', width: 200 },
  { title: 'План', align: 'right', render: (_, row) => formatInteger(row.group.plan) },
  { title: 'Факт', align: 'right', render: (_, row) => formatInteger(row.group.fact) },
  {
    title: 'Отклонение',
    align: 'right',
    render: (_, row) => formatInteger(row.group.variance_count, { signed: true }),
  },
  {
    title: 'Отклонение, %',
    align: 'right',
    render: (_, row) => formatPercent(row.group.variance_pct, { signed: true }),
  },
];

function AverageValue({ value }: { value: DecimalString | null }) {
  if (value === null) {
    return <Typography.Text type="secondary">{NO_VALUE}</Typography.Text>;
  }
  return (
    <Tooltip title={formatAverage(value, { places: 2 })}>
      <span>{formatAverage(value)}</span>
    </Tooltip>
  );
}

/**
 * Средняя фактическая численность (`average_closed_actual`): за год — по закрытым месяцам
 * (D49), за выбранный диапазон — по его месяцам с фактом (D141). Состав среднего всегда
 * назван под таблицей: читать его без месяцев нельзя.
 */
function Averages({
  headcount,
  names,
  isRange,
}: {
  headcount: Headcount;
  names: readonly HeadcountGroup[];
  isRange: boolean;
}) {
  const rows = useMemo(() => groupRows(names), [names]);
  const averages = useMemo(
    () => new Map(headcount.average_closed_actual.map((item) => [item.code, item.average])),
    [headcount.average_closed_actual],
  );
  const range = formatPeriodRange(headcount.average_periods);

  return (
    <Flex vertical gap="small">
      <Typography.Text strong>
        {isRange
          ? 'Средняя фактическая численность за выбранные месяцы'
          : 'Средняя фактическая численность по закрытым месяцам'}
      </Typography.Text>
      <Table<GroupRow>
        size="small"
        rowKey="key"
        pagination={false}
        dataSource={rows}
        columns={[
          { title: 'Группа', dataIndex: 'name' },
          {
            title: 'Среднее',
            align: 'right',
            render: (_, row) => <AverageValue value={averages.get(row.key) ?? null} />,
          },
        ]}
      />
      <Typography.Text type="secondary">
        {range
          ? `Среднее рассчитано за ${range}`
          : isRange
            ? 'В выбранных месяцах фактических данных нет'
            : 'Закрытых месяцев с фактом пока нет'}
      </Typography.Text>
    </Flex>
  );
}

/** Факт и план численности корневых групп по месяцам; разрывы — месяцы без данных. */
export function buildHeadcountOption(periods: readonly HeadcountPeriod[]): ChartOption {
  const roots = (periods[0]?.groups ?? []).filter((group) => group.parent_code === null);
  const value = (period: HeadcountPeriod, code: string, key: 'fact' | 'plan') =>
    period.groups.find((group) => group.code === code)?.[key] ?? null;

  return {
    aria: { enabled: true },
    legend: LEGEND_STYLE,
    grid: { left: 8, right: 16, top: 24, bottom: 56, containLabel: true },
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      formatter: (params: unknown) => {
        const index = tooltipDataIndex(params);
        const period = index === null ? undefined : periods[index];
        if (!period) {
          return '';
        }
        return tooltipHtml(
          `${formatPeriod(period.period)}${period.preliminary ? ' — предварительные данные' : ''}`,
          roots.flatMap((root) => [
            { label: `${root.name}, факт`, value: formatInteger(value(period, root.code, 'fact')) },
            { label: `${root.name}, план`, value: formatInteger(value(period, root.code, 'plan')) },
          ]),
        );
      },
    },
    xAxis: {
      type: 'category',
      data: periods.map((period) => formatPeriodShort(period.period)),
      axisLabel: AXIS_LABEL_STYLE,
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      axisLabel: { ...AXIS_LABEL_STYLE, formatter: formatAxisCount },
      splitLine: SPLIT_LINE,
    },
    series: roots.flatMap((root, index) => {
      const color = CATEGORICAL_COLORS[index % CATEGORICAL_COLORS.length];
      return [
        {
          type: 'line' as const,
          name: `${root.name}, факт`,
          connectNulls: false,
          symbolSize: 7,
          lineStyle: { width: 2.5, color },
          itemStyle: { color },
          data: periods.map((period) => value(period, root.code, 'fact')),
        },
        {
          type: 'line' as const,
          name: `${root.name}, план`,
          lineStyle: { type: 'dashed' as const, width: 2, color },
          itemStyle: { color },
          symbol: 'none',
          data: periods.map((period) => value(period, root.code, 'plan')),
        },
      ];
    }),
  };
}

export function HeadcountPanel({
  headcount,
  isYtd,
  isRange = false,
}: {
  headcount: Headcount;
  isYtd: boolean;
  /** Режим диапазона: среднее считается по выбранным месяцам, а не по закрытым (D141). */
  isRange?: boolean;
}) {
  const period = headcount.periods[0];
  const option = useMemo(() => buildHeadcountOption(headcount.periods), [headcount.periods]);
  const names = period?.groups ?? [];

  const extra = (
    <Flex gap="small" wrap>
      {!isYtd && headcount.requested_period_status && (
        <PeriodStatusTag status={headcount.requested_period_status} />
      )}
      {headcount.preliminary && <PreliminaryTag />}
    </Flex>
  );

  if (!period) {
    return (
      <Card title="Численность" extra={extra} style={{ height: '100%' }}>
        <Empty description="Нет данных о численности" />
      </Card>
    );
  }

  return (
    <Card title="Численность" extra={extra} style={{ height: '100%' }}>
      <Flex vertical gap="middle">
        {isYtd ? (
          <EChart option={option} height={240} ariaLabel="Численность по месяцам: факт и план" />
        ) : (
          <Table<GroupRow>
            size="small"
            rowKey="key"
            pagination={false}
            dataSource={groupRows(period.groups)}
            columns={MONTH_COLUMNS}
            scroll={{ x: 'max-content' }}
                />
        )}
        <Averages headcount={headcount} names={names} isRange={isRange} />
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          «{NO_VALUE}» — фактических данных за период нет; это не ноль.
        </Typography.Text>
      </Flex>
    </Card>
  );
}
