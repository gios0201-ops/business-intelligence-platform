import { Card, Flex, Grid, Segmented, Typography } from 'antd';
import { useMemo, useState } from 'react';

import type { DecimalString, DynamicsPeriod } from '../../api/types';
import { formatAxisMoney, toChartNumber } from '../../utils/chartNumbers';
import { formatCompactMoney } from '../../utils/formatters';
import { formatPeriod, formatPeriodShort } from '../../utils/periods';
import { EChart, type ChartOption } from '../charts/EChart';
import {
  AXIS_LABEL_STYLE,
  AXIS_LINE,
  CHART_COLORS,
  LEGEND_STYLE,
  SPLIT_LINE,
  TOOLTIP_STYLE,
} from '../charts/palette';
import { tooltipDataIndex, tooltipHtml } from '../charts/tooltip';

const PRELIMINARY_OPACITY = 0.45;

/** Помесячно — значения самого месяца; накопительно — итог с начала года из полей API. */
export type DynamicsView = 'MONTHLY' | 'CUMULATIVE';

export const DYNAMICS_VIEW_OPTIONS: readonly { label: string; value: DynamicsView }[] = [
  { label: 'Помесячно', value: 'MONTHLY' },
  { label: 'Накопительно', value: 'CUMULATIVE' },
];

interface Series {
  incomeFact: DecimalString | null;
  expensesFact: DecimalString | null;
  netFact: DecimalString | null;
  incomePlan: DecimalString | null;
  expensesPlan: DecimalString | null;
  netPlan: DecimalString | null;
}

/** Накопительные значения приходят с backend готовыми: frontend их не суммирует (D54). */
function valuesOf(period: DynamicsPeriod, view: DynamicsView): Series {
  if (view === 'CUMULATIVE') {
    return {
      incomeFact: period.income_fact_cumulative,
      expensesFact: period.expenses_fact_cumulative,
      netFact: period.net_cashflow_fact_cumulative,
      incomePlan: period.income_plan_cumulative,
      expensesPlan: period.expenses_plan_cumulative,
      netPlan: period.net_cashflow_plan_cumulative,
    };
  }
  return {
    incomeFact: period.income_fact,
    expensesFact: period.expenses_fact,
    netFact: period.net_cashflow_fact,
    incomePlan: period.income_plan,
    expensesPlan: period.expenses_plan,
    netPlan: period.net_cashflow_plan,
  };
}

function barPoint(period: DynamicsPeriod, value: DecimalString | null) {
  // null остаётся null: столбца нет, ноль не подставляется.
  return {
    value: toChartNumber(value),
    itemStyle: period.preliminary ? { opacity: PRELIMINARY_OPACITY } : undefined,
  };
}

function statusText(period: DynamicsPeriod): string {
  if (period.status === 'NO_DATA') {
    return 'Нет данных';
  }
  return period.preliminary ? 'Предварительные данные' : 'Закрыт';
}

function planLine(name: string, color: string, data: (number | null)[]) {
  return {
    type: 'line' as const,
    name,
    connectNulls: false,
    symbol: 'none' as const,
    lineStyle: { width: 2, color, type: 'dashed' as const },
    itemStyle: { color },
    data,
  };
}

/** Высота графика; на узком экране добавляется место под легенду в несколько строк. */
const CHART_HEIGHT = 320;
const NARROW_LEGEND_HEIGHT = 72;

/**
 * 12 месяцев: доходы и расходы столбцами, план — пунктиром, денежный результат — линией.
 *
 * На узком экране легенда переносится по строкам вместо прокрутки: при прокрутке на телефоне
 * видны два ряда из пяти, а план и денежный результат прячутся за листанием.
 */
export function buildDynamicsOption(
  periods: readonly DynamicsPeriod[],
  view: DynamicsView = 'MONTHLY',
  { narrow = false }: { narrow?: boolean } = {},
): ChartOption {
  const values = periods.map((period) => valuesOf(period, view));
  const suffix = view === 'CUMULATIVE' ? ', накопительно' : '';

  return {
    aria: { enabled: true },
    legend: narrow ? { ...LEGEND_STYLE, type: 'plain', itemGap: 10 } : LEGEND_STYLE,
    grid: {
      left: 8,
      right: 16,
      // Место под название оси: «млн ₽» стоит над верхним делением и не наезжает на него.
      top: 34,
      bottom: narrow ? 56 + NARROW_LEGEND_HEIGHT : 56,
      containLabel: true,
    },
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      formatter: (params: unknown) => {
        const index = tooltipDataIndex(params);
        const period = index === null ? undefined : periods[index];
        const series = index === null ? undefined : values[index];
        if (!period || !series) {
          return '';
        }
        return tooltipHtml(`${formatPeriod(period.period)} — ${statusText(period)}${suffix}`, [
          { label: 'Доходы, факт', value: formatCompactMoney(series.incomeFact) },
          { label: 'Доходы, план', value: formatCompactMoney(series.incomePlan) },
          { label: 'Расходы, факт', value: formatCompactMoney(series.expensesFact) },
          { label: 'Расходы, план', value: formatCompactMoney(series.expensesPlan) },
          { label: 'Результат, факт', value: formatCompactMoney(series.netFact, { signed: true }) },
          { label: 'Результат, план', value: formatCompactMoney(series.netPlan, { signed: true }) },
          ...(view === 'CUMULATIVE'
            ? []
            : [{ label: 'Остаток на конец', value: formatCompactMoney(period.closing_balance_fact) }]),
        ]);
      },
    },
    xAxis: {
      type: 'category',
      data: periods.map((period) =>
        period.preliminary ? `${formatPeriodShort(period.period)}*` : formatPeriodShort(period.period),
      ),
      axisLabel: AXIS_LABEL_STYLE,
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      // Рубль назван один раз в названии оси: деления остаются короткими числами.
      name: '₽',
      nameLocation: 'end',
      nameGap: 12,
      nameTextStyle: { ...AXIS_LABEL_STYLE, align: 'left' },
      axisLabel: { ...AXIS_LABEL_STYLE, formatter: formatAxisMoney },
      splitLine: SPLIT_LINE,
    },
    series: [
      {
        type: 'bar',
        name: 'Доходы, факт',
        barMaxWidth: 22,
        itemStyle: { color: CHART_COLORS.income, borderRadius: [3, 3, 0, 0] },
        data: periods.map((period, index) => barPoint(period, values[index].incomeFact)),
      },
      {
        type: 'bar',
        name: 'Расходы, факт',
        barMaxWidth: 22,
        itemStyle: { color: CHART_COLORS.expenses, borderRadius: [3, 3, 0, 0] },
        data: periods.map((period, index) => barPoint(period, values[index].expensesFact)),
      },
      {
        type: 'line',
        name: 'Денежный результат, факт',
        connectNulls: false,
        symbolSize: 7,
        lineStyle: { width: 2.5, color: CHART_COLORS.net },
        itemStyle: { color: CHART_COLORS.net },
        data: values.map((series) => toChartNumber(series.netFact)),
      },
      planLine(
        'Доходы, план',
        CHART_COLORS.plan,
        values.map((series) => toChartNumber(series.incomePlan)),
      ),
      planLine(
        'Расходы, план',
        CHART_COLORS.balance,
        values.map((series) => toChartNumber(series.expensesPlan)),
      ),
    ],
  };
}

export function MonthlyDynamicsChart({ periods }: { periods: readonly DynamicsPeriod[] }) {
  const [view, setView] = useState<DynamicsView>('MONTHLY');
  const narrow = Grid.useBreakpoint().sm === false;
  const option = useMemo(
    () => buildDynamicsOption(periods, view, { narrow }),
    [periods, view, narrow],
  );
  const hasPreliminary = periods.some((period) => period.preliminary);

  return (
    <Card
      title="Динамика по месяцам"
      style={{ height: '100%' }}
      extra={
        <Segmented<DynamicsView>
          size="small"
          value={view}
          options={[...DYNAMICS_VIEW_OPTIONS]}
          onChange={setView}
          aria-label="Вид динамики"
        />
      }
    >
      <Flex vertical gap="small">
        <EChart
          option={option}
          height={narrow ? CHART_HEIGHT + NARROW_LEGEND_HEIGHT : CHART_HEIGHT}
          ariaLabel={
            view === 'CUMULATIVE'
              ? 'Накопительные доходы, расходы и денежный результат по месяцам'
              : 'Доходы, расходы и денежный результат по месяцам'
          }
        />
        <Typography.Text type="secondary">
          Месяцы без данных на графике пропущены.
          {hasPreliminary && ' * — предварительные данные открытого месяца.'}
          {view === 'CUMULATIVE' &&
            ' Накопительный факт обрывается на первом месяце без данных и дальше не продолжается.'}
        </Typography.Text>
      </Flex>
    </Card>
  );
}
