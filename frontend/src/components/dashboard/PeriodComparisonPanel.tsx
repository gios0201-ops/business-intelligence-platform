import { Card, Empty, Flex, Grid, Table, Tag, Typography, theme } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo } from 'react';

import type {
  Comparison,
  ComparisonMetric,
  DecimalString,
  Direction,
  PctReason,
  PeriodCatalog,
} from '../../api/types';
import { formatPeriodRef, type ComparisonTarget } from '../../utils/periods';
import { changeKindText, comparedToText } from './comparisonLabels';
import { ComparisonSelector } from './ComparisonSelector';
import { comparisonReasonText } from './statements';
import {
  CompactMoney,
  DirectionMark,
  hasPercent,
  PercentValue,
  PreliminaryTag,
  varianceColor,
} from './values';

export interface ComparisonRow {
  key: string;
  name: string;
  /** Итоговые строки выделяются: доходы, расходы и результат — не такие же строки, как группы. */
  total: boolean;
  current: DecimalString | null;
  previous: DecimalString | null;
  delta: DecimalString | null;
  deltaPct: DecimalString | null;
  /** Почему процента изменения нет (D59) — показывается «н/з». */
  deltaPctReason: PctReason | null;
  direction: Direction | null;
}

function rowOf(metric: ComparisonMetric, total: boolean): ComparisonRow {
  return {
    key: `${total ? 'total' : 'group'}:${metric.key}`,
    name: metric.name,
    total,
    current: metric.current,
    previous: metric.previous,
    delta: metric.delta,
    deltaPct: metric.delta_pct,
    deltaPctReason: metric.delta_pct_reason,
    direction: metric.direction,
  };
}

/** Итоги и группы одной таблицей: значения приходят готовыми, здесь только порядок строк. */
export function buildComparisonRows(comparison: Comparison): ComparisonRow[] {
  return [
    ...comparison.totals.map((metric) => rowOf(metric, true)),
    ...comparison.groups.map((metric) => rowOf(metric, false)),
  ];
}

/** Изменение одной строкой: направление, сумма и процент — главный столбец блока. */
function Change({ row }: { row: ComparisonRow }) {
  return (
    <span style={{ whiteSpace: 'nowrap', color: varianceColor(row.delta) }}>
      <DirectionMark direction={row.direction} /> <CompactMoney value={row.delta} signed />
      {hasPercent(row.deltaPct, row.deltaPctReason) && (
        <>
          {' ('}
          <PercentValue value={row.deltaPct} reason={row.deltaPctReason} signed context="comparison" />
          {')'}
        </>
      )}
    </span>
  );
}

function RowName({ row }: { row: ComparisonRow }) {
  return row.total ? <Typography.Text strong>{row.name}</Typography.Text> : <>{row.name}</>;
}

function columns(currentLabel: string, previousLabel: string): ColumnsType<ComparisonRow> {
  // Суммы компактные, точное значение — во всплывающей подсказке: иначе в половину экрана
  // не помещается главный столбец — изменение.
  return [
    {
      title: 'Показатель',
      dataIndex: 'name',
      render: (_: string, row) => <RowName row={row} />,
    },
    {
      title: currentLabel,
      dataIndex: 'current',
      align: 'right',
      render: (value: DecimalString | null) => <CompactMoney value={value} />,
    },
    {
      title: previousLabel,
      dataIndex: 'previous',
      align: 'right',
      render: (value: DecimalString | null) => <CompactMoney value={value} />,
    },
    {
      title: 'Изменение',
      dataIndex: 'delta',
      align: 'right',
      render: (_: DecimalString | null, row) => <Change row={row} />,
    },
  ];
}

function PeriodValue({ label, value }: { label: string; value: DecimalString | null }) {
  return (
    <Flex vertical style={{ flex: 1, minWidth: 0 }}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {label}
      </Typography.Text>
      <CompactMoney value={value} />
    </Flex>
  );
}

/** Узкий экран: каждая строка — «было, стало, изменение» без горизонтальной прокрутки. */
function ComparisonList({
  rows,
  currentLabel,
  previousLabel,
}: {
  rows: ComparisonRow[];
  currentLabel: string;
  previousLabel: string;
}) {
  const { token } = theme.useToken();
  return (
    <Flex vertical>
      {rows.map((row) => (
        <Flex
          key={row.key}
          vertical
          gap={2}
          data-row-key={row.key}
          style={{ padding: '8px 0', borderBottom: `1px solid ${token.colorBorderSecondary}` }}
        >
          <RowName row={row} />
          {/* Два равных столбца: подпись периода над суммой, у каждой строки одинаково. */}
          <Flex gap="small">
            <PeriodValue label={currentLabel} value={row.current} />
            <PeriodValue label={previousLabel} value={row.previous} />
          </Flex>
          <Change row={row} />
        </Flex>
      ))}
    </Flex>
  );
}

interface PeriodComparisonPanelProps {
  comparison: Comparison;
  /** Смена базы сравнения: `null` — предыдущий период. Без обработчика блок только показывает. */
  onCompare?: (target: ComparisonTarget | null) => void;
  /** Календарь периодов страницы (тот же, что у фильтра года); `null` — ещё не загружен. */
  catalog?: PeriodCatalog | null;
}

/**
 * Сравнение периодов: факт периода A с фактом базы B, плана здесь нет.
 *
 * База по умолчанию — предыдущий сопоставимый период; пользователь может выбрать любой другой
 * период того же типа прямо в блоке. Недоступность — обычное состояние (у января нет
 * предыдущего месяца, в периоде сравнения нет факта): показывается причина, а не нули.
 */
export function PeriodComparisonPanel({
  comparison,
  onCompare,
  catalog = null,
}: PeriodComparisonPanelProps) {
  const screens = Grid.useBreakpoint();
  const rows = useMemo(() => buildComparisonRows(comparison), [comparison]);
  const currentLabel = formatPeriodRef(comparison.current);
  const previousLabel = formatPeriodRef(comparison.previous);
  const tableColumns = useMemo(
    () => columns(currentLabel, previousLabel),
    [currentLabel, previousLabel],
  );
  // До первого измерения ширины `useBreakpoint` пуст: тогда показывается таблица.
  const narrow = screens.sm === false;
  const selectable = onCompare !== undefined && comparison.current.mode !== 'YTD';

  return (
    <Card title="Сравнение периодов" style={{ height: '100%' }}>
      <Flex vertical gap="small">
        {selectable && (
          <ComparisonSelector comparison={comparison} onCompare={onCompare} catalog={catalog} />
        )}
        {comparison.available && rows.length > 0 ? (
          <>
            {/* Теги в теле, а не в заголовке: в заголовке на узком экране они обрезают название. */}
            {(comparison.current.preliminary || comparison.previous?.preliminary) && (
              <Flex wrap gap="small">
                {comparison.current.preliminary && <PreliminaryTag />}
                {comparison.previous?.preliminary && (
                  <Tag color="warning">БАЗА СРАВНЕНИЯ ПРЕДВАРИТЕЛЬНАЯ</Tag>
                )}
              </Flex>
            )}
            {narrow ? (
              <ComparisonList rows={rows} currentLabel={currentLabel} previousLabel={previousLabel} />
            ) : (
              <Table<ComparisonRow>
                size="small"
                rowKey="key"
                columns={tableColumns}
                dataSource={rows}
                pagination={false}
              />
            )}
            <Typography.Text type="secondary">
              Сравнивается факт с фактом: {currentLabel} {comparedToText(comparison)} —{' '}
              {changeKindText(comparison)}. План в сравнение не входит.
            </Typography.Text>
          </>
        ) : (
          <Empty description={comparisonReasonText(comparison.reason)} />
        )}
      </Flex>
    </Card>
  );
}
