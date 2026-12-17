import { Card, Col, Flex, Row, Tag, Tooltip, Typography, theme } from 'antd';
import type { ReactNode } from 'react';

import type {
  ComparisonMetric,
  DashboardResponse,
  DecimalString,
  FinanceGroup,
  MetricValues,
  PeriodRef,
  Ytd,
} from '../../api/types';
import { CHART_COLORS } from '../charts/palette';
import { BRAND } from '../../theme';
import { formatPercent, NO_VALUE } from '../../utils/formatters';
import {
  formatComparedTo,
  formatPeriodGenitive,
  formatPeriodRange,
  formatPeriodRef,
} from '../../utils/periods';
import { HINTS, InfoHint, openingBalanceHint } from './InfoHint';
import {
  CompactMoney,
  DirectionMark,
  hasPercent,
  NO_DATA_TEXT,
  NOT_MEANINGFUL_TEXT,
  PercentValue,
  varianceColor,
} from './values';

function DetailLine({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Flex justify="space-between" align="baseline" gap="small">
      <Typography.Text type="secondary" style={{ fontSize: 13 }}>
        {label}
      </Typography.Text>
      <span className="bi-numeric" style={{ fontSize: 14, textAlign: 'right' }}>
        {children}
      </span>
    </Flex>
  );
}

const KPI_VALUE_SIZE = 30;
const KPI_VALUE_LINE = 1.15;

/**
 * Главное значение карточки: крупная сумма или явное «Нет данных».
 *
 * Слот одной высоты в обоих случаях — иначе карточка без данных «подпрыгивала» бы
 * относительно соседних в том же ряду, и ряд снова читался бы как разные компоненты.
 */
function KpiValue({ value, size = KPI_VALUE_SIZE }: { value: DecimalString | null; size?: number }) {
  return (
    <div
      data-testid="kpi-value"
      style={{ minHeight: size * KPI_VALUE_LINE, display: 'flex', alignItems: 'center' }}
    >
      {value === null ? (
        <Typography.Text type="secondary" style={{ fontSize: size * 0.6 }}>
          {NO_DATA_TEXT}
        </Typography.Text>
      ) : (
        <span
          className="bi-numeric"
          style={{ fontSize: size, fontWeight: 600, lineHeight: KPI_VALUE_LINE, color: BRAND.ink }}
        >
          <CompactMoney value={value} />
        </span>
      )}
    </div>
  );
}

/**
 * Карточка показателя периода. Все три показателя — доходы, расходы и остаток —
 * собираются одной и той же карточкой: одинаковая рамка, акцент сверху, структура заголовка
 * и отступы тела. Разное у них только содержимое вторичных строк.
 *
 * Карточка растягивается на высоту ряда (`height: 100%` работает, потому что ряд выровнен
 * по `stretch`): иначе соседние карточки заканчивались бы на разной высоте и читались бы
 * как разные компоненты.
 */
function KpiCard({
  title,
  hint,
  accent,
  children,
}: {
  title: string;
  hint?: string;
  accent?: string;
  children: ReactNode;
}) {
  return (
    <Card
      size="small"
      title={
        // Заголовок одной структуры у всех карточек: подсказка занимает своё место, а её
        // отсутствие не меняет высоту и выравнивание строки.
        <Flex align="center" gap={6} style={{ minHeight: 24 }}>
          <span>{title}</span>
          {hint !== undefined && <InfoHint text={hint} label={`Что такое «${title}»`} />}
        </Flex>
      }
      style={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        borderTop: accent ? `3px solid ${accent}` : undefined,
      }}
      styles={{
        body: { paddingTop: 12, flex: 1, display: 'flex', flexDirection: 'column' },
      }}
    >
      {children}
    </Card>
  );
}

/**
 * Тело карточки показателя: крупное значение, под ним — вторичные строки за одной чертой.
 * Порядок и отбивка одинаковы у всех карточек, поэтому глаз читает их как один ряд, а не
 * как три разных блока. `extra` — блок, который есть не у каждого показателя (итог года,
 * пометка о неподтверждённом остатке).
 */
function KpiBody({
  value,
  lines,
  extra,
}: {
  value: DecimalString | null;
  lines?: ReactNode;
  extra?: ReactNode;
}) {
  const { token } = theme.useToken();
  return (
    <Flex vertical gap={12} style={{ flex: 1 }}>
      <KpiValue value={value} />
      {lines && (
        <Flex
          vertical
          gap={4}
          style={{ borderTop: `1px solid ${token.colorBorderSecondary}`, paddingTop: 8 }}
        >
          {lines}
        </Flex>
      )}
      {extra}
    </Flex>
  );
}

/**
 * Изменение к предыдущему сопоставимому периоду. Строка появляется только если backend
 * посчитал сравнение: «нет предыдущего периода» — это отсутствие строки, а не ноль.
 */
function ChangeLine({ change, label }: { change: ComparisonMetric | undefined; label: string }) {
  if (!change || change.delta === null) {
    return null;
  }
  return (
    <DetailLine label={label}>
      <span style={{ color: varianceColor(change.delta) }}>
        <DirectionMark direction={change.direction} />{' '}
        <CompactMoney value={change.delta} signed />
        {hasPercent(change.delta_pct, change.delta_pct_reason) && (
          <>
            {' ('}
            <PercentValue
              value={change.delta_pct}
              reason={change.delta_pct_reason}
              signed
              context="comparison"
            />
            {')'}
          </>
        )}
      </span>
    </DetailLine>
  );
}

/** Процент отклонения в скобках после суммы: число, «н/з» (D59) или ничего, если процента нет. */
function VariancePct({ metrics }: { metrics: MetricValues }) {
  if (!hasPercent(metrics.variance_pct, metrics.pct_reason)) {
    return null;
  }
  return (
    <>
      {' ('}
      <PercentValue value={metrics.variance_pct} reason={metrics.pct_reason} signed />
      {')'}
    </>
  );
}

/** Показатели значения API: план и отклонение только форматируются (D54).
 * «Выполнение» (`progress_pct`) пользователю не показывается: бизнес читает карточку как
 * План / Факт / Отклонение. Поле остаётся в ответе API для совместимости. */
function MetricDetails({ metrics }: { metrics: MetricValues }) {
  return (
    <Flex vertical gap={4}>
      <DetailLine label="План">
        <CompactMoney value={metrics.plan} />
      </DetailLine>
      <DetailLine label="Отклонение">
        <span style={{ color: varianceColor(metrics.variance_amount) }}>
          <CompactMoney value={metrics.variance_amount} signed />
          <VariancePct metrics={metrics} />
        </span>
      </DetailLine>
    </Flex>
  );
}

/**
 * Накопленный итог года рядом с выбранным периодом (D46). Показывается отдельным блоком,
 * чтобы предварительный месяц не читался как часть итога: у открытого сентября итог
 * заканчивается августом.
 */
export interface YtdContext {
  /** Подпись периода итога: «январь–август 2026» или `null`, если закрытых месяцев нет. */
  range: string | null;
  /** Пояснение, почему выбранный период не входит в итог целиком. */
  note: string | null;
}

function YtdDetails({ metrics, context }: { metrics: MetricValues; context: YtdContext }) {
  const { token } = theme.useToken();
  return (
    <Flex
      vertical
      gap={4}
      data-testid="kpi-ytd"
      style={{ borderTop: `1px dashed ${token.colorBorderSecondary}`, paddingTop: 8 }}
    >
      <Typography.Text strong style={{ fontSize: 13 }}>
        С начала года{context.range ? ` · ${context.range}` : ''}
      </Typography.Text>
      {context.range === null ? (
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          Закрытых месяцев нет — итога с начала года нет
        </Typography.Text>
      ) : (
        <>
          <DetailLine label="Факт">
            <CompactMoney value={metrics.fact} />
          </DetailLine>
          <DetailLine label="План">
            <CompactMoney value={metrics.plan} />
          </DetailLine>
          <DetailLine label="Отклонение">
            <span style={{ color: varianceColor(metrics.variance_amount) }}>
              <CompactMoney value={metrics.variance_amount} signed />
              <VariancePct metrics={metrics} />
            </span>
          </DetailLine>
        </>
      )}
      {context.note && (
        <Typography.Text type="secondary" style={{ fontSize: 12, lineHeight: 1.4 }}>
          {context.note}
        </Typography.Text>
      )}
    </Flex>
  );
}

function MainKpi({
  title,
  metrics,
  accent,
  change,
  changeLabel,
  ytd,
  ytdContext,
}: {
  title: string;
  metrics: MetricValues;
  accent?: string;
  change: ComparisonMetric | undefined;
  changeLabel: string;
  ytd?: MetricValues;
  ytdContext?: YtdContext;
}) {
  return (
    <KpiCard title={title} accent={accent}>
      <KpiBody
        value={metrics.fact}
        lines={
          <>
            <MetricDetails metrics={metrics} />
            <ChangeLine change={change} label={changeLabel} />
          </>
        }
        extra={ytd && ytdContext ? <YtdDetails metrics={ytd} context={ytdContext} /> : undefined}
      />
    </KpiCard>
  );
}

/**
 * Подпись и пояснение итога года для месяца и квартала. В режиме «весь год» итог и есть
 * выбранный период, поэтому второй блок не нужен.
 */
export function ytdContextOf(
  ytd: Ytd | null | undefined,
  selected: PeriodRef | null | undefined,
): YtdContext | null {
  if (!ytd || !selected || selected.mode === 'YTD') {
    return null;
  }
  const range = formatPeriodRange(ytd.periods);
  let note: string | null = null;
  if (selected.preliminary) {
    note =
      selected.mode === 'MONTH'
        ? `${capitalize(formatPeriodRef(selected))} — предварительные данные, в итог с начала года не входят.`
        : 'Открытые месяцы квартала — предварительные данные и в итог с начала года не входят.';
  } else if (!selected.has_fact) {
    note = `За ${formatPeriodRef(selected)} данных нет; итог с начала года — по закрытым месяцам.`;
  }
  return { range, note };
}

function capitalize(text: string): string {
  return text.length === 0 ? text : text[0].toUpperCase() + text.slice(1);
}

function BalanceKpi({ data }: { data: DashboardResponse }) {
  const { cashflow, meta } = data;
  const hasChain = cashflow.periods.length > 0;
  // Вне режима месяца остаток — конец цепочки закрытых месяцев (как в «Денежном потоке»): у
  // квартала нет одного `requested_period`, и подпись была бы «—».
  const through = meta.mode === 'MONTH' ? meta.requested_period : meta.last_closed_period;
  return (
    <KpiCard
      title="Остаток денежных средств"
      hint={openingBalanceHint(cashflow.opening_balance_confirmed)}
      accent={CHART_COLORS.balance}
    >
      <KpiBody
        value={hasChain ? cashflow.closing_balance : null}
        lines={
          hasChain ? (
            <>
              <DetailLine label="На конец">{formatPeriodGenitive(through)}</DetailLine>
              <DetailLine label="На начало">
                <CompactMoney value={cashflow.opening_balance} />
              </DetailLine>
            </>
          ) : undefined
        }
        extra={
          cashflow.opening_balance_confirmed === false ? (
            <div>
              <Tooltip title={HINTS.openingBalanceUnconfirmed}>
                <Tag color="warning" style={{ marginInlineEnd: 0, whiteSpace: 'normal', cursor: 'help' }}>
                  Начальный остаток требует подтверждения
                </Tag>
              </Tooltip>
            </div>
          ) : undefined
        }
      />
    </KpiCard>
  );
}

/** Почему доли нет при известной сумме: итог расходов неизвестен или равен нулю. */
const NO_SHARE_HINT = 'Доля не рассчитывается: итог расходов за период нулевой или неизвестен';

/**
 * Доля группы в расходах. `—` — суммы нет (нет данных), `н/з` — сумма есть, а доли нет:
 * делить не на что. Ноль вместо доли не подставляется (NULL ≠ 0).
 */
function ExpenseSharePct({ group }: { group: FinanceGroup }) {
  if (group.fact === null) {
    return <Typography.Text type="secondary">{NO_VALUE}</Typography.Text>;
  }
  if (group.share_pct === null) {
    return (
      <Tooltip title={NO_SHARE_HINT}>
        <span
          tabIndex={0}
          aria-label={`Доля в расходах: ${NOT_MEANINGFUL_TEXT} — ${NO_SHARE_HINT}`}
          style={{ whiteSpace: 'nowrap', cursor: 'help', borderBottom: '1px dotted currentColor' }}
        >
          {NOT_MEANINGFUL_TEXT}
        </span>
      </Tooltip>
    );
  }
  return <span style={{ whiteSpace: 'nowrap' }}>{formatPercent(group.share_pct, { places: 1 })}</span>;
}

/**
 * Расходная группа — такая же карточка показателя, как «Доходы» или «Расходы»:
 * та же рамка, тот же заголовок, тот же размер суммы и та же отбивка вторичной строки
 * (2.5N). Прежде группы показывались мелкими плашками и читались как показатели второго
 * сорта, хотя это те же деньги периода.
 *
 * Внутри карточки — название, сумма и доля в итоге расходов (D157). Плана и отклонения
 * здесь нет: их строка группы даёт в таблице «План и факт по статьям».
 */
function ExpenseKpi({ group }: { group: FinanceGroup }) {
  return (
    <KpiCard title={group.name} accent={CHART_COLORS.expenses}>
      <KpiBody
        value={group.fact}
        lines={
          <DetailLine label="Доля расходов">
            <ExpenseSharePct group={group} />
          </DetailLine>
        }
      />
    </KpiCard>
  );
}

function changesOf(metrics: readonly ComparisonMetric[] | undefined): Map<string, ComparisonMetric> {
  return new Map((metrics ?? []).map((metric) => [metric.key, metric]));
}

/** Главные показатели крупно, группы расходов — компактно, карточки одной высоты. */
export function KpiCards({ data }: { data: DashboardResponse }) {
  const { totals, groups } = data.finance_summary;
  const expenseGroups = groups.filter((group) => group.kind === 'expense');
  const comparison = data.comparison?.available ? data.comparison : null;
  const totalChanges = changesOf(comparison?.totals);
  // Подпись называет период, с которым сравнивают: «к февралю» понятнее, чем «изменение».
  const changeLabel = comparison ? formatComparedTo(comparison.previous) : '';
  const ytdContext = ytdContextOf(data.ytd, data.selected_period) ?? undefined;
  const ytdTotals = ytdContext ? data.ytd?.totals : undefined;

  return (
    <Flex vertical gap="middle">
      {/* stretch: карточки ряда заканчиваются на одной высоте даже тогда, когда у одной из
          них есть блок итога года, а у другой его нет. */}
      <Row gutter={[16, 16]} align="stretch">
        <Col xs={24} sm={12} xl={8}>
          <MainKpi
            title="Доходы"
            metrics={totals.income}
            ytd={ytdTotals?.income}
            ytdContext={ytdContext}
            accent={CHART_COLORS.income}
            change={totalChanges.get('income')}
            changeLabel={changeLabel}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <MainKpi
            title="Расходы"
            metrics={totals.expenses}
            ytd={ytdTotals?.expenses}
            ytdContext={ytdContext}
            accent={CHART_COLORS.expenses}
            change={totalChanges.get('expenses')}
            changeLabel={changeLabel}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <BalanceKpi data={data} />
        </Col>
      </Row>
      {/* Второй ряд той же сетки: расходные группы — полноценные карточки, а не плашки. */}
      <Row gutter={[16, 16]} align="stretch">
        {expenseGroups.map((group) => (
          <Col key={group.code} xs={24} sm={12} xl={6}>
            <ExpenseKpi group={group} />
          </Col>
        ))}
      </Row>
    </Flex>
  );
}
