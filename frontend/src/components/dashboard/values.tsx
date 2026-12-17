/**
 * Небольшие элементы отображения значений и статусов, общие для блоков Dashboard.
 */

import { Tag, Tooltip, Typography } from 'antd';

import type { DecimalString, Direction, PctReason, PeriodStatus } from '../../api/types';
import { BRAND } from '../../theme';
import {
  decimalSign,
  formatCompactMoney,
  formatMoney,
  formatPercent,
  NO_VALUE,
} from '../../utils/formatters';

export const NO_DATA_TEXT = 'Нет данных';
export const PRELIMINARY_TEXT = 'ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ';

/** Процент не рассчитан по D59 — «не значимо». Это не отсутствие данных: сумма в рублях есть. */
export const NOT_MEANINGFUL_TEXT = 'н/з';

/** Что сравнивается: план и факт или два периода — от этого зависит текст подсказки. */
export type PercentContext = 'plan' | 'comparison';

const ZERO_BASE_HINT = 'Процент не рассчитывается для нулевой или несопоставимой базы';
const NOT_MEANINGFUL_HINTS: Readonly<Record<PercentContext, Record<PctReason, string>>> = {
  plan: {
    SIGN_MISMATCH: 'Процент не рассчитывается: план и факт несопоставимы по знаку',
    ZERO_BASE: ZERO_BASE_HINT,
    ZERO_VALUE: ZERO_BASE_HINT,
  },
  comparison: {
    SIGN_MISMATCH: 'Процент не рассчитывается: значения периодов несопоставимы по знаку',
    ZERO_BASE: ZERO_BASE_HINT,
    ZERO_VALUE: ZERO_BASE_HINT,
  },
};

export function notMeaningfulHint(reason: PctReason, context: PercentContext = 'plan'): string {
  return NOT_MEANINGFUL_HINTS[context][reason];
}

/** Есть что показать: процент или «н/з» с причиной от backend. */
export function hasPercent(value: DecimalString | null, reason: PctReason | null): boolean {
  return value !== null || reason !== null;
}

/**
 * Процент из API. Если backend объяснил, почему процента нет (D59), — «н/з» с подсказкой;
 * просто отсутствующий процент (нет плана, нет данных) остаётся «—».
 */
export function PercentValue({
  value,
  reason,
  signed = false,
  context = 'plan',
}: {
  value: DecimalString | null;
  reason: PctReason | null;
  signed?: boolean;
  context?: PercentContext;
}) {
  if (value === null && reason !== null) {
    const hint = notMeaningfulHint(reason, context);
    return (
      <Tooltip title={hint}>
        <span
          tabIndex={0}
          aria-label={`${NOT_MEANINGFUL_TEXT}: ${hint}`}
          style={{ whiteSpace: 'nowrap', cursor: 'help', borderBottom: '1px dotted currentColor' }}
        >
          {NOT_MEANINGFUL_TEXT}
        </span>
      </Tooltip>
    );
  }
  return <span style={{ whiteSpace: 'nowrap' }}>{formatPercent(value, { signed })}</span>;
}

/** Короткая сумма с точным значением в подсказке; `null` — «—» или заданный текст. */
export function CompactMoney({
  value,
  signed = false,
  empty = NO_VALUE,
}: {
  value: DecimalString | null;
  signed?: boolean;
  empty?: string;
}) {
  if (value === null) {
    return <Typography.Text type="secondary">{empty}</Typography.Text>;
  }
  return (
    <Tooltip title={formatMoney(value, { signed })}>
      <span style={{ whiteSpace: 'nowrap' }}>{formatCompactMoney(value, { signed })}</span>
    </Tooltip>
  );
}

const STATUS_COLORS: Record<PeriodStatus, string> = {
  CLOSED: 'success',
  OPEN: 'warning',
  NO_DATA: 'default',
};

const STATUS_TEXT: Record<PeriodStatus, string> = {
  CLOSED: 'Закрыт',
  OPEN: 'Открыт',
  NO_DATA: 'Нет данных',
};

export function PeriodStatusTag({ status, label }: { status: PeriodStatus; label?: string }) {
  return (
    <Tag color={STATUS_COLORS[status]}>
      {label ? `${label}: ` : ''}
      {STATUS_TEXT[status]}
    </Tag>
  );
}

export function PreliminaryTag() {
  return <Tag color="orange">{PRELIMINARY_TEXT}</Tag>;
}

/** Знак отклонения подсвечивается сдержанно; интерпретацию «хорошо / плохо» frontend не делает. */
export function varianceColor(value: DecimalString | null): string | undefined {
  const sign = value === null ? null : decimalSign(value);
  if (sign === 'negative') {
    return BRAND.red;
  }
  if (sign === 'positive') {
    return BRAND.closed;
  }
  return undefined;
}

const DIRECTION_MARKS: Record<Direction, { mark: string; label: string }> = {
  UP: { mark: '▲', label: 'больше' },
  DOWN: { mark: '▼', label: 'меньше' },
  FLAT: { mark: '=', label: 'без изменения' },
};

/** Направление изменения: только «больше / меньше», без оценки. */
export function DirectionMark({ direction }: { direction: Direction | null }) {
  if (direction === null) {
    return null;
  }
  const { mark, label } = DIRECTION_MARKS[direction];
  return (
    <span aria-label={label} title={label} style={{ color: BRAND.muted }}>
      {mark}
    </span>
  );
}
