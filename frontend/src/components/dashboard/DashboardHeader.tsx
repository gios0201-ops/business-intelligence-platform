import { Button, Flex, Grid, Select, Spin, Typography, theme } from 'antd';
import { useMemo } from 'react';

import type { DashboardPeriod } from '../../api/dashboard';
import type { PlanFact } from '../../api/types';
import { useDashboardExport, type DashboardExporter } from '../../hooks/useDashboardExport';
import { APP_MAX_WIDTH, BRAND } from '../../theme';
import { hasDimensionFilter } from '../../utils/periods';
import { PeriodPicker } from '../periods/PeriodPicker';
import { categoryForGroup, dimensionCatalog } from './dimensions';

interface DashboardHeaderProps {
  period: DashboardPeriod;
  /** Годы с данными — из календаря периодов backend (`dashboardYears`), а не из константы. */
  years: readonly number[];
  refreshing: boolean;
  onChange: (period: DashboardPeriod) => void;
  /** Справочник фильтров из ответа Dashboard; `null` — данные ещё не загружены. */
  planFact: PlanFact | null;
  exporter?: DashboardExporter;
}

/** Строка параметров Dashboard: раздел слева, период, фильтры и выгрузка справа. */
export function DashboardHeader({
  period,
  years,
  refreshing,
  onChange,
  planFact,
  exporter,
}: DashboardHeaderProps) {
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const horizontalPadding = screens.md ? token.paddingLG : token.paddingSM;
  const group = period.group ?? null;
  const category = period.category ?? null;
  const catalog = useMemo(() => dimensionCatalog(planFact, group), [planFact, group]);
  const { exporting, download } = useDashboardExport(period, exporter);

  const select = (next: Partial<DashboardPeriod>) => onChange({ ...period, ...next });

  return (
    <section
      aria-label="Параметры Dashboard"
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
        <Flex align="center" gap="small">
          <Typography.Title level={4} style={{ margin: 0 }}>
            Dashboard
          </Typography.Title>
          {refreshing && <Spin size="small" aria-label="Обновление данных" />}
        </Flex>
        <Flex wrap gap="middle" align="center">
          <PeriodPicker
            period={period}
            years={years}
            idPrefix="dashboard"
            onChange={select}
          />
          <Flex align="center" gap="small">
            <label htmlFor="dashboard-group" style={{ color: token.colorTextSecondary }}>
              Группа
            </label>
            <Select
              id="dashboard-group"
              size="large"
              allowClear
              placeholder="Все группы"
              value={group}
              style={{ width: 200 }}
              options={catalog.groups}
              onChange={(next: string | undefined) => {
                const nextGroup = next ?? null;
                select({
                  group: nextGroup,
                  category: categoryForGroup(catalog, nextGroup, category),
                });
              }}
            />
          </Flex>
          <Flex align="center" gap="small">
            <label htmlFor="dashboard-category" style={{ color: token.colorTextSecondary }}>
              Статья
            </label>
            <Select
              id="dashboard-category"
              size="large"
              allowClear
              placeholder="Все статьи"
              value={category}
              style={{ width: 220 }}
              options={catalog.categories}
              onChange={(next: string | undefined) => select({ category: next ?? null })}
            />
          </Flex>
          {hasDimensionFilter(period) && (
            <Button type="link" onClick={() => select({ group: null, category: null })}>
              Сбросить фильтры
            </Button>
          )}
          <Button onClick={download} loading={exporting}>
            Экспорт
          </Button>
        </Flex>
      </Flex>
    </section>
  );
}
