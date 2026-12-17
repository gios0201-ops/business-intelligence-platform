import { Flex, Popover, Table, Typography, theme } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { ReactNode } from 'react';

import type { DataQuality, DatasetState } from '../../api/types';
import { BRAND } from '../../theme';
import { formatDateTime, NO_VALUE } from '../../utils/formatters';
import { formatPeriod } from '../../utils/periods';
import { HINTS, InfoHint } from './InfoHint';

const DATASET_COLUMNS: ColumnsType<DatasetState> = [
  { title: 'Набор данных', dataIndex: 'dataset_type' },
  { title: 'Активных месяцев', dataIndex: 'active_periods', align: 'right' },
  {
    title: 'Период',
    key: 'range',
    render: (_: unknown, row) =>
      row.first_period === null
        ? NO_VALUE
        : `${formatPeriod(row.first_period)} — ${formatPeriod(row.last_period)}`,
  },
  {
    title: 'Применён',
    dataIndex: 'last_applied_at',
    render: (value: string | null) => formatDateTime(value),
  },
];

function Item({ label, children }: { label: string; children: ReactNode }) {
  const { token } = theme.useToken();
  return (
    <Flex align="center" gap={6} style={{ whiteSpace: 'nowrap' }}>
      <Typography.Text style={{ color: token.colorTextSecondary, fontSize: 13 }}>
        {label}
      </Typography.Text>
      <Typography.Text style={{ fontSize: 13 }}>{children}</Typography.Text>
    </Flex>
  );
}

/**
 * Происхождение показанных чисел одной строкой: какая версия плана активна, когда применялись
 * данные и подтверждён ли начальный остаток.
 *
 * Период, его статус и «факт закрыт по» здесь не повторяются — они в полосе статуса над этой.
 * Состав наборов данных (с техническими кодами) убран в подсказку: на экране он занимал бы
 * больше места, чем помогает.
 */
export function DataQualityBar({ quality }: { quality: DataQuality }) {
  const { token } = theme.useToken();

  return (
    <Flex
      wrap
      align="center"
      gap="small"
      aria-label="Качество данных"
      style={{
        background: BRAND.surface,
        border: `1px solid ${token.colorBorderSecondary}`,
        borderRadius: token.borderRadius,
        padding: `${token.paddingXS}px ${token.paddingSM}px`,
        columnGap: token.paddingSM,
      }}
    >
      <Item label="Версия плана:">{quality.plan_version_code ?? NO_VALUE}</Item>
      {/* Код набора (OPENING_BALANCE) — технический: он остаётся в подсказке «Наборы данных». */}
      <Item label="Последний импорт:">{formatDateTime(quality.last_applied_at)}</Item>
      {/* Подсказка — вместе с пунктом: при переносе строки иконка не уходит одна на новую. */}
      <Flex align="center" gap={6}>
        <Item label="Начальный остаток:">
          {quality.opening_balance_confirmed === null
            ? NO_VALUE
            : quality.opening_balance_confirmed
              ? 'подтверждён'
              : 'не подтверждён'}
        </Item>
        {quality.opening_balance_confirmed === false && (
          <InfoHint text={HINTS.openingBalanceUnconfirmed} label="Почему остаток не подтверждён" />
        )}
      </Flex>
      <span style={{ flex: 1 }} />
      <Popover
        trigger="click"
        title="Применённые наборы данных"
        content={
          <Table<DatasetState>
            size="small"
            rowKey="dataset_type"
            columns={DATASET_COLUMNS}
            dataSource={quality.datasets}
            pagination={false}
          />
        }
      >
        <Typography.Link style={{ fontSize: 13 }}>Наборы данных</Typography.Link>
      </Popover>
    </Flex>
  );
}
