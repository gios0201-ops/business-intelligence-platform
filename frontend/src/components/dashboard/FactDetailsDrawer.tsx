import { Alert, Button, Drawer, Flex, Grid, Skeleton, Table, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useCallback, useEffect, useState } from 'react';

import { ApiError, isAbortError } from '../../api/client';
import {
  fetchFinanceDetails,
  type DashboardPeriod,
  type FactDetailsFetcher,
} from '../../api/dashboard';
import type { FactDetailRow, FactDetailsResponse } from '../../api/types';
import { formatDate, formatMoney, NO_VALUE } from '../../utils/formatters';
import { formatPeriodRef } from '../../utils/periods';

/** Размер страницы по умолчанию совпадает с `limit` backend; фактический берётся из ответа. */
const PAGE_SIZE = 50;

export interface FactDetailsTarget {
  /** Код группы и категории фильтра; `null` — без сужения по этому измерению. */
  group: string | null;
  category: string | null;
  title: string;
}

/** Ключ строки — её место в общей выдаче: собственного идентификатора у строки факта нет. */
interface KeyedRow extends FactDetailRow {
  key: string;
}

function keyedRows(details: FactDetailsResponse | null): KeyedRow[] {
  return (details?.rows ?? []).map((row, index) => ({ ...row, key: String((details?.offset ?? 0) + index) }));
}

function OptionalText({ value }: { value: string | null }) {
  return value ?? <Typography.Text type="secondary">{NO_VALUE}</Typography.Text>;
}

const AMOUNT_COLUMN: ColumnsType<KeyedRow>[number] = {
  title: 'Сумма',
  dataIndex: 'amount',
  align: 'right',
  render: (value: string) => <span style={{ whiteSpace: 'nowrap' }}>{formatMoney(value)}</span>,
};

const COLUMNS: ColumnsType<KeyedRow> = [
  {
    title: 'Дата',
    dataIndex: 'operation_date',
    width: 120,
    render: (value: string) => formatDate(value),
  },
  { title: 'Категория', dataIndex: 'category_name' },
  AMOUNT_COLUMN,
  {
    title: 'Площадка',
    dataIndex: 'site_name',
    render: (value: string | null) => <OptionalText value={value} />,
  },
  { title: 'Группа', dataIndex: 'group_name' },
  {
    title: 'Источник',
    dataIndex: 'source_ref',
    render: (value: string | null) => <OptionalText value={value} />,
  },
  {
    title: 'Описание',
    dataIndex: 'description',
    render: (value: string | null) => <OptionalText value={value} />,
  },
];

/**
 * Телефон: семь столбцов не помещаются, а сумма уезжала за край. Остаются категория и сумма;
 * группа, площадка, источник и описание — второй строкой под категорией. Дата не нужна: в
 * источнике это всегда первое число месяца, а месяц назван над таблицей.
 */
const NARROW_COLUMNS: ColumnsType<KeyedRow> = [
  {
    title: 'Категория',
    dataIndex: 'category_name',
    render: (value: string, row) => (
      <Flex vertical>
        <span>{value}</span>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {[row.group_name, row.site_name, row.source_ref, row.description]
            .filter((part): part is string => part !== null && part !== '')
            .map((part, index) => (
              <span key={index}>
                {index > 0 && ' · '}
                <span>{part}</span>
              </span>
            ))}
        </Typography.Text>
      </Flex>
    ),
  },
  AMOUNT_COLUMN,
];

interface FactDetailsDrawerProps {
  open: boolean;
  target: FactDetailsTarget | null;
  period: DashboardPeriod;
  onClose: () => void;
  fetcher?: FactDetailsFetcher;
}

/**
 * Строки факта, из которых сложился показатель.
 *
 * Глубже строки факта детализации не существует: в источнике дата операции всегда первое число
 * месяца, поэтому «по дням» здесь не показывается и не обещается.
 */
export function FactDetailsDrawer({
  open,
  target,
  period,
  onClose,
  fetcher = fetchFinanceDetails,
}: FactDetailsDrawerProps) {
  const [details, setDetails] = useState<FactDetailsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);

  const group = target?.group ?? null;
  const category = target?.category ?? null;
  const { year, month } = period;
  const quarter = period.quarter ?? null;

  // Новая статья — снова первая страница: смещение прежней выборки к ней не относится.
  useEffect(() => {
    setPage(1);
  }, [group, category, year, month, quarter]);

  useEffect(() => {
    if (!open || !target) {
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetcher(
      {
        year,
        month,
        quarter,
        group,
        category,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      },
      controller.signal,
    )
      .then((response) => {
        if (controller.signal.aborted) {
          return;
        }
        setDetails(response);
        setLoading(false);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted || isAbortError(reason)) {
          return;
        }
        setDetails(null);
        setError(reason instanceof ApiError ? reason : new ApiError('network'));
        setLoading(false);
      });
    return () => controller.abort();
    // `target` участвует только как признак «есть что грузить»: запрос описывают его коды.
  }, [open, target, fetcher, year, month, quarter, group, category, page, attempt]);

  const retry = useCallback(() => setAttempt((value) => value + 1), []);
  // До первого измерения ширины `useBreakpoint` пуст: тогда показывается полная таблица.
  const narrow = Grid.useBreakpoint().sm === false;

  return (
    <Drawer
      open={open}
      onClose={onClose}
      size="large"
      title={target ? `Детализация: ${target.title}` : 'Детализация'}
      destroyOnHidden
    >
      <Flex vertical gap="middle">
        {details && (
          <Typography.Text type="secondary">
            Период: {formatPeriodRef(details.selected_period)} · строк всего: {details.total_rows}
          </Typography.Text>
        )}
        {error && (
          <Alert
            type="error"
            showIcon
            title="Не удалось загрузить детализацию"
            description="Попробуйте повторить запрос."
            action={<Button onClick={retry}>Повторить</Button>}
          />
        )}
        {loading && !details ? (
          <Skeleton active paragraph={{ rows: 6 }} />
        ) : (
          <Table<KeyedRow>
            size="small"
            rowKey="key"
            loading={loading}
            columns={narrow ? NARROW_COLUMNS : COLUMNS}
            dataSource={keyedRows(details)}
            scroll={narrow ? undefined : { x: 'max-content' }}
            pagination={{
              current: page,
              pageSize: details?.limit ?? PAGE_SIZE,
              total: details?.total_rows ?? 0,
              showSizeChanger: false,
              onChange: setPage,
            }}
          />
        )}
        <Typography.Text type="secondary">
          Детализация ограничена строкой факта: в источнике дата операции — первое число месяца,
          поэтому аналитики по дням в системе нет. Площадка известна только по строкам факта; в
          плане её нет.
        </Typography.Text>
      </Flex>
    </Drawer>
  );
}
