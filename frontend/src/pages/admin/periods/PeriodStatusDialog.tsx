import { Alert, Descriptions, Flex, Input, Modal, Typography } from 'antd';
import type { DescriptionsProps } from 'antd';
import { useState } from 'react';

import { changePeriodStatus, type PeriodAction } from '../../../api/adminPeriods';
import { ApiError } from '../../../api/client';
import type { AdminPeriod, PeriodDatasetField, PeriodStatusChange } from '../../../api/types';
import { accessOutcome } from '../../../auth/useAccessError';
import { PeriodStatusTag } from '../../../components/dashboard/values';
import {
  actionWarning,
  DATASET_TITLES,
  effectText,
  MAX_PERIOD_REASON_LENGTH,
  PERIOD_MESSAGES,
  periodErrorMessage,
  periodTitle,
} from './periodMessages';

export interface PeriodTarget {
  row: AdminPeriod;
  /** Поле строки периода: какой набор меняем. Код набора — `row[dataset].dataset_type`. */
  dataset: PeriodDatasetField;
  action: PeriodAction;
}

interface PeriodStatusDialogProps {
  /** Какой период и набор меняем; `null` — окно закрыто. */
  target: PeriodTarget | null;
  onClose: () => void;
  onDone: (change: PeriodStatusChange) => void;
  /** Ошибка доступа (401 / 403) — её обрабатывает страница. */
  onAccessError: (error: ApiError) => void;
  /** Статус изменился в другом месте: таблицу нужно перечитать. */
  onStale: () => void;
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

/**
 * «Закрыть период?» / «Переоткрыть период?». Действие выполняет backend той же операцией, что
 * CLI; окно только показывает, что изменится. Последствие для итога с начала года — из ответа
 * backend (`close_effect` / `reopen_effect`), а не вычисляется здесь.
 */
export function PeriodStatusDialog({ target, ...props }: PeriodStatusDialogProps) {
  if (target === null) {
    return null;
  }
  // `key` сбрасывает причину и ошибку при выборе другого периода или действия.
  const key = `${target.row.period}:${target.dataset}:${target.action}`;
  return <PeriodStatusModal key={key} target={target} {...props} />;
}

function PeriodStatusModal({
  target,
  onClose,
  onDone,
  onAccessError,
  onStale,
}: PeriodStatusDialogProps & { target: PeriodTarget }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const { row, dataset, action } = target;
  const state = row[dataset];
  const closing = action === 'close';
  const effect = closing ? state.close_effect : state.reopen_effect;
  const consequence = effect ? effectText(action, dataset, row.period, effect) : null;
  const reasonLabel = closing ? 'Причина закрытия' : 'Причина переоткрытия';

  async function confirm() {
    const text = reason.trim();
    if (!text || busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onDone(await changePeriodStatus(action, state.dataset_type, row.period, text));
    } catch (failure: unknown) {
      const apiError = asApiError(failure);
      if (accessOutcome(apiError)) {
        onAccessError(apiError);
        return;
      }
      setError(apiError);
      if (apiError.code === 'PERIOD_STATUS_CONFLICT' || apiError.code === 'PERIOD_NOT_FOUND') {
        onStale();
      }
    } finally {
      setBusy(false);
    }
  }

  const facts: DescriptionsProps['items'] = [
    { key: 'period', label: 'Период', children: periodTitle(row.period) },
    { key: 'dataset', label: 'Данные', children: DATASET_TITLES[dataset] },
    {
      key: 'status',
      label: 'Статус',
      children: (
        <Flex gap={4} align="center" wrap>
          <PeriodStatusTag status={state.status} />
          <span aria-hidden>→</span>
          <PeriodStatusTag status={closing ? 'CLOSED' : 'OPEN'} />
        </Flex>
      ),
    },
  ];

  return (
    <Modal
      open
      title={closing ? 'Закрыть период?' : 'Переоткрыть период?'}
      okText={closing ? 'Закрыть период' : 'Переоткрыть период'}
      cancelText="Отмена"
      okButtonProps={{ danger: !closing, disabled: !reason.trim(), loading: busy }}
      cancelButtonProps={{ disabled: busy }}
      onOk={() => void confirm()}
      onCancel={onClose}
      mask={{ closable: !busy }}
    >
      <Flex vertical gap="small">
        <Descriptions size="small" column={1} items={facts} />
        <Alert type="warning" showIcon title={actionWarning(action)} />
        {consequence && (
          <Alert
            type={consequence.tone}
            showIcon
            title="Что изменится"
            description={consequence.text}
          />
        )}
        {error && <Alert type="error" showIcon title={periodErrorMessage(error)} />}
        {/* Подсказка над полем: счётчик символов antd стоит под полем и на телефоне наезжал бы на неё. */}
        {!reason.trim() && (
          <Typography.Text type="secondary">{PERIOD_MESSAGES.reasonRequired}</Typography.Text>
        )}
        <div style={{ marginBottom: 20 }}>
          <Input.TextArea
            aria-label={reasonLabel}
            placeholder={reasonLabel}
            value={reason}
            maxLength={MAX_PERIOD_REASON_LENGTH}
            showCount
            autoSize={{ minRows: 2, maxRows: 5 }}
            disabled={busy}
            onChange={(event) => setReason(event.target.value)}
          />
        </div>
      </Flex>
    </Modal>
  );
}
