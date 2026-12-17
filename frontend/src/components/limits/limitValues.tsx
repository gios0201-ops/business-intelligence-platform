/**
 * Элементы отображения лимитов и ГГЭ (фаза 2.3D). Значения, статусы, проценты и предупреждения
 * приходят готовыми из API (D118–D123): здесь они только подписываются и форматируются, ничего
 * не пересчитывается. `null` — «нет данных», а не ноль; смысл статуса передаётся текстом, а не
 * только цветом.
 */

import { Tag, Tooltip, Typography } from 'antd';

import type {
  DecimalString,
  GgeReason,
  LimitArticleFlag,
  LimitArticleReason,
  LimitSection,
  LimitStatus,
} from '../../api/types';
import { formatCompactMoney, formatMoney, formatPercent } from '../../utils/formatters';
import { NO_DATA_TEXT } from '../dashboard/values';

export const OFFICIAL_TITLE = 'Официально';
export const CLOSED_PERIOD_TITLE = 'Закрыто по текущий период';
export const PRELIMINARY_TITLE = 'Предварительно';
export const OFFICIAL_HINT = 'Только непрерывная цепочка закрытых месяцев с января';
export const PRELIMINARY_HINT = 'Закрытые и открытые месяцы: значения ещё могут измениться';

const STATUS_VIEW: Readonly<Record<LimitStatus, { label: string; color: string; mark: string }>> = {
  WITHIN_LIMIT: { label: 'В лимите', color: 'success', mark: '✓' },
  EXCEEDED: { label: 'Превышение', color: 'error', mark: '▲' },
  NO_DATA: { label: NO_DATA_TEXT, color: 'default', mark: '—' },
};

export const REASON_TEXT: Readonly<Record<LimitArticleReason | GgeReason, string>> = {
  NO_LIMITS_INPUT: 'лимиты года не загружены',
  NOT_IN_LIMITS_INPUT: 'статьи нет в загрузке лимитов',
  NO_BUDGET: 'бюджет не задан',
  ZERO_BUDGET: 'бюджет равен нулю',
  NO_CONFIRMED_MAPPING: 'нет подтверждённого сопоставления с категориями факта',
  NO_FACT_PERIODS: 'нет месяцев с фактом',
  NO_HISTORICAL_ACTUAL: 'исторический факт не задан',
  NO_GGE_LIMIT: 'лимит ГГЭ не задан',
  EMPTY_GROUP: 'в группе нет статей',
  MEMBER_NO_DATA: 'нет данных по части статей группы',
};

export const SECTION_TEXT: Readonly<Record<LimitSection, string>> = {
  PERSONNEL: 'Персонал',
  TMC: 'ТМЦ',
  SUBCONTRACT: 'Субподряд',
  OTHER: 'Прочее',
};

export const FLAG_TEXT: Readonly<Record<LimitArticleFlag, string>> = {
  HISTORICAL_DATE_MISSING: 'дата исторического факта не задана',
  HISTORICAL_DATE_NOT_MONTH_BOUNDARY: 'дата исторического факта не на границе месяца',
};

/** Статус статьи или группы. «Нет данных» — с причиной; превышение — с процентом от backend. */
export function LimitStatusTag({
  status,
  reason = null,
  exceedance = null,
  scope,
}: {
  status: LimitStatus;
  reason?: LimitArticleReason | GgeReason | null;
  exceedance?: DecimalString | null;
  /** «официально» / «предварительно» — для доступного названия. */
  scope: string;
}) {
  const view = STATUS_VIEW[status];
  const visible =
    status === 'EXCEEDED' && exceedance !== null
      ? `${view.label} ${formatPercent(exceedance)}`
      : view.label;
  const reasonText = status === 'NO_DATA' && reason ? REASON_TEXT[reason] : null;
  const spoken = reasonText ? `${visible}: ${reasonText}` : visible;
  const tag = (
    <Tag color={view.color} aria-label={`${scope}: ${spoken}`} style={{ marginInlineEnd: 0 }}>
      <span aria-hidden="true">{view.mark} </span>
      {visible}
    </Tag>
  );
  return reasonText ? <Tooltip title={reasonText}>{tag}</Tooltip> : tag;
}

/**
 * Остаток бюджета меньше 10 % — по признаку backend, без пересчёта. У превышения признак тоже
 * истинен (остаток отрицательный), но там его уже называет статус: второй тег не показывается.
 */
export function WarningTag({ warning, status }: { warning: boolean | null; status: LimitStatus }) {
  if (warning !== true || status !== 'WITHIN_LIMIT') {
    return null;
  }
  return (
    <Tag color="warning" style={{ marginInlineEnd: 0 }}>
      Остаток меньше 10 %
    </Tag>
  );
}

/** Сумма: короткая запись с точным значением в подсказке; `null` — «—», а не ноль. */
export function Money({ value }: { value: DecimalString | null }) {
  if (value === null) {
    return (
      <Typography.Text type="secondary" aria-label={NO_DATA_TEXT}>
        —
      </Typography.Text>
    );
  }
  return (
    <Tooltip title={formatMoney(value)}>
      <span style={{ whiteSpace: 'nowrap' }}>{formatCompactMoney(value)}</span>
    </Tooltip>
  );
}

/** Процент из API; `null` — «—», а не 0 %. */
export function Percent({ value }: { value: DecimalString | null }) {
  if (value === null) {
    return (
      <Typography.Text type="secondary" aria-label={NO_DATA_TEXT}>
        —
      </Typography.Text>
    );
  }
  return <span style={{ whiteSpace: 'nowrap' }}>{formatPercent(value)}</span>;
}

/** Подпись набора месяцев: официальный или предварительный факт. */
export function ScopeLabel({ preliminary }: { preliminary: boolean }) {
  return (
    <Tooltip title={preliminary ? PRELIMINARY_HINT : OFFICIAL_HINT}>
      <Typography.Text type={preliminary ? 'secondary' : undefined} strong={!preliminary}>
        {preliminary ? PRELIMINARY_TITLE : OFFICIAL_TITLE}
      </Typography.Text>
    </Tooltip>
  );
}

export interface StatusCounts {
  exceeded: number;
  warning: number;
  noData: number;
  within: number;
}

/**
 * Число статей по статусам одного набора — подсчёт готовых статусов backend, без пересчёта
 * значений. «Остаток меньше 10 %» — по признаку backend и только у статей в лимите.
 */
export function countStatuses(
  articles: readonly {
    official_status: LimitStatus;
    official_warning: boolean | null;
    preliminary_status: LimitStatus;
    preliminary_warning: boolean | null;
  }[],
  preliminary: boolean,
): StatusCounts {
  const counts: StatusCounts = { exceeded: 0, warning: 0, noData: 0, within: 0 };
  for (const article of articles) {
    const status = preliminary ? article.preliminary_status : article.official_status;
    const warning = preliminary ? article.preliminary_warning : article.official_warning;
    if (status === 'EXCEEDED') {
      counts.exceeded += 1;
    } else if (status === 'NO_DATA') {
      counts.noData += 1;
    } else {
      counts.within += 1;
      if (warning === true) {
        counts.warning += 1;
      }
    }
  }
  return counts;
}
