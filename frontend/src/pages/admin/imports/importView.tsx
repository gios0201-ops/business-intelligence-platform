import { Tag, Tooltip } from 'antd';

import type { ImportApplyBlockReason, ImportCatalog, PeriodString } from '../../../api/types';
import { formatPeriod, formatPeriodRange } from '../../../utils/periods';
import { statusHint, statusView } from './importMessages';

export const DATE_FORMAT = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });

/** Название набора из справочника backend; код — только если справочник недоступен. */
export function datasetTitle(catalog: ImportCatalog | null, datasetType: string): string {
  return catalog?.datasets.find((item) => item.dataset_type === datasetType)?.title ?? datasetType;
}

export function periodText(from: PeriodString, to: PeriodString): string {
  return formatPeriodRange(from === to ? [from] : [from, to]) ?? `${from} – ${to}`;
}

export function periodList(periods: readonly PeriodString[]): string {
  return periods.map((period) => formatPeriod(period)).join(', ');
}

/**
 * Метка статуса с пояснением: что именно означает статус для пользователя. `apply` передаётся там,
 * где backend отдал состояние применения (карточка загрузки) — тогда подсказка называет следующий
 * шаг или причину, по которой применить нельзя.
 */
export function StatusTag({
  status,
  apply,
}: {
  status: string;
  apply?: { canApply: boolean; blockReason: ImportApplyBlockReason | null };
}) {
  const view = statusView(status);
  const hint = statusHint(status, apply);
  const tag = (
    <Tag color={view.color} style={hint ? { cursor: 'help' } : undefined}>
      {view.label}
    </Tag>
  );
  return hint ? <Tooltip title={hint}>{tag}</Tooltip> : tag;
}
