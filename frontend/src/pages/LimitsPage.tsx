import {
  Alert,
  Button,
  Card,
  Flex,
  Grid,
  Result,
  Select,
  Skeleton,
  Spin,
  Tooltip,
  Typography,
  theme,
} from 'antd';
import { useMemo, useState } from 'react';

import { fetchPeriodCatalog } from '../api/dashboard';
import {
  fetchLimits,
  type AsOfPeriod,
  type GgeGroupFetcher,
  type LimitArticleFetcher,
  type LimitsExporter,
  type LimitsFetcher,
} from '../api/limits';
import type { ApiError } from '../api/client';
import type { LimitsMeta, LimitsReport, PeriodCatalog } from '../api/types';
import { useAccessError } from '../auth/useAccessError';
import { describeError } from '../components/dashboard/DashboardError';
import { DataActualizationBanner } from '../components/dashboard/DataActualizationBanner';
import { SectionTitle } from '../components/dashboard/SectionTitle';
import {
  GgeGroupDrawer,
  LimitArticleDrawer,
  type LimitDetailsTarget,
} from '../components/limits/LimitDetailsDrawers';
import { GgeGroupsTable, LimitArticlesTable } from '../components/limits/LimitsTables';
import {
  countStatuses,
  CLOSED_PERIOD_TITLE,
  OFFICIAL_HINT,
  OFFICIAL_TITLE,
  PRELIMINARY_HINT,
  PRELIMINARY_TITLE,
} from '../components/limits/limitValues';
import { CHART_COLORS } from '../components/charts/palette';
import { useApiResource } from '../hooks/useApiResource';
import { useLimitsExport } from '../hooks/useLimitsExport';
import { useSelectedYear } from '../hooks/useSelectedYear';
import { APP_MAX_WIDTH, BRAND } from '../theme';
import { formatDate } from '../utils/formatters';
import { dashboardYears, formatPeriod, monthPeriodOptions } from '../utils/periods';
import { NoAccessPage } from './NoAccessPage';

interface LimitsPageProps {
  fetcher?: LimitsFetcher;
  articleFetcher?: LimitArticleFetcher;
  groupFetcher?: GgeGroupFetcher;
  exporter?: LimitsExporter;
  /** Календарь периодов (`GET /api/v1/periods`): годы выбора — те же, что у Dashboard. */
  catalogLoader?: (signal: AbortSignal) => Promise<PeriodCatalog>;
}

function PageSkeleton() {
  return (
    <Flex vertical gap="middle" aria-busy="true" aria-label="Загрузка лимитов">
      <Card>
        <Skeleton active paragraph={{ rows: 2 }} />
      </Card>
      <Card>
        <Skeleton active paragraph={{ rows: 8 }} />
      </Card>
    </Flex>
  );
}

/** Ошибка загрузки лимитов: тексты и повтор — как у Dashboard, заголовок — с названием раздела. */
function LimitsError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const view = describeError(error);
  const specific = error.kind === 'network' || error.code === 'YEAR_NOT_AVAILABLE';
  const title = specific ? view.title : 'Не удалось загрузить лимиты';
  return (
    <Result
      status={view.status}
      title={title}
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

function through(period: string | null, empty: string) {
  return period ? `по ${formatPeriod(period)}` : empty;
}

/** Состояние данных года: даты загрузки и граница официального и предварительного факта. */
function LimitsMetaBar({ meta }: { meta: LimitsMeta }) {
  const { token } = theme.useToken();
  const parts = [
    meta.as_of_period
      ? `По состоянию на ${formatPeriod(meta.as_of_period)}`
      : 'По состоянию на весь год',
    meta.limits_as_of_date && `файл загрузки на ${formatDate(meta.limits_as_of_date)}`,
    meta.limits_input_version_no !== null && `версия загрузки ${meta.limits_input_version_no}`,
    meta.historical_actual_date && `исторический факт на ${formatDate(meta.historical_actual_date)}`,
  ].filter((part): part is string => typeof part === 'string');
  return (
    <Flex vertical gap={4}>
      {parts.length > 0 && (
        <Typography.Text style={{ color: token.colorTextSecondary }}>
          {parts.join(' · ')}
        </Typography.Text>
      )}
      <Flex wrap gap="small" align="baseline">
        <Tooltip title={OFFICIAL_HINT}>
          <Typography.Text strong>
            {CLOSED_PERIOD_TITLE}:{' '}
            {meta.official_actual_through
              ? formatPeriod(meta.official_actual_through)
              : 'закрытых месяцев нет'}
          </Typography.Text>
        </Tooltip>
        <Typography.Text type="secondary">·</Typography.Text>
        <Tooltip title={PRELIMINARY_HINT}>
          <Typography.Text type="secondary" italic>
            {PRELIMINARY_TITLE}: {through(meta.preliminary_actual_through, 'месяцев с фактом нет')}
          </Typography.Text>
        </Tooltip>
      </Flex>
    </Flex>
  );
}

/** Сводка статусов статей по официальному набору: только подсчёт готовых статусов backend. */
function StatusSummary({ report }: { report: LimitsReport }) {
  const counts = countStatuses(report.articles, false);
  return (
    <Typography.Text>
      По статьям ({OFFICIAL_TITLE.toLowerCase()}): превышение — {counts.exceeded}, остаток меньше
      10 % — {counts.warning}, нет данных — {counts.noData}, в лимите — {counts.within}.
    </Typography.Text>
  );
}

function NoLimitsInput({ year }: { year: number }) {
  return (
    <Alert
      type="info"
      showIcon
      title={`Лимиты за ${year} год не загружены`}
      description={
        'Для этого года нет применённой загрузки лимитов: бюджеты статей, исторический факт и ' +
        'лимиты ГГЭ не заданы. Это не ошибка и не нулевые лимиты — значения появятся после ' +
        'загрузки лимитов года администратором.'
      }
    />
  );
}

function LimitsContent({
  report,
  onOpenArticle,
  onOpenGroup,
}: {
  report: LimitsReport;
  onOpenArticle: (target: LimitDetailsTarget) => void;
  onOpenGroup: (target: LimitDetailsTarget) => void;
}) {
  const names = useMemo(
    () => new Map(report.articles.map((article) => [article.code, article.name])),
    [report.articles],
  );
  if (!report.meta.available) {
    return <NoLimitsInput year={report.meta.year} />;
  }
  return (
    <Flex vertical gap="middle">
      {/* Тот же вопрос, что на Dashboard и в «Справке»: на какую дату актуальны данные
          месяцев, чей факт здесь показан (D155). «Дата актуальности BI» ниже отвечает на
          другой вопрос — какие месяцы включены в расчёт. */}
      <DataActualizationBanner actualization={report.meta.actualization} />
      <Card size="small">
        <Flex vertical gap="small">
          <LimitsMetaBar meta={report.meta} />
          <StatusSummary report={report} />
          <Typography.Text type="secondary">
            Факт берётся из загруженных данных как есть: расхождения исходных данных этот раздел не
            исправляет. Итог по всем статьям не показывается: сумма статей не является бюджетом
            проекта.
          </Typography.Text>
        </Flex>
      </Card>
      <SectionTitle color={CHART_COLORS.expenses}>Лимиты по статьям</SectionTitle>
      <LimitArticlesTable
        articles={report.articles}
        meta={report.meta}
        onOpen={(article) => onOpenArticle({ code: article.code, name: article.name })}
      />
      <SectionTitle color={CHART_COLORS.plan}>Лимиты ГГЭ</SectionTitle>
      <Typography.Text type="secondary">
        Лимит ГГЭ — итоговый, корректировка в нём уже учтена и показана справочно. Группа считается
        только целиком: если по одной из её статей данных нет, у группы статус «нет данных».
      </Typography.Text>
      <GgeGroupsTable
        groups={report.gge_groups}
        meta={report.meta}
        articleNames={names}
        onOpen={(group) => onOpenGroup({ code: group.code, name: group.name })}
      />
    </Flex>
  );
}

/**
 * Страница лимитов и ГГЭ (фаза 2.3D). Один выбор года — один запрос `GET /api/v1/limits`; все
 * значения, статусы и проценты считает backend (D118–D123), страница их только показывает.
 * Детализация статьи или группы — отдельный запрос и только при открытии карточки.
 *
 * Годы выбора — из календаря периодов, как у Dashboard. Отсутствие загрузки лимитов года
 * (`available = false`) — бизнес-состояние, а не ошибка: таблиц с пустыми значениями нет.
 */
export function LimitsPage({
  fetcher = fetchLimits,
  articleFetcher,
  groupFetcher,
  exporter,
  catalogLoader = fetchPeriodCatalog,
}: LimitsPageProps) {
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const periods = useApiResource('periods', catalogLoader);
  const available = useMemo(
    () => (periods.data ? dashboardYears(periods.data) : null),
    [periods.data],
  );
  const { year, select, unavailableYear } = useSelectedYear(available);
  // Дата актуальности BI — параметр просмотра: она ничего не меняет в данных (2.5E).
  const [asOf, setAsOf] = useState<AsOfPeriod>(null);
  // Без года ключ `null`: загрузчик не вызывается, и `year` в нём всегда задан.
  const limits = useApiResource(year === null ? null : `limits:${year}:${asOf ?? ''}`, (signal) =>
    fetcher(year ?? 0, asOf, signal),
  );
  const access = useAccessError(periods.error ?? limits.error);
  const [article, setArticle] = useState<LimitDetailsTarget | null>(null);
  const [group, setGroup] = useState<LimitDetailsTarget | null>(null);
  // Ответ прежнего года при смене года не выдаётся за новый.
  const report = limits.data && limits.data.meta.year === year ? limits.data : null;
  const groupNames = useMemo(
    () => new Map(report?.gge_groups.map((item) => [item.code, item.name]) ?? []),
    [report],
  );
  const { exporting, download } = useLimitsExport(year, exporter, asOf);
  const exportable = report !== null && report.meta.available;
  const horizontalPadding = screens.md ? token.paddingLG : token.paddingSM;

  if (access === 'forbidden') {
    return <NoAccessPage />;
  }

  let content;
  if (access === 'session_ended') {
    content = <PageSkeleton />;
  } else if (periods.error) {
    content = <LimitsError error={periods.error} onRetry={periods.reload} />;
  } else if (periods.data && !available) {
    content = (
      <Alert
        type="info"
        showIcon
        title="Календарь периодов пуст"
        description="В системе ещё нет ни одного года: показать нечего."
      />
    );
  } else if (limits.error) {
    content = <LimitsError error={limits.error} onRetry={limits.reload} />;
  } else if (!report) {
    content = <PageSkeleton />;
  } else {
    content = (
      <Spin spinning={limits.loading} description="Обновление данных…">
        <LimitsContent report={report} onOpenArticle={setArticle} onOpenGroup={setGroup} />
      </Spin>
    );
  }

  const exportButton = (
    <Button onClick={download} loading={exporting} disabled={!exportable}>
      Экспорт
    </Button>
  );

  return (
    <>
      {year !== null && available && (
        <section
          aria-label="Параметры лимитов"
          style={{ background: BRAND.surface, borderBottom: `1px solid ${token.colorBorderSecondary}` }}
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
              Лимиты
            </Typography.Title>
            <Flex wrap gap="middle" align="center">
              <Flex align="center" gap="small">
                <label htmlFor="limits-year" style={{ color: token.colorTextSecondary }}>
                  Год
                </label>
                <Select
                  id="limits-year"
                  size="large"
                  value={year}
                  style={{ width: 110 }}
                  options={available.years.map((value) => ({ label: String(value), value }))}
                  onChange={(value: number) => {
                    // Месяц другого года бессмыслен: при смене года срез снимается.
                    setAsOf(null);
                    select(value);
                  }}
                />
              </Flex>
              <Flex align="center" gap="small">
                <label htmlFor="limits-as-of" style={{ color: token.colorTextSecondary }}>
                  Дата актуальности
                </label>
                <Select
                  id="limits-as-of"
                  size="large"
                  allowClear
                  virtual={false}
                  placeholder="весь год"
                  value={asOf ?? undefined}
                  style={{ width: 170 }}
                  options={monthPeriodOptions(year)}
                  onChange={(value: string | undefined) => setAsOf(value ?? null)}
                />
              </Flex>
              {exportable || report === null ? (
                exportButton
              ) : (
                // У выключенной кнопки нет событий мыши: подсказка вешается на обёртку.
                <Tooltip title={`Лимиты за ${year} год не загружены — выгружать нечего`}>
                  <span>{exportButton}</span>
                </Tooltip>
              )}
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
        {unavailableYear !== null && year !== null && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: token.marginMD }}
            title={`За ${unavailableYear} год данных нет — показан ${year} год`}
          />
        )}
        {content}
      </main>
      {year !== null && (
        <>
          <LimitArticleDrawer
            groupNames={groupNames}
            open={article !== null}
            target={article}
            year={year}
            asOf={asOf}
            onClose={() => setArticle(null)}
            fetcher={articleFetcher}
          />
          <GgeGroupDrawer
            open={group !== null}
            target={group}
            year={year}
            asOf={asOf}
            onClose={() => setGroup(null)}
            fetcher={groupFetcher}
          />
        </>
      )}
    </>
  );
}
