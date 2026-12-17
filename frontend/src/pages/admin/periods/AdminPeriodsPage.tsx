import { Alert, App, Button, Card, Flex, Grid, Select, Table, Tooltip, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useSearchParams } from 'react-router';

import { getAdminPeriods } from '../../../api/adminPeriods';
import type { ApiError } from '../../../api/client';
import type {
  AdminPeriod,
  PeriodDatasetField,
  PeriodDatasetState,
  PeriodStatusChange,
} from '../../../api/types';
import { useAccessError } from '../../../auth/useAccessError';
import { PeriodStatusTag } from '../../../components/dashboard/values';
import { useApiResource } from '../../../hooks/useApiResource';
import { formatPeriodRange } from '../../../utils/periods';
import { NoAccessPage } from '../../NoAccessPage';
import { DATE_FORMAT } from '../imports/importView';
import { ActualizationDateDialog } from './ActualizationDateDialog';
import { OpeningBalanceCard } from './OpeningBalanceCard';
import { PeriodStatusDialog, type PeriodTarget } from './PeriodStatusDialog';
import {
  DATASET_FIELDS,
  DATASET_TITLES,
  datasetLower,
  doneMessage,
  monthName,
  PERIOD_MESSAGES,
  periodErrorMessage,
  periodTitle,
} from './periodMessages';

function parseYear(value: string | null): number | null {
  return value && /^\d{4}$/.test(value) ? Number.parseInt(value, 10) : null;
}

/** «Изменён 21.09.2026, 10:15 · admin@… Причина: …» — подсказка к статусу. */
function changeHint(state: PeriodDatasetState): string | null {
  if (state.changed_at === null) {
    return null;
  }
  const who = state.changed_by ? ` · ${state.changed_by}` : '';
  const why = state.reason ? `. Причина: ${state.reason}` : '';
  return `Изменён ${DATE_FORMAT.format(new Date(state.changed_at))}${who}${why}`;
}

/** Итог «январь–август 2026» по последнему месяцу непрерывной цепочки закрытых месяцев. */
function chainRange(through: string | null): string {
  return through === null
    ? 'закрытых месяцев подряд с января нет'
    : (formatPeriodRange([`${through.slice(0, 4)}-01`, through]) ?? through);
}

/**
 * Периоды: статусы финансового факта и численности по месяцам года, закрытие и переоткрытие,
 * а также подтверждение начального остатка года (фаза 2.2A).
 * Правила и последствия приходят от backend; после действия таблица перечитывается, а Dashboard
 * при следующем открытии запрашивает данные заново (кеша ответов во frontend нет).
 */
export function AdminPeriodsPage() {
  const { message } = App.useApp();
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const [params, setParams] = useSearchParams();
  const requestedYear = parseYear(params.get('year'));
  const resource = useApiResource(`admin-periods:${requestedYear ?? 'default'}`, (signal) =>
    getAdminPeriods(requestedYear, signal),
  );
  const [target, setTarget] = useState<PeriodTarget | null>(null);
  const [dateOpen, setDateOpen] = useState(false);
  const [actionError, setActionError] = useState<ApiError | null>(null);

  const access = useAccessError(actionError ?? resource.error);
  if (access === 'forbidden') {
    return <NoAccessPage />;
  }
  if (resource.error && !access) {
    const unknownYear = resource.error.code === 'YEAR_NOT_AVAILABLE';
    return (
      <Alert
        type="error"
        showIcon
        title={PERIOD_MESSAGES.loadFailed}
        description={periodErrorMessage(resource.error)}
        action={
          unknownYear ? (
            <Button size="small" onClick={() => setParams({}, { replace: true })}>
              Показать последний год
            </Button>
          ) : (
            <Button size="small" onClick={resource.reload}>
              Повторить
            </Button>
          )
        }
      />
    );
  }

  const data = resource.data;
  const year = data?.year ?? requestedYear;
  const yearOptions = data ? [...data.years].sort((a, b) => b - a) : [];

  function done(change: PeriodStatusChange) {
    if (target === null) {
      return;
    }
    const text = doneMessage(target.action, target.dataset, change.period, change.changed);
    if (change.changed) {
      message.success(text);
    } else {
      message.info(text);
    }
    setTarget(null);
    resource.reload();
  }

  function actionView(row: AdminPeriod, dataset: PeriodDatasetField) {
    const state = row[dataset];
    const where = `${periodTitle(row.period)}, ${datasetLower(dataset)}`;
    if (state.can_close) {
      const outOfOrder = state.close_effect !== null && !state.close_effect.enters_ytd;
      return (
        <Flex gap={6} align="center" wrap>
          <Button
            size="small"
            aria-label={`Закрыть: ${where}`}
            onClick={() => setTarget({ row, dataset, action: 'close' })}
          >
            {PERIOD_MESSAGES.close}
          </Button>
          {outOfOrder && (
            <Typography.Text type="warning" style={{ fontSize: 12 }}>
              {PERIOD_MESSAGES.outOfOrderHint}
            </Typography.Text>
          )}
        </Flex>
      );
    }
    if (state.can_reopen) {
      return (
        <Button
          size="small"
          danger
          aria-label={`Переоткрыть: ${where}`}
          onClick={() => setTarget({ row, dataset, action: 'reopen' })}
        >
          {PERIOD_MESSAGES.reopen}
        </Button>
      );
    }
    return state.status === 'NO_DATA' ? (
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {PERIOD_MESSAGES.noDataHint}
      </Typography.Text>
    ) : null;
  }

  function statusView(row: AdminPeriod, dataset: PeriodDatasetField) {
    const state = row[dataset];
    const hint = changeHint(state);
    const tag = <PeriodStatusTag status={state.status} />;
    return hint ? (
      <Tooltip title={hint}>
        <span>{tag}</span>
      </Tooltip>
    ) : (
      tag
    );
  }

  function datasetCell(row: AdminPeriod, dataset: PeriodDatasetField) {
    return (
      <Flex gap={8} align="center" wrap data-testid={`${row.period}:${dataset}`}>
        {statusView(row, dataset)}
        {actionView(row, dataset)}
      </Flex>
    );
  }

  const columns: TableColumnsType<AdminPeriod> = [
    {
      title: 'Месяц',
      key: 'month',
      width: 160,
      render: (_: unknown, row) => <Typography.Text strong>{monthName(row.month)}</Typography.Text>,
    },
    ...DATASET_FIELDS.map((dataset) => ({
      title: DATASET_TITLES[dataset],
      key: dataset,
      render: (_: unknown, row: AdminPeriod) => datasetCell(row, dataset),
    })),
  ];

  // Телефон и узкий планшет: одна колонка-карточка, без горизонтальной прокрутки страницы.
  const compactColumns: TableColumnsType<AdminPeriod> = [
    {
      title: 'Месяц',
      key: 'period',
      render: (_: unknown, row) => (
        <Flex vertical gap={6}>
          <Typography.Text strong>{monthName(row.month)}</Typography.Text>
          {DATASET_FIELDS.map((dataset) => (
            <Flex key={dataset} vertical gap={2}>
              <Typography.Text type="secondary">{DATASET_TITLES[dataset]}</Typography.Text>
              {datasetCell(row, dataset)}
            </Flex>
          ))}
        </Flex>
      ),
    },
  ];

  return (
    <Flex vertical gap="middle">
      <Flex gap="small" align="center" wrap>
        <Typography.Text>Год</Typography.Text>
        <Select<number>
          aria-label="Год"
          value={year ?? undefined}
          style={{ width: 120 }}
          loading={resource.loading && !data}
          options={yearOptions.map((value) => ({ value, label: String(value) }))}
          onChange={(value) => setParams({ year: String(value) }, { replace: true })}
        />
      </Flex>

      {data && (
        <Flex vertical gap={2}>
          <Typography.Text>
            Итог с начала года (финансовый факт): {chainRange(data.fin_fact_ytd_through)}
          </Typography.Text>
          <Typography.Text>
            Средняя фактическая численность: {chainRange(data.headcount_fact_ytd_through)}
          </Typography.Text>
          <Typography.Text type="secondary">
            Итог и средняя считаются только по закрытым месяцам подряд с января. Закрытый месяц —
            окончательные данные: загрузить в него новые данные можно только после переоткрытия.
          </Typography.Text>
        </Flex>
      )}

      {/* Дата актуализации — отметка о данных месяца: ставится здесь, без повторной загрузки. */}
      <Card size="small">
        <Flex wrap align="center" justify="space-between" gap="small">
          <Flex vertical>
            <Typography.Title level={5} style={{ margin: 0 }}>
              Дата актуализации
            </Typography.Title>
            <Typography.Text type="secondary">
              Отметить, на какую дату данные месяцев считаются актуальными. Данные и статусы
              месяцев не меняются — закрытый месяц переоткрывать не нужно.
            </Typography.Text>
          </Flex>
          <Button type="primary" size="large" disabled={!data} onClick={() => setDateOpen(true)}>
            Установить дату актуализации
          </Button>
        </Flex>
      </Card>

      {/* Начальный остаток — стартовая точка года: подтверждается здесь же, рядом с закрытием месяцев. */}
      {data && <OpeningBalanceCard year={data.year} />}

      <Card size="small" styles={{ body: { padding: 0 } }}>
        <Table<AdminPeriod>
          rowKey="period"
          size="middle"
          columns={compact ? compactColumns : columns}
          dataSource={data?.items ?? []}
          loading={resource.loading}
          pagination={false}
          locale={{ emptyText: 'Нет месяцев в календаре этого года' }}
        />
      </Card>

      <ActualizationDateDialog
        open={dateOpen}
        items={data?.items ?? []}
        onClose={() => setDateOpen(false)}
        onDone={(changed) => {
          setDateOpen(false);
          message.success(changed ? PERIOD_MESSAGES.dateSet : PERIOD_MESSAGES.dateUnchanged);
          resource.reload();
        }}
        onAccessError={(error) => {
          setDateOpen(false);
          setActionError(error);
        }}
      />

      <PeriodStatusDialog
        target={target}
        onClose={() => setTarget(null)}
        onDone={done}
        onAccessError={(error) => {
          setTarget(null);
          setActionError(error);
        }}
        onStale={resource.reload}
      />
    </Flex>
  );
}
