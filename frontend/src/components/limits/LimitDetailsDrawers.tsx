/**
 * Детализация статьи лимита и группы ГГЭ (фаза 2.3D). Запрос уходит только при открытии карточки:
 * страница лимитов сама по себе делает один запрос сводки, без запроса на каждую строку.
 * Значения — из ответа backend как есть.
 */

import { Alert, Button, Descriptions, Drawer, Flex, Grid, Skeleton, Table, Typography } from 'antd';
import type { DescriptionsProps } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { ReactNode } from 'react';

import type { ApiError } from '../../api/client';
import {
  fetchGgeGroup,
  fetchLimitArticle,
  type AsOfPeriod,
  type GgeGroupFetcher,
  type LimitArticleFetcher,
} from '../../api/limits';
import type {
  GgeGroup,
  GgeGroupDetail,
  LimitArticle,
  LimitArticleDetail,
  LimitMappingRule,
  LimitMonth,
} from '../../api/types';
import { accessOutcome, useAccessError } from '../../auth/useAccessError';
import { useApiResource } from '../../hooks/useApiResource';
import { formatDate, formatMoney } from '../../utils/formatters';
import { formatPeriod } from '../../utils/periods';
import { NO_DATA_TEXT, PeriodStatusTag } from '../dashboard/values';
import {
  FLAG_TEXT,
  LimitStatusTag,
  Money,
  Percent,
  SECTION_TEXT,
  WarningTag,
} from './limitValues';

export interface LimitDetailsTarget {
  code: string;
  name: string;
}

// --- общее ---------------------------------------------------------------------------------------

interface MeasureRow {
  key: string;
  label: string;
  official: ReactNode;
}

/** Дата закрытия — конец последнего закрытого месяца API, а не дата просмотра. */
function closedTitle(period: string | null): string {
  if (!period) return 'Закрытых месяцев нет';
  const [year, month] = period.split('-').map(Number);
  const day = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return `Закрыто по ${formatDate(`${period}-${String(day).padStart(2, '0')}`)}`;
}

/** Только закрытый набор; preliminary-поля ответа API остаются неизменными. */
function MeasuresTable({
  rows,
  label,
  closedThrough,
}: {
  rows: MeasureRow[];
  label: string;
  closedThrough: string | null;
}) {
  const columns: ColumnsType<MeasureRow> = [
    { title: 'Показатель', dataIndex: 'label', key: 'label', width: '50%' },
    {
      title: closedTitle(closedThrough),
      dataIndex: 'official',
      key: 'official',
      align: 'center',
      width: '50%',
    },
  ];
  return (
    <Table<MeasureRow>
      size="small"
      rowKey="key"
      columns={columns}
      dataSource={rows}
      pagination={false}
      tableLayout="fixed"
      aria-label={label}
    />
  );
}

function through(period: string | null) {
  if (period) {
    return formatPeriod(period);
  }
  return <Typography.Text type="secondary">{NO_DATA_TEXT}</Typography.Text>;
}

function DetailsError({
  error,
  notFoundCode,
  notFoundTitle,
  onRetry,
}: {
  error: ApiError;
  notFoundCode: ApiError['code'];
  notFoundTitle: string;
  onRetry: () => void;
}) {
  if (accessOutcome(error) === 'forbidden') {
    return <Alert type="error" showIcon title="Нет доступа к детализации лимитов" />;
  }
  if (error.code === notFoundCode) {
    return (
      <Alert
        type="warning"
        showIcon
        title={notFoundTitle}
        description="Справочник лимитов мог измениться. Обновите страницу."
      />
    );
  }
  return (
    <Alert
      type="error"
      showIcon
      title="Не удалось загрузить детализацию"
      description="Попробуйте повторить запрос."
      action={<Button onClick={onRetry}>Повторить</Button>}
    />
  );
}

function DetailsBody({
  loading,
  error,
  notFoundCode,
  notFoundTitle,
  onRetry,
  children,
}: {
  loading: boolean;
  error: ApiError | null;
  notFoundCode: ApiError['code'];
  notFoundTitle: string;
  onRetry: () => void;
  children: ReactNode | null;
}) {
  if (error) {
    return (
      <DetailsError
        error={error}
        notFoundCode={notFoundCode}
        notFoundTitle={notFoundTitle}
        onRetry={onRetry}
      />
    );
  }
  if (loading || children === null) {
    return <Skeleton active paragraph={{ rows: 8 }} aria-label="Загрузка детализации" />;
  }
  return <>{children}</>;
}

// --- статья --------------------------------------------------------------------------------------

function articleMeasures(article: LimitArticle): MeasureRow[] {
  return [
    {
      key: 'current',
      label: 'Факт года',
      official: <Money value={article.official_current_actual_rub} />,
    },
    {
      key: 'accumulated',
      label: 'Накоплено',
      official: <Money value={article.official_accumulated_rub} />,
    },
    {
      key: 'remaining',
      label: 'Остаток',
      official: <Money value={article.official_remaining_rub} />,
    },
    {
      key: 'remaining-pct',
      label: 'Остаток, %',
      official: <Percent value={article.official_remaining_pct} />,
    },
    {
      key: 'utilization',
      label: 'Использовано',
      official: <Percent value={article.official_utilization_pct} />,
    },
    {
      key: 'exceedance',
      label: 'Превышение',
      official: <Percent value={article.official_exceedance_pct} />,
    },
    {
      key: 'status',
      label: 'Статус',
      official: (
        <Flex vertical gap={4} align="center">
          <LimitStatusTag
            status={article.official_status}
            reason={article.official_status_reason}
            exceedance={article.official_exceedance_pct}
            scope="официально"
          />
          <WarningTag warning={article.official_warning} status={article.official_status} />
        </Flex>
      ),
    },
    {
      key: 'through',
      label: 'Последний месяц факта',
      official: through(article.official_through_period),
    },
  ];
}

function articleFacts(
  article: LimitArticle,
  groupNames?: ReadonlyMap<string, string>,
): DescriptionsProps['items'] {
  const items: DescriptionsProps['items'] = [
    { key: 'section', label: 'Раздел', children: SECTION_TEXT[article.section] },
    {
      key: 'gge',
      label: 'Группа ГГЭ',
      children: article.gge_group_code
        ? groupNames?.get(article.gge_group_code) ?? 'Название группы недоступно'
        : 'не входит в группы ГГЭ',
    },
    { key: 'budget', label: 'Бюджет', children: <Money value={article.budget_rub} /> },
    {
      key: 'historical',
      label: 'Исторический факт',
      children: (
        <span>
          <Money value={article.historical_actual_rub} />
          {article.historical_actual_date && ` на ${formatDate(article.historical_actual_date)}`}
        </span>
      ),
    },
  ];
  if (article.note) {
    items.push({ key: 'note', label: 'Примечание', children: article.note });
  }
  if (article.flags.length > 0) {
    items.push({
      key: 'flags',
      label: 'Замечания к данным',
      children: article.flags.map((flag) => FLAG_TEXT[flag]).join('; '),
    });
  }
  return items;
}

const MAPPING_COLUMNS: ColumnsType<LimitMappingRule> = [
  {
    title: 'Категория факта',
    key: 'category',
    render: (_, rule) => <span>{rule.category_name}</span>,
  },
  // Доля — строка API как есть, без пересчёта в проценты.
  {
    title: 'Доля',
    dataIndex: 'share',
    key: 'share',
    align: 'right',
    render: (share: string) => share.replace('.', ','),
  },
  {
    title: 'Площадка',
    dataIndex: 'site_code',
    key: 'site',
    render: (site: string | null) => (site === null ? 'Все площадки' : 'Одна площадка'),
  },
  {
    title: 'Действует',
    key: 'valid',
    render: (_, rule) =>
      `с ${formatDate(rule.valid_from)}${rule.valid_to ? ` по ${formatDate(rule.valid_to)}` : ''}`,
  },
];

function monthScope(month: LimitMonth): string {
  if (!month.in_window) {
    return 'до даты исторического факта';
  }
  if (month.in_official) {
    return 'учтён в закрытых месяцах';
  }
  if (month.in_preliminary) {
    return 'не учтён: месяц не закрыт';
  }
  return 'не учтён: факта нет';
}

function MonthCategories({ month }: { month: LimitMonth }) {
  if (month.categories.length === 0) {
    return null;
  }
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      {month.categories
        .map((item) => `${item.category_name}: ${formatMoney(item.amount_rub)}`)
        .join('; ')}
    </Typography.Text>
  );
}

const MONTH_COLUMNS: ColumnsType<LimitMonth> = [
  {
    title: 'Месяц',
    dataIndex: 'period',
    key: 'period',
    render: (period: string) => formatPeriod(period),
  },
  {
    title: 'Статус месяца',
    key: 'status',
    render: (_, month) => <PeriodStatusTag status={month.status} />,
  },
  { title: 'Учтён', key: 'scope', render: (_, month) => monthScope(month) },
  {
    title: 'Факт месяца',
    key: 'amount',
    align: 'right',
    render: (_, month) => (
      <Flex vertical align="flex-end">
        <Money value={month.current_actual_rub} />
        <MonthCategories month={month} />
      </Flex>
    ),
  },
];

const NARROW_MONTH_COLUMNS: ColumnsType<LimitMonth> = [
  {
    title: 'Месяц',
    key: 'period',
    render: (_, month) => (
      <Flex vertical gap={2}>
        <span>{formatPeriod(month.period)}</span>
        <span>
          <PeriodStatusTag status={month.status} />
        </span>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {monthScope(month)}
        </Typography.Text>
      </Flex>
    ),
  },
  MONTH_COLUMNS[3],
];

function ArticleDetail({
  detail,
  narrow,
  groupNames,
}: {
  detail: LimitArticleDetail;
  narrow: boolean;
  groupNames?: ReadonlyMap<string, string>;
}) {
  const { article } = detail;
  return (
    <Flex vertical gap="middle">
      <Descriptions size="small" column={1} bordered items={articleFacts(article, groupNames)} />
      <MeasuresTable
        rows={articleMeasures(article)}
        label="Показатели статьи"
        closedThrough={detail.meta.official_actual_through}
      />
      <Typography.Title level={5} style={{ margin: 0 }}>
        Сопоставление с категориями факта
      </Typography.Title>
      {detail.mapping.length === 0 ? (
        <Typography.Text type="secondary">
          Подтверждённого сопоставления с категориями факта нет.
        </Typography.Text>
      ) : (
        <Table<LimitMappingRule>
          size="small"
          rowKey={(rule) => `${rule.category_code}:${rule.site_code ?? ''}:${rule.valid_from}`}
          columns={MAPPING_COLUMNS}
          dataSource={detail.mapping}
          pagination={false}
          scroll={narrow ? { x: 'max-content' } : undefined}
          aria-label="Сопоставление с категориями факта"
        />
      )}
      <Typography.Title level={5} style={{ margin: 0 }}>
        Факт по месяцам
      </Typography.Title>
      <Table<LimitMonth>
        size="small"
        rowKey="period"
        columns={narrow ? NARROW_MONTH_COLUMNS : MONTH_COLUMNS}
        dataSource={detail.months}
        pagination={false}
        aria-label="Факт по месяцам"
      />
      <Typography.Text type="secondary">
        Факт по месяцам — из загруженных данных, без исправлений. Месяцы до даты исторического факта
        уже вошли в исторический факт и повторно не учитываются.
      </Typography.Text>
    </Flex>
  );
}

interface ArticleDrawerProps {
  groupNames?: ReadonlyMap<string, string>;
  open: boolean;
  target: LimitDetailsTarget | null;
  year: number;
  /** Дата актуальности BI раздела: детализация смотрит на тот же срез, что и таблица. */
  asOf?: AsOfPeriod;
  onClose: () => void;
  fetcher?: LimitArticleFetcher;
}

export function LimitArticleDrawer({
  groupNames,
  open,
  target,
  year,
  asOf = null,
  onClose,
  fetcher = fetchLimitArticle,
}: ArticleDrawerProps) {
  const code = target?.code ?? '';
  const { data, loading, error, reload } = useApiResource(
    open && target ? `limit-article:${year}:${asOf ?? ''}:${code}` : null,
    (signal) => fetcher(code, year, asOf, signal),
  );
  useAccessError(error);
  const narrow = Grid.useBreakpoint().sm === false;
  // Ответ прежней статьи или года не показывается, пока грузится новый.
  const current = data && data.article.code === code && data.meta.year === year ? data : null;

  return (
    <Drawer
      open={open}
      onClose={onClose}
      size="large"
      title={target ? `Статья: ${target.name}` : 'Статья'}
      destroyOnHidden
    >
      <DetailsBody
        loading={loading}
        error={error}
        notFoundCode="LIMIT_ARTICLE_NOT_FOUND"
        notFoundTitle="Статья не найдена в справочнике лимитов"
        onRetry={reload}
      >
        {current && <ArticleDetail detail={current} narrow={narrow} groupNames={groupNames} />}
      </DetailsBody>
    </Drawer>
  );
}

// --- группа ГГЭ ----------------------------------------------------------------------------------

function groupMeasures(group: GgeGroup, names: ReadonlyMap<string, string>): MeasureRow[] {
  const missing = (codes: string[]) =>
    codes.length === 0 ? 'нет' : codes.map((code) => names.get(code) ?? 'Статья без названия').join(', ');
  return [
    {
      key: 'current',
      label: 'Факт года',
      official: <Money value={group.official_current_actual_rub} />,
    },
    {
      key: 'accumulated',
      label: 'Накоплено',
      official: <Money value={group.official_accumulated_rub} />,
    },
    {
      key: 'remaining',
      label: 'Остаток',
      official: <Money value={group.official_remaining_rub} />,
    },
    {
      key: 'utilization',
      label: 'Использовано',
      official: <Percent value={group.official_utilization_pct} />,
    },
    {
      key: 'exceedance',
      label: 'Превышение',
      official: <Percent value={group.official_exceedance_pct} />,
    },
    {
      key: 'status',
      label: 'Статус',
      official: (
        <LimitStatusTag
          status={group.official_status}
          reason={group.official_status_reason}
          exceedance={group.official_exceedance_pct}
          scope="официально"
        />
      ),
    },
    {
      key: 'missing',
      label: 'Статьи без данных',
      official: missing(group.official_missing_members),
    },
  ];
}

function groupFacts(group: GgeGroup): DescriptionsProps['items'] {
  const items: DescriptionsProps['items'] = [
    { key: 'limit', label: 'Лимит ГГЭ (итоговый)', children: <Money value={group.limit_rub} /> },
  ];
  if (group.adjustment_rub !== null) {
    items.push({
      key: 'adjustment',
      label: 'Корректировка (справочно)',
      children: (
        <span>
          <Money value={group.adjustment_rub} /> — уже учтена в итоговом лимите
        </span>
      ),
    });
  }
  if (group.adjustment_note) {
    items.push({
      key: 'adjustment-note',
      label: 'Комментарий к корректировке',
      children: group.adjustment_note,
    });
  }
  return items;
}

function memberColumns(closedThrough: string | null): ColumnsType<LimitArticle> {
  return [
    {
      title: 'Статья',
      key: 'name',
      width: '50%',
      render: (_, article) => <span>{article.name}</span>,
    },
    {
      title: closedTitle(closedThrough),
      key: 'official',
      align: 'center',
      width: '50%',
      render: (_, article) => (
        <Flex vertical gap={4} align="center">
          <Money value={article.official_accumulated_rub} />
          <LimitStatusTag
            status={article.official_status}
            reason={article.official_status_reason}
            exceedance={article.official_exceedance_pct}
            scope="официально"
          />
        </Flex>
      ),
    },
  ];
}

function GroupDetail({ detail }: { detail: GgeGroupDetail }) {
  const names = new Map(detail.members.map((article) => [article.code, article.name]));
  return (
    <Flex vertical gap="middle">
      <Descriptions size="small" column={1} bordered items={groupFacts(detail.group)} />
      <MeasuresTable
        rows={groupMeasures(detail.group, names)}
        label="Показатели группы ГГЭ"
        closedThrough={detail.meta.official_actual_through}
      />
      <Typography.Text type="secondary">
        Группа считается только целиком: если хотя бы по одной статье группы данных нет, у группы
        статус «{NO_DATA_TEXT}». Нулевой факт статьи — это данные, а не их отсутствие.
      </Typography.Text>
      <Typography.Title level={5} style={{ margin: 0 }}>
        Статьи группы
      </Typography.Title>
      <Table<LimitArticle>
        size="small"
        rowKey="code"
        columns={memberColumns(detail.meta.official_actual_through)}
        dataSource={detail.members}
        pagination={false}
        tableLayout="fixed"
        aria-label="Статьи группы ГГЭ"
      />
    </Flex>
  );
}

interface GroupDrawerProps {
  open: boolean;
  target: LimitDetailsTarget | null;
  year: number;
  /** Дата актуальности BI раздела: детализация смотрит на тот же срез, что и таблица. */
  asOf?: AsOfPeriod;
  onClose: () => void;
  fetcher?: GgeGroupFetcher;
}

export function GgeGroupDrawer({
  open,
  target,
  year,
  asOf = null,
  onClose,
  fetcher = fetchGgeGroup,
}: GroupDrawerProps) {
  const code = target?.code ?? '';
  const { data, loading, error, reload } = useApiResource(
    open && target ? `gge-group:${year}:${asOf ?? ''}:${code}` : null,
    (signal) => fetcher(code, year, asOf, signal),
  );
  useAccessError(error);
  const current = data && data.group.code === code && data.meta.year === year ? data : null;

  return (
    <Drawer
      open={open}
      onClose={onClose}
      size="large"
      title={target ? `Группа ГГЭ: ${target.name}` : 'Группа ГГЭ'}
      destroyOnHidden
    >
      <DetailsBody
        loading={loading}
        error={error}
        notFoundCode="GGE_GROUP_NOT_FOUND"
        notFoundTitle="Группа ГГЭ не найдена в справочнике"
        onRetry={reload}
      >
        {current && <GroupDetail detail={current} />}
      </DetailsBody>
    </Drawer>
  );
}
