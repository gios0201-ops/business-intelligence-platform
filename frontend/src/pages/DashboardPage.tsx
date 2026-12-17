import { Alert, Card, Col, Flex, Grid, Row, Skeleton, Spin, theme } from 'antd';
import { useEffect, useMemo, useState, type ReactElement } from 'react';

import {
  fetchPeriodCatalog,
  type DashboardFetcher,
  type FactDetailsFetcher,
} from '../api/dashboard';
import type { LimitsFetcher } from '../api/limits';
import type { DriverItem, PeriodCatalog, PlanFact } from '../api/types';
import { useAccessError } from '../auth/useAccessError';
import { CashflowChart } from '../components/dashboard/CashflowChart';
import { DashboardError } from '../components/dashboard/DashboardError';
import { DashboardHeader } from '../components/dashboard/DashboardHeader';
import { DashboardStatus } from '../components/dashboard/DashboardStatus';
import { DataActualizationBanner } from '../components/dashboard/DataActualizationBanner';
import { DataQualityBar } from '../components/dashboard/DataQualityBar';
import { driverLabel } from '../components/dashboard/DriverList';
import {
  FactDetailsDrawer,
  type FactDetailsTarget,
} from '../components/dashboard/FactDetailsDrawer';
import { HeadcountPanel } from '../components/dashboard/HeadcountPanel';
import { InsightsPanel } from '../components/dashboard/InsightsPanel';
import { KpiCards } from '../components/dashboard/KpiCards';
import { LimitsPanel } from '../components/dashboard/LimitsPanel';
import { MonthlyDynamicsChart } from '../components/dashboard/MonthlyDynamicsChart';
import { PeriodComparisonPanel } from '../components/dashboard/PeriodComparisonPanel';
import { PlanFactTable, type PlanFactRow } from '../components/dashboard/PlanFactTable';
import { RankingsPanel } from '../components/dashboard/RankingsPanel';
import { SectionTitle } from '../components/dashboard/SectionTitle';
import { StructureChart } from '../components/dashboard/StructureChart';
import { VarianceDriversPanel } from '../components/dashboard/VarianceDriversPanel';
import { useDashboard } from '../hooks/useDashboard';
import { useApiResource } from '../hooks/useApiResource';
import { useDashboardPeriod } from '../hooks/useDashboardPeriod';
import { dashboardYears, type ComparisonTarget, withComparison } from '../utils/periods';
import type { DashboardExporter } from '../hooks/useDashboardExport';
import { CHART_COLORS } from '../components/charts/palette';
import { APP_MAX_WIDTH } from '../theme';
import { NoAccessPage } from './NoAccessPage';

/**
 * Ширина колонки панели нижней аналитики. Панели идут парами; если их нечётное число,
 * последняя занимает строку целиком — пустой половины экрана не остаётся ни при каком
 * наборе панелей.
 */
function analyticsSpan(total: number, index: number): number {
  return total % 2 === 1 && index === total - 1 ? 24 : 12;
}

function InitialSkeleton() {
  return (
    <Flex vertical gap="middle" aria-busy="true" aria-label="Загрузка данных Dashboard">
      <Row gutter={[16, 16]}>
        {[0, 1, 2, 3].map((key) => (
          <Col key={key} xs={24} sm={12} xl={6}>
            <Card size="small">
              <Skeleton active paragraph={{ rows: 3 }} />
            </Card>
          </Col>
        ))}
      </Row>
      <Card>
        <Skeleton active paragraph={{ rows: 8 }} />
      </Card>
    </Flex>
  );
}

interface DashboardPageProps {
  fetcher?: DashboardFetcher;
  detailsFetcher?: FactDetailsFetcher;
  exporter?: DashboardExporter;
  /** Сводка лимитов года — отдельный запрос и только если лимиты года загружены. */
  limitsFetcher?: LimitsFetcher;
  /** Календарь периодов (`GET /api/v1/periods`): годы фильтра и варианты базы сравнения. */
  catalogLoader?: (signal: AbortSignal) => Promise<PeriodCatalog>;
}

/**
 * Страница Dashboard. Один выбор периода и фильтра — один запрос `GET /api/v1/dashboard`; все
 * блоки получают готовые значения из ответа и только отображают их (D54). Детализация — второй
 * запрос и только по требованию: она открывается кликом по строке.
 *
 * Порядок блоков (2.5M, D159): фильтры → отметка актуальности → показатели периода →
 * структура доходов и расходов → «План и факт по статьям» → численность персонала →
 * остальная аналитика. Страница читается сверху вниз от свода к детализации: сначала чем
 * закончился период, затем из чего он сложился, и только потом построчная таблица.
 *
 * Нижняя аналитика выкладывается парами (`analyticsSpan`): сколько бы панелей ни вернул
 * backend, пустой половины экрана не остаётся.
 *
 * Годы фильтра и варианты базы сравнения — из одного календаря периодов: один запрос
 * `GET /api/v1/periods` на страницу. Dashboard запрашивается после него: год из адреса
 * проверяется по годам с данными, и расчёт за год без данных не показывается молча.
 *
 * Отказ в доступе — не ошибка загрузки: 401 завершает сессию во frontend (вход заново), 403 —
 * экран «Нет доступа» без возврата к форме входа (D68).
 */
export function DashboardPage({
  fetcher,
  detailsFetcher,
  exporter,
  limitsFetcher,
  catalogLoader = fetchPeriodCatalog,
}: DashboardPageProps) {
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const periods = useApiResource('periods', catalogLoader);
  const available = useMemo(
    () => (periods.data ? dashboardYears(periods.data) : null),
    [periods.data],
  );
  const { period, select: setPeriod, unavailableYear } = useDashboardPeriod(available);
  const { data, loading, error, reload } = useDashboard(period, fetcher);
  const access = useAccessError(periods.error ?? error);
  const [target, setTarget] = useState<FactDetailsTarget | null>(null);
  const [catalog, setCatalog] = useState<PlanFact | null>(null);

  // Фильтр сужает `plan_fact`, а списки фильтров берутся из него же: без запоминания полного
  // справочника после выбора группы в списке осталась бы одна эта группа.
  useEffect(() => {
    if (data && !data.filters?.group && !data.filters?.category) {
      setCatalog(data.plan_fact);
    }
  }, [data]);

  // Выбор базы сравнения — часть адреса: перезагрузка и ссылка сохраняют его.
  const compareWith = (target: ComparisonTarget | null) =>
    period &&
    setPeriod(
      withComparison(period, {
        compareYear: target?.year ?? null,
        compareMonth: target?.month ?? null,
        compareQuarter: target?.quarter ?? null,
      }),
    );

  const openRow = (row: PlanFactRow) =>
    setTarget({ group: row.groupCode, category: row.categoryCode, title: row.name });
  const openDriver = (item: DriverItem) =>
    setTarget({ group: item.group_code, category: item.category_code, title: driverLabel(item) });

  if (access === 'forbidden') {
    return <NoAccessPage />;
  }

  let content;
  if (access === 'session_ended') {
    content = <InitialSkeleton />;
  } else if (periods.error) {
    content = <DashboardError error={periods.error} onRetry={periods.reload} />;
  } else if (periods.data && !available) {
    content = (
      <Alert
        type="info"
        showIcon
        title="Календарь периодов пуст"
        description="В системе ещё нет ни одного года: показать нечего."
      />
    );
  } else if (error) {
    content = <DashboardError error={error} onRetry={reload} />;
  } else if (!data) {
    content = <InitialSkeleton />;
  } else {
    const isYtd = data.meta.mode === 'YTD';
    const isRange = data.meta.mode === 'RANGE';
    // «Весь год» не с чем сравнивать: сопоставимого периода у года внутри года нет (D140).
    // Пустая карточка с объяснением занимала бы место постоянно — блока просто нет.
    const comparison = isYtd ? null : data.comparison;
    // Нижняя аналитика собирается списком, а не тремя блоками подряд: панели становятся
    // парами и занимают ширину целиком. Раньше «Крупнейшие статьи и рейтинги» стояли
    // отдельным блоком ниже, и в режиме «Весь год» рядом с драйверами оставалась пустая
    // половина экрана — сравнения за год нет.
    const analytics = [
      comparison && {
        key: 'comparison',
        node: (
          <PeriodComparisonPanel
            comparison={comparison}
            onCompare={compareWith}
            catalog={periods.data}
          />
        ),
      },
      data.drivers && {
        key: 'drivers',
        node: (
          <VarianceDriversPanel
            drivers={data.drivers}
            comparison={comparison}
            onSelect={openDriver}
          />
        ),
      },
      {
        key: 'rankings',
        node: (
          <RankingsPanel
            top={data.top_expenses}
            rankings={data.rankings}
            comparison={comparison}
            onSelect={openDriver}
          />
        ),
      },
    ].filter((panel): panel is { key: string; node: ReactElement } => Boolean(panel));
    content = (
      <Spin spinning={loading} description="Обновление данных…">
        <Flex vertical gap="middle">
          <DataActualizationBanner
            actualization={data.meta.actualization}
            month={data.meta.mode === 'MONTH' ? data.meta.requested_period : null}
          />
          <DashboardStatus meta={data.meta} selected={data.selected_period} />
          {data.data_quality && <DataQualityBar quality={data.data_quality} />}
          <SectionTitle color={CHART_COLORS.plan}>Показатели периода</SectionTitle>
          <KpiCards data={data} />
          <SectionTitle color={CHART_COLORS.expenses}>Структура доходов и расходов</SectionTitle>
          <Row gutter={[16, 16]} align="stretch">
            <Col xs={24} md={12} xl={8}>
              <StructureChart title="Структура доходов" structure={data.structures.income_categories} />
            </Col>
            <Col xs={24} md={12} xl={8}>
              <StructureChart title="Структура расходов" structure={data.structures.expenses} />
            </Col>
            <Col xs={24} md={24} xl={8}>
              <StructureChart
                title="Структура проектных расходов"
                structure={data.structures.project_categories}
              />
            </Col>
          </Row>
          <SectionTitle color={CHART_COLORS.plan}>План и факт по статьям</SectionTitle>
          <PlanFactTable
            planFact={data.plan_fact}
            fullYearPlan={isYtd ? data.finance_summary.full_year_plan : null}
            onSelect={openRow}
          />
          <SectionTitle color={CHART_COLORS.balance}>Численность персонала</SectionTitle>
          <HeadcountPanel headcount={data.headcount} isYtd={isYtd} isRange={isRange} />
          <SectionTitle color={CHART_COLORS.balance}>Деньги: поток и динамика</SectionTitle>
          <Row gutter={[16, 16]} align="stretch">
            <Col xs={24} xl={10}>
              <CashflowChart data={data} />
            </Col>
            <Col xs={24} xl={14}>
              <MonthlyDynamicsChart periods={data.dynamics.periods} />
            </Col>
          </Row>
          <SectionTitle color={CHART_COLORS.net}>Отклонения и рейтинги</SectionTitle>
          <Row gutter={[16, 16]} align="stretch">
            {analytics.map((panel, index) => (
              <Col key={panel.key} xs={24} xl={analyticsSpan(analytics.length, index)}>
                {panel.node}
              </Col>
            ))}
          </Row>
          {/* Раздел шире карточки «Ключевые изменения»: в нём и уведомления, и лимиты. */}
          <SectionTitle color={CHART_COLORS.net}>Изменения периода и лимиты</SectionTitle>
          <InsightsPanel insights={data.insights ?? []} alerts={data.alerts ?? []} />
          <LimitsPanel limits={data.limits} year={data.meta.year} fetcher={limitsFetcher} />
        </Flex>
      </Spin>
    );
  }

  return (
    <>
      {period && available && (
        <DashboardHeader
          period={period}
          years={available.years}
          refreshing={loading && data !== null}
          onChange={setPeriod}
          planFact={catalog ?? data?.plan_fact ?? null}
          exporter={exporter}
        />
      )}
      <main
        style={{
          padding: screens.md ? token.paddingLG : token.paddingSM,
          maxWidth: APP_MAX_WIDTH,
          margin: '0 auto',
        }}
      >
        {unavailableYear !== null && period && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: token.marginMD }}
            title={`За ${unavailableYear} год данных нет — показан ${period.year} год`}
          />
        )}
        {content}
      </main>
      {period && (
        <FactDetailsDrawer
          open={target !== null}
          target={target}
          period={period}
          onClose={() => setTarget(null)}
          fetcher={detailsFetcher}
        />
      )}
    </>
  );
}
