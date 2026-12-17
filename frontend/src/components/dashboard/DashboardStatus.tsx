import { Alert, Flex, Tag, Tooltip, Typography, theme } from 'antd';

import type { DashboardMeta, PeriodRef } from '../../api/types';
import { BRAND } from '../../theme';
import { formatPeriod, formatPeriodRef } from '../../utils/periods';
import { HINTS, InfoHint } from './InfoHint';
import { PeriodStatusTag, PreliminaryTag } from './values';

/**
 * Статусная полоса данных: период, закрытость факта и пометки о неподтверждённых данных.
 * Сами статусы приходят из API и здесь только оформляются.
 */
export function DashboardStatus({
  meta,
  selected = null,
}: {
  meta: DashboardMeta;
  /** Период расчёта из ответа: у квартала нет одного месяца в `meta.requested_period`. */
  selected?: PeriodRef | null;
}) {
  const { token } = theme.useToken();
  const closedText = meta.last_closed_period
    ? `Факт закрыт по ${formatPeriod(meta.last_closed_period)}`
    : 'Закрытых периодов нет';

  return (
    <Flex vertical gap="small" role="status" aria-label="Статус данных">
      <Flex
        wrap
        align="center"
        gap="small"
        style={{
          background: BRAND.surface,
          border: `1px solid ${token.colorBorderSecondary}`,
          borderRadius: token.borderRadius,
          padding: `${token.paddingXS}px ${token.paddingSM}px`,
          minHeight: 44,
        }}
      >
        {meta.mode === 'YTD' ? (
          <Tag color="blue">Весь год {meta.year}</Tag>
        ) : meta.mode === 'QUARTER' ? (
          selected && <Tag color="blue">{formatPeriodRef(selected)}</Tag>
        ) : (
          meta.requested_period_status && (
            <PeriodStatusTag
              status={meta.requested_period_status}
              label={formatPeriod(meta.requested_period)}
            />
          )
        )}
        {meta.preliminary && <PreliminaryTag />}
        <Flex align="center" gap={6}>
          <Typography.Text style={{ color: token.colorTextSecondary }}>{closedText}</Typography.Text>
          <InfoHint text={HINTS.closedFact} label="Что значит «факт закрыт»" />
        </Flex>
        <span style={{ flex: 1 }} />
        {!meta.limits_available && (
          <Tooltip title={HINTS.limits}>
            <Tag style={{ cursor: 'help' }}>Лимиты за {meta.year} год не загружены</Tag>
          </Tooltip>
        )}
      </Flex>
      {meta.opening_balance_confirmed === false && (
        <Alert
          type="warning"
          showIcon
          title="Начальный остаток требует подтверждения"
          description="Значение перенесено из исходной книги и пока не подтверждено бизнесом."
        />
      )}
      {meta.requested_period_status === 'NO_DATA' && (
        <Alert
          type="info"
          showIcon
          title={`Фактических данных за ${formatPeriod(meta.requested_period)} нет`}
          description="Показан только план: отсутствие факта не равно нулю."
        />
      )}
    </Flex>
  );
}
