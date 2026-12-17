import { Card, Flex, Table, Tag, Tooltip, Typography } from 'antd';
import type { TableColumnsType } from 'antd';

import type {
  GgeGroupPreview,
  LimitArticlePreview,
  LimitMappingStatus,
  LimitSection,
  LimitsPreview,
} from '../../../api/types';
import { formatInteger, formatMoney } from '../../../utils/formatters';

const SECTION_LABELS: Readonly<Record<LimitSection, string>> = {
  PERSONNEL: 'Персонал',
  TMC: 'ТМЦ',
  SUBCONTRACT: 'Субподряд',
  OTHER: 'Прочее',
};

const MAPPING_VIEW: Readonly<Record<LimitMappingStatus, { label: string; color: string }>> = {
  CONFIRMED: { label: 'подтверждено', color: 'success' },
  UNCONFIRMED: { label: 'не подтверждено', color: 'warning' },
  MISSING: { label: 'нет', color: 'error' },
};

/** Дата без времени `YYYY-MM-DD` → `ДД.ММ.ГГГГ` без перевода через часовой пояс. */
export function calendarDate(value: string | null): string {
  if (!value) {
    return '—';
  }
  const [year, month, day] = value.split('-');
  return day && month && year ? `${day}.${month}.${year}` : value;
}

function Secondary({ children }: { children: React.ReactNode }) {
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      {children}
    </Typography.Text>
  );
}

const ARTICLE_COLUMNS: TableColumnsType<LimitArticlePreview> = [
  {
    title: 'Статья',
    dataIndex: 'name',
    render: (name: string, line) => (
      <Flex vertical gap={2}>
        <span>{name}</span>
        {line.note && <Secondary>Примечание: {line.note}</Secondary>}
      </Flex>
    ),
  },
  {
    title: 'Раздел',
    dataIndex: 'section',
    render: (section: LimitSection | null) => (section ? SECTION_LABELS[section] : '—'),
  },
  {
    title: 'Бюджет',
    dataIndex: 'budget_rub',
    align: 'right',
    render: (value: string | null) => <span style={{ whiteSpace: 'nowrap' }}>{formatMoney(value)}</span>,
  },
  {
    title: 'Исторический факт',
    dataIndex: 'historical_actual_rub',
    align: 'right',
    render: (value: string | null, line) => (
      <Flex vertical gap={2} align="end">
        <span style={{ whiteSpace: 'nowrap' }}>{formatMoney(value)}</span>
        {line.historical_actual_as_of && <Secondary>на {calendarDate(line.historical_actual_as_of)}</Secondary>}
      </Flex>
    ),
  },
  {
    title: 'Группа ГГЭ',
    dataIndex: 'gge_group',
    render: (value: string | null) => value ?? <Secondary>без ГГЭ</Secondary>,
  },
  {
    title: 'Категории факта',
    dataIndex: 'mapping_status',
    render: (status: LimitMappingStatus, line) => (
      <Tooltip title={line.categories.length > 0 ? line.categories.join(', ') : undefined}>
        <Flex vertical gap={2}>
          <Tag color={MAPPING_VIEW[status].color} style={{ width: 'fit-content' }}>
            {MAPPING_VIEW[status].label}
          </Tag>
          {line.categories.length > 0 && <Secondary>{line.categories.join(', ')}</Secondary>}
        </Flex>
      </Tooltip>
    ),
  },
];

const GGE_COLUMNS: TableColumnsType<GgeGroupPreview> = [
  {
    title: 'Группа ГГЭ',
    dataIndex: 'name',
    render: (name: string, line) => (
      <Flex vertical gap={2}>
        <span>{name}</span>
        {line.members.length > 0 && <Secondary>Статьи: {line.members.join(', ')}</Secondary>}
      </Flex>
    ),
  },
  {
    title: 'Лимит ГГЭ в текущих ценах',
    dataIndex: 'limit_rub',
    align: 'right',
    render: (value: string) => <span style={{ whiteSpace: 'nowrap' }}>{formatMoney(value)}</span>,
  },
  {
    title: 'Корректировка',
    dataIndex: 'adjustment_rub',
    align: 'right',
    render: (value: string | null) => <span style={{ whiteSpace: 'nowrap' }}>{formatMoney(value)}</span>,
  },
  {
    title: 'Комментарий',
    dataIndex: 'adjustment_note',
    render: (value: string | null) => value ?? '—',
  },
];

/**
 * Предпросмотр файла лимитов: введённые значения статей и лимиты ГГЭ групп. Факт лимитов здесь
 * не считается, а сумма бюджетов — только по статьям файла, не весь бюджет проекта.
 */
export function LimitsPreviewCard({ limits, compact }: { limits: LimitsPreview; compact: boolean }) {
  const scroll = compact ? { x: 760 } : undefined;
  return (
    <Card size="small" title="Лимиты в файле" data-testid="limits-preview">
      <Flex vertical gap="middle">
        <Typography.Text>
          Дата актуальности: {calendarDate(limits.as_of_date)} · статей: {formatInteger(limits.articles_count)} ·
          групп ГГЭ: {formatInteger(limits.gge_groups_count)}
        </Typography.Text>
        <Typography.Text>
          Сумма бюджетов статей файла: <Typography.Text strong>{formatMoney(limits.budget_total_rub)}</Typography.Text>
          <br />
          <Secondary>
            Это не общий бюджет проекта: в сводку лимитов входят не все статьи бюджета. Пустой бюджет — не ноль.
          </Secondary>
        </Typography.Text>
        <Table<LimitArticlePreview>
          rowKey="code"
          size="small"
          columns={ARTICLE_COLUMNS}
          dataSource={limits.articles}
          pagination={false}
          scroll={scroll}
        />
        <Typography.Text strong>Лимиты ГГЭ</Typography.Text>
        {limits.gge_groups.length > 0 ? (
          <Table<GgeGroupPreview>
            rowKey="code"
            size="small"
            columns={GGE_COLUMNS}
            dataSource={limits.gge_groups}
            pagination={false}
            scroll={scroll}
          />
        ) : (
          <Secondary>В файле нет лимитов ГГЭ.</Secondary>
        )}
      </Flex>
    </Card>
  );
}
