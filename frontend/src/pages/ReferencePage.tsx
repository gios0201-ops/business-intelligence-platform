import { Alert, Button, Card, Flex, Grid, Result, Skeleton, Spin, Table, Typography, theme } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo, useState } from 'react';

import { fetchPeriodCatalog } from '../api/dashboard';
import type { ApiError } from '../api/client';
import { fetchReference, type ReferenceExporter, type ReferenceFetcher } from '../api/reference';
import type {
  DashboardMeta,
  DecimalString,
  PeriodCatalog,
  ReferenceResponse,
  ReferenceSection,
} from '../api/types';
import { useAccessError } from '../auth/useAccessError';
import { CHART_COLORS } from '../components/charts/palette';
import { DataActualizationBanner } from '../components/dashboard/DataActualizationBanner';
import { describeError } from '../components/dashboard/DashboardError';
import { SectionTitle } from '../components/dashboard/SectionTitle';
import { CompactMoney, PreliminaryTag } from '../components/dashboard/values';
import { PeriodPicker } from '../components/periods/PeriodPicker';
import { useApiResource } from '../hooks/useApiResource';
import { useDashboardPeriod } from '../hooks/useDashboardPeriod';
import { useReferenceExport } from '../hooks/useReferenceExport';
import { APP_MAX_WIDTH, BRAND } from '../theme';
import { formatPercent } from '../utils/formatters';
import {
  dashboardYears,
  formatPeriod,
  formatPeriodRange,
  formatQuarter,
} from '../utils/periods';
import { NoAccessPage } from './NoAccessPage';
import './ReferencePage.css';

interface ReferencePageProps {
  fetcher?: ReferenceFetcher;
  exporter?: ReferenceExporter;
  /** Календарь периодов (`GET /api/v1/periods`): годы выбора — те же, что у Dashboard. */
  catalogLoader?: (signal: AbortSignal) => Promise<PeriodCatalog>;
}

/** Строка состава: группа справочника или статья внутри неё. */
interface CompositionRow {
  key: string;
  level: 'GROUP' | 'ITEM';
  name: string;
  amount: DecimalString | null;
  share: DecimalString | null;
}

function PageSkeleton() {
  return (
    <Flex vertical gap="middle" aria-busy="true" aria-label="Загрузка справки">
      <Card>
        <Skeleton active paragraph={{ rows: 2 }} />
      </Card>
      <Card>
        <Skeleton active paragraph={{ rows: 8 }} />
      </Card>
    </Flex>
  );
}

function ReferenceError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const view = describeError(error);
  const specific = error.kind === 'network' || error.code === 'YEAR_NOT_AVAILABLE';
  return (
    <Result
      status={view.status}
      title={specific ? view.title : 'Не удалось загрузить справку'}
      subTitle={view.subTitle}
      extra={
        view.retry ? (
          <Button type="primary" onClick={onRetry}>
            Повторить
          </Button>
        ) : undefined
      }
    />
  );
}

/** Название выбранного периода словами — из метаданных ответа, а не из выбора на странице. */
export function referencePeriodTitle(meta: DashboardMeta): string {
  if (meta.mode === 'MONTH') {
    return formatPeriod(meta.requested_period);
  }
  if (meta.mode === 'QUARTER') {
    return formatQuarter(meta.quarter, meta.year);
  }
  if (meta.mode === 'RANGE') {
    return formatPeriodRange(meta.requested_periods) ?? String(meta.year);
  }
  return `весь год ${meta.year}`;
}

function rowsOf(section: ReferenceSection, showAll: boolean): CompositionRow[] {
  const rows: CompositionRow[] = [];
  for (const group of section.groups) {
    rows.push({
      key: group.code,
      level: 'GROUP',
      name: group.name,
      amount: group.amount,
      share: group.share_pct,
    });
    if (!showAll) {
      continue;
    }
    for (const item of group.items) {
      rows.push({
        key: `${group.code}:${item.code}`,
        level: 'ITEM',
        name: item.name,
        amount: item.amount,
        share: item.share_pct,
      });
    }
  }
  return rows;
}

/** Технические имена не разрываются даже на подчёркиваниях; обычные — по пробелам. */
function CompositionName({ name }: { name: string }) {
  return name.split(/(\S*_\S*)/u).map((part, index) =>
    index % 2 ? (
      <span className="bi-reference-technical-name" key={index}>{part}</span>
    ) : part,
  );
}

const COLUMNS: ColumnsType<CompositionRow> = [
  {
    title: 'Статья',
    dataIndex: 'name',
    key: 'name',
    align: 'center',
    width: 420,
    minWidth: 420,
    render: (name: string, row) =>
      row.level === 'GROUP' ? (
        <Typography.Text strong>
          <CompositionName name={name} />
        </Typography.Text>
      ) : (
        <Typography.Text className="bi-reference-item-name">
          <span aria-hidden="true" className="bi-reference-item-mark">↳</span>
          <span><CompositionName name={name} /></span>
        </Typography.Text>
      ),
  },
  {
    title: 'Сумма, ₽',
    dataIndex: 'amount',
    key: 'amount',
    align: 'center',
    width: 180,
    className: 'bi-reference-value',
    render: (amount: DecimalString | null) => (
      <span className="bi-reference-value">
        <CompactMoney value={amount} />
      </span>
    ),
  },
  {
    title: 'Доля, %',
    dataIndex: 'share',
    key: 'share',
    align: 'center',
    width: 140,
    className: 'bi-reference-value',
    render: (share: DecimalString | null) => (
      <span style={{ whiteSpace: 'nowrap' }}>{formatPercent(share)}</span>
    ),
  },
];

/**
 * Раздел справки: итог, состав и доли. Доля считается backend от итога этого раздела —
 * страница проценты не считает и не пересчитывает (D54, D144).
 */
function SectionCard({
  title,
  color,
  section,
  showAll,
}: {
  title: string;
  color: string;
  section: ReferenceSection;
  showAll: boolean;
}) {
  const rows = useMemo(() => rowsOf(section, showAll), [section, showAll]);
  return (
    <Flex vertical gap="small">
      <SectionTitle color={color}>{title}</SectionTitle>
      <Card size="small">
        <Flex align="baseline" gap="small" wrap>
          <Typography.Text type="secondary">{title} — итого:</Typography.Text>
          <Typography.Title level={4} style={{ margin: 0 }}>
            <CompactMoney value={section.total} empty="Нет данных" />
          </Typography.Title>
        </Flex>
      </Card>
      <Table<CompositionRow>
        className="bi-reference-table"
        aria-label={`${title}: состав`}
        size="small"
        rowKey="key"
        pagination={false}
        columns={COLUMNS}
        dataSource={rows}
        scroll={{ x: 740 }}
        rowClassName={(row) => `bi-reference-${row.level.toLowerCase()}`}
      />
    </Flex>
  );
}

/**
 * Страница «Справка» (2.5E). Один выбор периода — один запрос `GET /api/v1/reference`: итоги,
 * состав и доли считает backend по тем же данным, что Dashboard за тот же период (D143).
 *
 * Период выбирается как в Dashboard: месяц, квартал, произвольный диапазон месяцев или весь
 * год; выбор хранится в адресе страницы, поэтому ссылку можно передать.
 *
 * Полный состав показан сразу: статей ровно столько, сколько их в данных, ограничения
 * «топ-N» здесь нет. Кнопка «Свернуть» оставляет только группы; Excel от этого выбора не
 * зависит и всегда содержит полный состав — выгружаются данные, а не экран.
 */
export function ReferencePage({
  fetcher = fetchReference,
  exporter,
  catalogLoader = fetchPeriodCatalog,
}: ReferencePageProps) {
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const periods = useApiResource('periods', catalogLoader);
  const available = useMemo(
    () => (periods.data ? dashboardYears(periods.data) : null),
    [periods.data],
  );
  const { period, select, unavailableYear } = useDashboardPeriod(available);
  const key =
    period === null
      ? null
      : `reference:${period.year}:${period.month ?? ''}:${period.quarter ?? ''}:` +
        `${period.periodFrom ?? ''}:${period.periodTo ?? ''}`;
  const reference = useApiResource(key, (signal) =>
    fetcher(period ?? { year: 0, month: null }, signal),
  );
  const access = useAccessError(periods.error ?? reference.error);
  // Состав раскрыт сразу: страница и существует ради полного состава, а не ради итогов
  // (2.5L). Свернуть его можно кнопкой; выбор не запоминается — при следующем открытии
  // страница снова полная.
  const [showAll, setShowAll] = useState(true);
  const { exporting, download } = useReferenceExport(period, exporter);
  // Ответ прежнего года при смене года не выдаётся за новый.
  const data: ReferenceResponse | null =
    reference.data && period !== null && reference.data.meta.year === period.year
      ? reference.data
      : null;
  const horizontalPadding = screens.md ? token.paddingLG : token.paddingSM;

  if (access === 'forbidden') {
    return <NoAccessPage />;
  }

  let content;
  if (access === 'session_ended') {
    content = <PageSkeleton />;
  } else if (periods.error) {
    content = <ReferenceError error={periods.error} onRetry={periods.reload} />;
  } else if (periods.data && !available) {
    content = (
      <Alert
        type="info"
        showIcon
        title="Календарь периодов пуст"
        description="В системе ещё нет ни одного года: показать нечего."
      />
    );
  } else if (reference.error) {
    content = <ReferenceError error={reference.error} onRetry={reference.reload} />;
  } else if (!data) {
    content = <PageSkeleton />;
  } else {
    content = (
      <Spin spinning={reference.loading} description="Обновление данных…">
        <Flex vertical gap="middle">
          <DataActualizationBanner
            actualization={data.meta.actualization}
            month={data.meta.mode === 'MONTH' ? data.meta.requested_period : null}
          />
          <Card size="small">
            <Flex vertical gap="small">
              <Flex wrap gap="small" align="baseline">
                <Typography.Text strong>Период: {referencePeriodTitle(data.meta)}</Typography.Text>
                {data.meta.preliminary && <PreliminaryTag />}
              </Flex>
              <Typography.Text type="secondary">
                Доля считается от итога своего раздела: расходная статья — от итога расходов,
                доходная — от итога доходов. Пустое значение означает отсутствие данных, а не ноль.
              </Typography.Text>
            </Flex>
          </Card>
          <Flex>
            <Button
              onClick={() => setShowAll((value) => !value)}
              aria-expanded={showAll}
              aria-label={
                showAll ? 'Свернуть состав статей' : 'Показать все статьи состава'
              }
            >
              {showAll ? 'Свернуть' : 'Показать все'}
            </Button>
          </Flex>
          <SectionCard
            title="Доходы"
            color={CHART_COLORS.income}
            section={data.income}
            showAll={showAll}
          />
          <SectionCard
            title="Расходы"
            color={CHART_COLORS.expenses}
            section={data.expenses}
            showAll={showAll}
          />
        </Flex>
      </Spin>
    );
  }

  return (
    <>
      {period !== null && available && (
        <section
          aria-label="Параметры справки"
          style={{
            background: BRAND.surface,
            borderBottom: `1px solid ${token.colorBorderSecondary}`,
          }}
        >
          <Flex
            wrap
            align="center"
            justify="space-between"
            gap="middle"
            style={{
              maxWidth: APP_MAX_WIDTH,
              margin: '0 auto',
              padding: `${token.paddingSM}px ${horizontalPadding}px`,
            }}
          >
            <Typography.Title level={4} style={{ margin: 0 }}>
              Справка
            </Typography.Title>
            <Flex className="bi-reference-controls" wrap gap="middle" align="center">
              <PeriodPicker
                period={period}
                years={available.years}
                idPrefix="reference"
                onChange={(next) => select({ ...period, ...next })}
              />
              <Button
                onClick={download}
                loading={exporting}
                disabled={data === null}
                aria-label="Скачать Excel со Справкой за выбранный период"
              >
                Скачать Excel
              </Button>
            </Flex>
          </Flex>
        </section>
      )}
      <main
        style={{
          padding: screens.md ? token.paddingLG : token.paddingSM,
          maxWidth: APP_MAX_WIDTH,
          margin: '0 auto',
        }}
      >
        {unavailableYear !== null && period !== null && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: token.marginMD }}
            title={`За ${unavailableYear} год данных нет — показан ${period.year} год`}
          />
        )}
        {content}
      </main>
    </>
  );
}
