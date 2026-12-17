import { Card, Descriptions, Empty, Flex, Tag, Tooltip } from 'antd';
import { useMemo } from 'react';

import type { CashflowPeriod, DashboardResponse } from '../../api/types';
import { formatAxisMoney, toChartNumber } from '../../utils/chartNumbers';
import { formatCompactMoney } from '../../utils/formatters';
import { formatPeriod, formatPeriodGenitive, formatPeriodShort } from '../../utils/periods';
import { EChart, type ChartOption } from '../charts/EChart';
import {
  AXIS_LABEL_STYLE,
  AXIS_LINE,
  CHART_COLORS,
  SPLIT_LINE,
  TOOLTIP_STYLE,
} from '../charts/palette';
import { tooltipDataIndex, tooltipHtml } from '../charts/tooltip';
import { HINTS, InfoHint, openingBalanceHint } from './InfoHint';
import { CompactMoney, NO_DATA_TEXT, PreliminaryTag } from './values';

/** Остаток на конец каждого месяца цепочки YTD: столбцы, подсказка — точные суммы API. */
export function buildBalanceOption(periods: readonly CashflowPeriod[]): ChartOption {
  return {
    aria: { enabled: true },
    grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      formatter: (params: unknown) => {
        const index = tooltipDataIndex(params);
        const period = index === null ? undefined : periods[index];
        if (!period) {
          return '';
        }
        return tooltipHtml(formatPeriod(period.period), [
          { label: 'Остаток на начало', value: formatCompactMoney(period.opening_balance) },
          { label: 'Доходы', value: formatCompactMoney(period.income) },
          { label: 'Расходы', value: formatCompactMoney(period.expenses) },
          { label: 'Денежный результат', value: formatCompactMoney(period.net_cashflow, { signed: true }) },
          { label: 'Остаток на конец', value: formatCompactMoney(period.closing_balance) },
        ]);
      },
    },
    xAxis: {
      type: 'category',
      data: periods.map((period) => formatPeriodShort(period.period)),
      axisLabel: AXIS_LABEL_STYLE,
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      axisLabel: { ...AXIS_LABEL_STYLE, formatter: formatAxisMoney },
      splitLine: SPLIT_LINE,
    },
    series: [
      {
        type: 'bar',
        name: 'Остаток на конец месяца',
        barMaxWidth: 36,
        itemStyle: { color: CHART_COLORS.balance, borderRadius: [4, 4, 0, 0] },
        data: periods.map((period) => toChartNumber(period.closing_balance)),
      },
    ],
  };
}

function MonthCashflow({
  period,
  openingHint,
}: {
  period: CashflowPeriod;
  openingHint: string;
}) {
  return (
    <Descriptions
      size="small"
      column={1}
      className="bi-numeric"
      items={[
        {
          key: 'opening',
          label: (
            <Flex align="center" gap={6}>
              <span>Остаток на начало</span>
              <InfoHint text={openingHint} label="Что такое начальный остаток" />
            </Flex>
          ),
          children: <CompactMoney value={period.opening_balance} />,
        },
        { key: 'income', label: 'Доходы', children: <CompactMoney value={period.income} /> },
        { key: 'expenses', label: 'Расходы', children: <CompactMoney value={period.expenses} /> },
        {
          key: 'net',
          label: 'Денежный результат',
          children: <CompactMoney value={period.net_cashflow} signed />,
        },
        { key: 'closing', label: 'Остаток на конец', children: <CompactMoney value={period.closing_balance} /> },
      ]}
    />
  );
}

export function CashflowChart({ data }: { data: DashboardResponse }) {
  const { cashflow, finance_summary: finance, meta } = data;
  const periods = cashflow.periods;
  const option = useMemo(() => buildBalanceOption(periods), [periods]);
  const openingHint = openingBalanceHint(cashflow.opening_balance_confirmed);

  // Пометки — в теле карточки, а не в заголовке: на узком экране они вытесняли название.
  const notes = (meta.preliminary || cashflow.opening_balance_confirmed === false) && (
    <Flex gap="small" wrap style={{ marginBottom: 12 }}>
      {meta.preliminary && <PreliminaryTag />}
      {cashflow.opening_balance_confirmed === false && (
        <Tooltip title={HINTS.openingBalanceUnconfirmed}>
          <Tag color="warning" style={{ cursor: 'help' }}>
            Начальный остаток требует подтверждения
          </Tag>
        </Tooltip>
      )}
    </Flex>
  );

  if (periods.length === 0) {
    return (
      <Card title="Денежный поток" style={{ height: '100%' }}>
        {notes}
        <Empty description={`${NO_DATA_TEXT} за ${formatPeriod(meta.requested_period)}`} />
      </Card>
    );
  }

  return (
    <Card title="Денежный поток" style={{ height: '100%' }}>
      {notes}
      {meta.mode === 'MONTH' ? (
        <MonthCashflow period={periods[0]} openingHint={openingHint} />
      ) : (
        <Flex vertical gap="small">
          <Descriptions
            size="small"
            column={1}
            className="bi-numeric"
            items={[
              {
                key: 'opening',
                label: (
                  <Flex align="center" gap={6}>
                    <span>Остаток на начало года</span>
                    <InfoHint text={openingHint} label="Что такое начальный остаток" />
                  </Flex>
                ),
                children: <CompactMoney value={cashflow.opening_balance} />,
              },
              {
                key: 'closing',
                label: `Остаток на конец ${formatPeriodGenitive(meta.last_closed_period)}`,
                children: <CompactMoney value={cashflow.closing_balance} />,
              },
              { key: 'income', label: 'Доходы', children: <CompactMoney value={finance.totals.income.fact} /> },
              { key: 'expenses', label: 'Расходы', children: <CompactMoney value={finance.totals.expenses.fact} /> },
              {
                key: 'net',
                label: 'Денежный результат',
                children: <CompactMoney value={finance.totals.net_cashflow.fact} signed />,
              },
            ]}
          />
          <EChart option={option} height={240} ariaLabel="Остаток денежных средств на конец месяца" />
        </Flex>
      )}
    </Card>
  );
}
