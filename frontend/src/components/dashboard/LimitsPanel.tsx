import { Alert, Button, Card, Flex, Skeleton, Tag, Typography, theme } from 'antd';
import { Link } from 'react-router';

import { fetchLimits, type LimitsFetcher } from '../../api/limits';
import type { Limits, LimitsReport } from '../../api/types';
import { ROUTES } from '../../app/returnPath';
import { useAccessError } from '../../auth/useAccessError';
import { useApiResource } from '../../hooks/useApiResource';
import { BRAND } from '../../theme';
import { buildDashboardQuery, formatPeriod } from '../../utils/periods';
import { countStatuses, OFFICIAL_HINT, OFFICIAL_TITLE } from '../limits/limitValues';
import { HINTS, InfoHint } from './InfoHint';

function limitsLink(year: number): string {
  const query = buildDashboardQuery({ year, month: null, quarter: null, group: null, category: null });
  return `${ROUTES.limits}${query}`;
}

function PanelIcon() {
  const { token } = theme.useToken();
  return (
    <span
      aria-hidden="true"
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        width: 44,
        height: 44,
        borderRadius: '50%',
        background: token.colorFillQuaternary,
        color: BRAND.open,
        fontSize: 20,
        flex: '0 0 auto',
      }}
    >
      <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2">
        <circle cx="12" cy="12" r="9" strokeLinecap="round" />
        <path d="M12 7v5l3.2 2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

function NotLoaded({ year }: { year: number }) {
  return (
    <Flex align="flex-start" gap="middle">
      <PanelIcon />
      <Flex vertical gap={4}>
        <Typography.Text strong style={{ fontSize: 16 }}>
          Лимиты за {year} год не загружены
        </Typography.Text>
        <Typography.Text type="secondary">
          Лимиты — предельные суммы расходов по статьям. Для этого года загрузка лимитов ещё не
          применена: это не ошибка и не нулевые лимиты. Контроль расходов по лимитам появится после
          загрузки лимитов года администратором.
        </Typography.Text>
      </Flex>
    </Flex>
  );
}

/** Сводка года: число статей и групп ГГЭ по статусам официального набора, без сумм. */
function Summary({ report, year }: { report: LimitsReport; year: number }) {
  const articles = countStatuses(report.articles, false);
  const groups = report.gge_groups;
  const groupsExceeded = groups.filter((group) => group.official_status === 'EXCEEDED').length;
  const groupsNoData = groups.filter((group) => group.official_status === 'NO_DATA').length;
  const through = report.meta.official_actual_through;
  return (
    <Flex vertical gap={8}>
      <Flex align="center" gap={6}>
        <Typography.Text type="secondary">
          {OFFICIAL_TITLE}:{' '}
          {through ? `закрытые месяцы по ${formatPeriod(through)}` : 'закрытых месяцев нет'}
        </Typography.Text>
        <InfoHint text={OFFICIAL_HINT} label="Что значит «официально»" />
      </Flex>
      <Flex wrap gap={8} role="list" aria-label="Статьи лимитов по статусам">
        <Tag role="listitem" color={articles.exceeded > 0 ? 'error' : 'default'}>
          Превышение: {articles.exceeded}
        </Tag>
        <Tag role="listitem" color={articles.warning > 0 ? 'warning' : 'default'}>
          Остаток меньше 10 %: {articles.warning}
        </Tag>
        <Tag role="listitem">Нет данных: {articles.noData}</Tag>
        <Tag role="listitem" color="success">
          В лимите: {articles.within}
        </Tag>
      </Flex>
      <Typography.Text type="secondary">
        Группы ГГЭ: превышение — {groupsExceeded}, нет данных — {groupsNoData} из {groups.length}.
      </Typography.Text>
      <Link to={limitsLink(year)}>Открыть лимиты {year} года</Link>
    </Flex>
  );
}

function LoadedSummary({ year, fetcher }: { year: number; fetcher: LimitsFetcher }) {
  // Панель Dashboard показывает лимиты года целиком: дата актуальности BI — параметр
  // раздела «Лимиты», и на сводку года она не распространяется.
  const { data, error, reload } = useApiResource(`limits-summary:${year}`, (signal) =>
    fetcher(year, null, signal),
  );
  useAccessError(error);
  const report = data && data.meta.year === year ? data : null;
  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        title="Не удалось загрузить сводку лимитов"
        description="Остальные данные Dashboard от этого не зависят."
        action={<Button onClick={reload}>Повторить</Button>}
      />
    );
  }
  if (!report) {
    return <Skeleton active paragraph={{ rows: 2 }} aria-label="Загрузка сводки лимитов" />;
  }
  // Загрузку года могли откатить между запросами: тогда это то же бизнес-состояние.
  if (!report.meta.available) {
    return <NotLoaded year={year} />;
  }
  return <Summary report={report} year={year} />;
}

/**
 * Блок лимитов Dashboard. Признак доступности приходит в ответе Dashboard; сама сводка — отдельный
 * запрос `GET /api/v1/limits` и только если лимиты года загружены: запрос Dashboard от неё не
 * меняется. Показываются только счётчики статусов, суммы — на странице лимитов.
 */
export function LimitsPanel({
  limits,
  year,
  fetcher = fetchLimits,
}: {
  limits: Limits;
  year: number;
  fetcher?: LimitsFetcher;
}) {
  return (
    <Card
      title={
        <Flex align="center" gap={6}>
          <span>Лимиты</span>
          <InfoHint text={HINTS.limits} label="Что такое лимиты" />
        </Flex>
      }
    >
      {limits.available ? <LoadedSummary year={year} fetcher={fetcher} /> : <NotLoaded year={year} />}
    </Card>
  );
}
