import { Button, Flex, Grid, Table, Tooltip, Typography } from 'antd';
import type { ColumnsType, ColumnType } from 'antd/es/table';
import type { ReactNode } from 'react';

import type { DecimalString, GgeGroup, LimitArticle, LimitsMeta } from '../../api/types';
import { formatDate } from '../../utils/formatters';
import { formatPeriod } from '../../utils/periods';
import './LimitsTables.css';
import {
  LimitStatusTag,
  CLOSED_PERIOD_TITLE,
  Money,
  OFFICIAL_HINT,
  OFFICIAL_TITLE,
  Percent,
  PRELIMINARY_HINT,
  PRELIMINARY_TITLE,
  WarningTag,
} from './limitValues';

const OFFICIAL_SCOPE = 'официально';
const PRELIMINARY_SCOPE = 'предварительно';
// Доступные названия кнопок детализации: у статьи и группы ГГЭ названия бывают одинаковыми
// («Материалы», «Оборудование», «ПИР»), и одна подпись «Подробнее» их не различала бы.
const ARTICLE_DETAILS = 'Подробнее о статье';
const GROUP_DETAILS = 'Подробнее о группе ГГЭ';
// Закреплённая колонка antd получает z-index по числу колонок (у таблицы статей — 16) и при
// прокрутке страницы перекрывала липкую шапку приложения (z-index 10). Собственный контекст
// наложения таблицы держит эти z-index внутри неё.
const TABLE_STYLE = { isolation: 'isolate' } as const;

/** Выравнивание шапки независимо от выравнивания значений в теле таблицы. */
function centeredHeaders<T>(columns: ColumnsType<T>): ColumnsType<T> {
  return columns.map((column) => ({
    ...column,
    onHeaderCell: () => ({ style: { textAlign: 'center', verticalAlign: 'middle' } }),
    ...('children' in column ? { children: centeredHeaders(column.children) } : {}),
  }));
}

function Secondary({ children }: { children: ReactNode }) {
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      {children}
    </Typography.Text>
  );
}

function GroupTitle({ preliminary, through }: { preliminary: boolean; through: string | null }) {
  const title = preliminary ? PRELIMINARY_TITLE : OFFICIAL_TITLE;
  const scope = preliminary ? 'закрытые и открытые месяцы' : 'закрытые месяцы';
  return (
    <Tooltip title={preliminary ? PRELIMINARY_HINT : OFFICIAL_HINT}>
      <span>
        {title} · {scope}
        {through ? ` по ${formatPeriod(through)}` : ''}
      </span>
    </Tooltip>
  );
}

/** Значение предварительного набора: приглушено и не спутать с официальным. */
function Preliminary({ children }: { children: ReactNode }) {
  return <span style={{ opacity: 0.8, fontStyle: 'italic' }}>{children}</span>;
}

function DetailsButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <Button type="link" size="small" onClick={onClick} aria-label={label}>
      Подробнее
    </Button>
  );
}

function StatusStack({
  status,
  reason,
  exceedance,
  warning,
  scope,
}: {
  status: LimitArticle['official_status'];
  reason: LimitArticle['official_status_reason'];
  exceedance: string | null;
  warning: boolean | null;
  scope: string;
}) {
  return (
    <Flex vertical gap={4} align="center">
      <LimitStatusTag status={status} reason={reason} exceedance={exceedance} scope={scope} />
      <WarningTag warning={warning} status={status} />
    </Flex>
  );
}

// --- колонки значений ---------------------------------------------------------------------------

type Value<T> = (row: T) => DecimalString | null;

function moneyColumn<T>(title: string, key: string, value: Value<T>): ColumnType<T> {
  return {
    title,
    key,
    align: 'right',
    className: 'bi-limits-number',
    width: 140,
    render: (_, row) => <Money value={value(row)} />,
  };
}

function percentColumn<T>(title: string, key: string, value: Value<T>): ColumnType<T> {
  return {
    title,
    key,
    align: 'right',
    className: 'bi-limits-number',
    width: 130,
    render: (_, row) => <Percent value={value(row)} />,
  };
}

function detailsColumn<T extends { name: string }>(
  prefix: string,
  onOpen: (row: T) => void,
): ColumnType<T> {
  return {
    title: '',
    key: 'open',
    align: 'center',
    width: 100,
    render: (_, row) => <DetailsButton label={`${prefix}: ${row.name}`} onClick={() => onOpen(row)} />,
  };
}

/** Строка значений для телефона: подпись набора и значения — чтобы не спутать наборы. */
function ScopeLine({
  preliminary,
  accumulated,
  utilization,
  remaining,
}: {
  preliminary: boolean;
  accumulated: string | null;
  utilization: string | null;
  remaining: string | null;
}) {
  const body = (
    <Flex vertical gap={4}>
      <Typography.Text strong={!preliminary} type={preliminary ? 'secondary' : undefined}>
        {preliminary ? PRELIMINARY_TITLE : CLOSED_PERIOD_TITLE}:
      </Typography.Text>
      <span className="bi-limits-mobile-value">
        накопительно <Money value={accumulated} />
      </span>
      <span className="bi-limits-mobile-value">
        использовано <Percent value={utilization} />
      </span>
      <span className="bi-limits-mobile-value">
        остаток <Money value={remaining} />
      </span>
    </Flex>
  );
  return preliminary ? <Preliminary>{body}</Preliminary> : body;
}

// --- статьи ---------------------------------------------------------------------------------------

function articleTitle(article: LimitArticle) {
  return <Typography.Text strong>{article.name}</Typography.Text>;
}

function articleColumns(
  meta: LimitsMeta,
  onOpen: (article: LimitArticle) => void,
): ColumnsType<LimitArticle> {
  return [
    {
      title: 'Статья',
      key: 'article',
      fixed: 'left',
      width: 220,
      render: (_, row) => articleTitle(row),
    },
    moneyColumn('Бюджет', 'budget', (row) => row.budget_rub),
    {
      title: meta.historical_actual_date
        ? `Факт на ${formatDate(meta.historical_actual_date)}`
        : 'Факт',
      key: 'historical',
      align: 'right',
      className: 'bi-limits-number',
      width: 140,
      render: (_, row) => <Money value={row.historical_actual_rub} />,
    },
    {
      title: <GroupTitle preliminary={false} through={meta.official_actual_through} />,
      key: 'official',
      children: [
        moneyColumn('Факт года', 'o-current', (row) => row.official_current_actual_rub),
        moneyColumn('Накопительно', 'o-accumulated', (row) => row.official_accumulated_rub),
        {
          title: 'Остаток',
          key: 'o-remaining',
          width: 120,
          align: 'right',
          className: 'bi-limits-number',
          render: (_, row) => (
            <Flex vertical gap={4} align="flex-end">
              <Money value={row.official_remaining_rub} />
              <Secondary>
                <Percent value={row.official_remaining_pct} />
              </Secondary>
            </Flex>
          ),
        },
        percentColumn('Использовано лимита', 'o-utilization', (row) => row.official_utilization_pct),
        percentColumn('Превышение', 'o-exceedance', (row) => row.official_exceedance_pct),
        {
          title: 'Статус',
          key: 'o-status',
          width: 190,
          align: 'center',
          render: (_, row) => (
            <StatusStack
              status={row.official_status}
              reason={row.official_status_reason}
              exceedance={row.official_exceedance_pct}
              warning={row.official_warning}
              scope={OFFICIAL_SCOPE}
            />
          ),
        },
      ],
    },
    detailsColumn(ARTICLE_DETAILS, onOpen),
  ];
}

function narrowArticleColumns(onOpen: (article: LimitArticle) => void): ColumnsType<LimitArticle> {
  return [
    {
      title: 'Статья',
      key: 'article',
      render: (_, row) => (
        <Flex vertical gap={6}>
          {articleTitle(row)}
          <span className="bi-limits-mobile-value">
            Бюджет: <Money value={row.budget_rub} />
          </span>
          <ScopeLine
            preliminary={false}
            accumulated={row.official_accumulated_rub}
            utilization={row.official_utilization_pct}
            remaining={row.official_remaining_rub}
          />
          <StatusStack
            status={row.official_status}
            reason={row.official_status_reason}
            exceedance={row.official_exceedance_pct}
            warning={row.official_warning}
            scope={OFFICIAL_SCOPE}
          />
          <DetailsButton label={`${ARTICLE_DETAILS}: ${row.name}`} onClick={() => onOpen(row)} />
        </Flex>
      ),
    },
  ];
}

/** Таблица статей: все строки ответа, без итоговой строки (сумма статей — не бюджет проекта). */
export function LimitArticlesTable({
  articles,
  meta,
  onOpen,
}: {
  articles: LimitArticle[];
  meta: LimitsMeta;
  onOpen: (article: LimitArticle) => void;
}) {
  // До первого измерения ширины `useBreakpoint` пуст: тогда показывается полная таблица.
  const narrow = Grid.useBreakpoint().sm === false;
  return (
    <Table<LimitArticle>
      size="small"
      className={narrow ? 'bi-limits-table' : 'bi-limits-table bi-limits-table-wide'}
      rowKey="code"
      bordered={!narrow}
      columns={centeredHeaders(narrow ? narrowArticleColumns(onOpen) : articleColumns(meta, onOpen))}
      dataSource={articles}
      pagination={false}
      scroll={narrow ? undefined : { x: 1450 }}
      aria-label="Лимиты по статьям"
      style={TABLE_STYLE}
    />
  );
}

// --- группы ГГЭ -------------------------------------------------------------------------------------

type Names = ReadonlyMap<string, string>;

function MissingMembers({ codes, names }: { codes: string[]; names: Names }) {
  if (codes.length === 0) {
    return null;
  }
  const list = codes.map((code) => names.get(code) ?? 'Статья без названия').join(', ');
  return <Secondary>Нет данных по статьям: {list}</Secondary>;
}

function GroupStatus({
  group,
  preliminary,
  names,
}: {
  group: GgeGroup;
  preliminary: boolean;
  names: Names;
}) {
  return (
    <Flex vertical gap={4} align="center">
      <LimitStatusTag
        status={preliminary ? group.preliminary_status : group.official_status}
        reason={preliminary ? group.preliminary_status_reason : group.official_status_reason}
        exceedance={preliminary ? group.preliminary_exceedance_pct : group.official_exceedance_pct}
        scope={preliminary ? PRELIMINARY_SCOPE : OFFICIAL_SCOPE}
      />
      <MissingMembers
        codes={preliminary ? group.preliminary_missing_members : group.official_missing_members}
        names={names}
      />
    </Flex>
  );
}

function limitCell(group: GgeGroup) {
  return (
    <Flex vertical gap={4} align="flex-end">
      <Money value={group.limit_rub} />
      {group.adjustment_rub !== null && (
        <Tooltip title={group.adjustment_note ?? undefined}>
          <span>
            <Secondary>
              корректировка <Money value={group.adjustment_rub} /> — уже в лимите
            </Secondary>
          </span>
        </Tooltip>
      )}
    </Flex>
  );
}

function groupTitle(group: GgeGroup) {
  return <Typography.Text strong>{group.name}</Typography.Text>;
}

function groupColumns(
  meta: LimitsMeta,
  names: Names,
  onOpen: (group: GgeGroup) => void,
): ColumnsType<GgeGroup> {
  return [
    {
      title: 'Группа ГГЭ',
      key: 'group',
      fixed: 'left',
      width: 260,
      render: (_, row) => groupTitle(row),
    },
    {
      title: 'Лимит ГГЭ (итоговый)',
      key: 'limit',
      width: 180,
      align: 'right',
      className: 'bi-limits-number',
      render: (_, row) => limitCell(row),
    },
    {
      title: <GroupTitle preliminary={false} through={meta.official_actual_through} />,
      key: 'official',
      children: [
        moneyColumn('Накопительно', 'o-accumulated', (row) => row.official_accumulated_rub),
        moneyColumn('Остаток', 'o-remaining', (row) => row.official_remaining_rub),
        percentColumn('Использовано лимита', 'o-utilization', (row) => row.official_utilization_pct),
        percentColumn('Превышение', 'o-exceedance', (row) => row.official_exceedance_pct),
        {
          title: 'Статус',
          key: 'o-status',
          width: 190,
          align: 'center',
          render: (_, row) => <GroupStatus group={row} preliminary={false} names={names} />,
        },
      ],
    },
    detailsColumn(GROUP_DETAILS, onOpen),
  ];
}

function narrowGroupColumns(names: Names, onOpen: (group: GgeGroup) => void): ColumnsType<GgeGroup> {
  return [
    {
      title: 'Группа ГГЭ',
      key: 'group',
      render: (_, row) => (
        <Flex vertical gap={6}>
          {groupTitle(row)}
          <span className="bi-limits-mobile-value">
            Лимит ГГЭ: <Money value={row.limit_rub} />
          </span>
          <ScopeLine
            preliminary={false}
            accumulated={row.official_accumulated_rub}
            utilization={row.official_utilization_pct}
            remaining={row.official_remaining_rub}
          />
          <GroupStatus group={row} preliminary={false} names={names} />
          <DetailsButton label={`${GROUP_DETAILS}: ${row.name}`} onClick={() => onOpen(row)} />
        </Flex>
      ),
    },
  ];
}

/** Таблица групп ГГЭ: значения backend, состав групп не восстанавливается из статей. */
export function GgeGroupsTable({
  groups,
  meta,
  articleNames,
  onOpen,
}: {
  groups: GgeGroup[];
  meta: LimitsMeta;
  /** Код статьи → название для предупреждений о неполных данных. */
  articleNames: Names;
  onOpen: (group: GgeGroup) => void;
}) {
  const narrow = Grid.useBreakpoint().sm === false;
  return (
    <Table<GgeGroup>
      size="small"
      className={narrow ? 'bi-limits-table' : 'bi-limits-table bi-limits-table-wide'}
      rowKey="code"
      bordered={!narrow}
      columns={
        centeredHeaders(
          narrow ? narrowGroupColumns(articleNames, onOpen) : groupColumns(meta, articleNames, onOpen),
        )
      }
      dataSource={groups}
      pagination={false}
      scroll={narrow ? undefined : { x: 1270 }}
      aria-label="Лимиты ГГЭ"
      style={TABLE_STYLE}
    />
  );
}
