import { Alert, App, Button, Card, Descriptions, Flex, Input, Modal, Tag, Typography } from 'antd';
import type { DescriptionsProps } from 'antd';
import { useState } from 'react';

import { confirmOpeningBalance, getOpeningBalance } from '../../../api/adminOpeningBalance';
import { ApiError } from '../../../api/client';
import type { ActiveOpeningBalance, OpeningBalanceConfirmResult } from '../../../api/types';
import { accessOutcome, useAccessError } from '../../../auth/useAccessError';
import { useApiResource } from '../../../hooks/useApiResource';
import { formatCompactMoney, formatDateTime, formatMoney } from '../../../utils/formatters';
import { adminErrorMessage } from '../messages';

/** Причина подтверждения — от 1 до 500 символов, как в контракте backend. */
export const MAX_CONFIRM_REASON_LENGTH = 500;

export const OPENING_BALANCE_MESSAGES = {
  title: 'Начальный остаток',
  confirmed: 'Подтверждён',
  unconfirmed: 'Не подтверждён',
  confirm: 'Подтвердить',
  none: 'Начальный остаток за этот год не загружен.',
  loadFailed: 'Не удалось загрузить начальный остаток',
  warning:
    'Подтверждение фиксирует текущее значение как проверенное. Новая загрузка потребует повторного подтверждения.',
  reasonRequired: 'Укажите причину или комментарий — без них подтверждение не выполнится.',
  stale: 'Значение уже изменилось: активна другая загрузка остатка. Сведения обновлены.',
  needsConfirmation: 'Начальный остаток требует подтверждения',
  needsConfirmationHint:
    'Значение загружено, но ещё не проверено администратором. До подтверждения оно используется в расчётах как есть.',
} as const;

/** `"2026-01-01"` → `"01.01.2026"`: календарная дата без перевода в часовой пояс браузера. */
export function calendarDate(value: string): string {
  const [year, month, day] = value.split('-');
  return day && month && year ? `${day}.${month}.${year}` : value;
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

function errorText(error: ApiError): string {
  return error.code === 'OPENING_BALANCE_NOT_ACTIVE' || error.code === 'OPENING_BALANCE_NOT_FOUND'
    ? OPENING_BALANCE_MESSAGES.stale
    : adminErrorMessage(error);
}

function batchText(balance: ActiveOpeningBalance): string {
  const file = balance.original_filename ? ` · ${balance.original_filename}` : '';
  return `№ ${balance.batch_id}, версия ${balance.version_no}${file}`;
}

function StatusTag({ confirmed }: { confirmed: boolean }) {
  return confirmed ? (
    <Tag color="success">{OPENING_BALANCE_MESSAGES.confirmed}</Tag>
  ) : (
    <Tag color="warning">{OPENING_BALANCE_MESSAGES.unconfirmed}</Tag>
  );
}

/** Точная сумма и короткая запись рядом: подтверждают значение до копейки. */
function Amount({ value }: { value: string }) {
  return (
    <Flex gap={6} wrap align="baseline">
      <Typography.Text strong className="bi-numeric" style={{ whiteSpace: 'nowrap' }}>
        {formatMoney(value)}
      </Typography.Text>
      <Typography.Text type="secondary" style={{ whiteSpace: 'nowrap' }}>
        ({formatCompactMoney(value)})
      </Typography.Text>
    </Flex>
  );
}

function details(balance: ActiveOpeningBalance): DescriptionsProps['items'] {
  const items: DescriptionsProps['items'] = [
    { key: 'status', label: 'Статус', children: <StatusTag confirmed={balance.is_confirmed} /> },
  ];
  if (balance.source_ref) {
    items.push({ key: 'source', label: 'Источник', children: balance.source_ref });
  }
  items.push({ key: 'batch', label: 'Загрузка', children: batchText(balance) });
  if (balance.applied_at) {
    const who = balance.applied_by ? ` · ${balance.applied_by}` : '';
    items.push({ key: 'applied', label: 'Применена', children: `${formatDateTime(balance.applied_at)}${who}` });
  }
  if (balance.items.some((item) => item.site_code !== null)) {
    items.push({
      key: 'sites',
      label: 'По площадкам',
      children: balance.items
        .map((item) => `${item.site_name ?? 'Организация в целом'} — ${formatCompactMoney(item.amount)}`)
        .join('; '),
    });
  }
  if (balance.confirmation) {
    const { confirmed_at: at, confirmed_by: by, reason } = balance.confirmation;
    items.push({
      key: 'confirmed',
      label: 'Подтвердил',
      children: `${formatDateTime(at)}${by ? ` · ${by}` : ''}`,
    });
    if (reason) {
      items.push({ key: 'reason', label: 'Причина', children: reason });
    }
  }
  return items;
}

/**
 * Начальный остаток выбранного года: значение активной загрузки, статус подтверждения и явное
 * подтверждение администратором. Сумму и дату карточка не меняет — только подтверждает
 * значение; решает backend (`can_confirm`).
 */
export function OpeningBalanceCard({ year }: { year: number }) {
  const { message } = App.useApp();
  const resource = useApiResource(`opening-balance:${year}`, (signal) => getOpeningBalance(year, signal));
  const [dialogOpen, setDialogOpen] = useState(false);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  useAccessError(actionError ?? resource.error);

  const balance = resource.data?.balance ?? null;

  function done(result: OpeningBalanceConfirmResult) {
    resource.setData(result);
    setDialogOpen(false);
    const date = result.balance ? calendarDate(result.balance.balance_date) : '';
    if (result.changed) {
      message.success(`Начальный остаток на ${date} подтверждён.`);
    } else {
      message.info(`Начальный остаток на ${date} уже был подтверждён.`);
    }
  }

  let body;
  if (resource.error) {
    body = (
      <Alert
        type="error"
        showIcon
        title={OPENING_BALANCE_MESSAGES.loadFailed}
        description={adminErrorMessage(resource.error)}
        action={
          <Button size="small" onClick={resource.reload}>
            Повторить
          </Button>
        }
      />
    );
  } else if (!resource.data) {
    body = <Typography.Text type="secondary">Загрузка сведений…</Typography.Text>;
  } else if (!balance) {
    body = <Typography.Text type="secondary">{OPENING_BALANCE_MESSAGES.none}</Typography.Text>;
  } else {
    body = (
      <Flex vertical gap="small">
        {/* Предупреждение показывается только при загруженном и неподтверждённом остатке:
            при отсутствии остатка выше отрабатывает ветка `none`, и ложной тревоги не будет. */}
        {!balance.is_confirmed && (
          <Alert
            type="warning"
            showIcon
            data-testid="opening-balance-unconfirmed"
            title={OPENING_BALANCE_MESSAGES.needsConfirmation}
            description={OPENING_BALANCE_MESSAGES.needsConfirmationHint}
          />
        )}
        <Amount value={balance.amount} />
        <Descriptions size="small" column={1} items={details(balance)} />
        {balance.can_confirm && (
          <div>
            <Button
              type="primary"
              aria-label="Подтвердить начальный остаток"
              onClick={() => setDialogOpen(true)}
            >
              {OPENING_BALANCE_MESSAGES.confirm}
            </Button>
          </div>
        )}
      </Flex>
    );
  }

  const title = balance
    ? `${OPENING_BALANCE_MESSAGES.title} на ${calendarDate(balance.balance_date)}`
    : `${OPENING_BALANCE_MESSAGES.title} ${year}`;

  return (
    <Card size="small" title={title} data-testid="opening-balance">
      {body}
      {dialogOpen && balance && (
        <ConfirmDialog
          balance={balance}
          onClose={() => setDialogOpen(false)}
          onDone={done}
          onAccessError={(error) => {
            setDialogOpen(false);
            setActionError(error);
          }}
          onStale={resource.reload}
        />
      )}
    </Card>
  );
}

function ConfirmDialog({
  balance,
  onClose,
  onDone,
  onAccessError,
  onStale,
}: {
  balance: ActiveOpeningBalance;
  onClose: () => void;
  onDone: (result: OpeningBalanceConfirmResult) => void;
  onAccessError: (error: ApiError) => void;
  onStale: () => void;
}) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function confirm() {
    const text = reason.trim();
    if (!text || busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onDone(await confirmOpeningBalance(balance.batch_id, text));
    } catch (failure: unknown) {
      const apiError = asApiError(failure);
      if (accessOutcome(apiError)) {
        onAccessError(apiError);
        return;
      }
      setError(apiError);
      if (apiError.code === 'OPENING_BALANCE_NOT_ACTIVE' || apiError.code === 'OPENING_BALANCE_NOT_FOUND') {
        onStale();
      }
    } finally {
      setBusy(false);
    }
  }

  const facts: DescriptionsProps['items'] = [
    { key: 'date', label: 'Дата', children: calendarDate(balance.balance_date) },
    { key: 'amount', label: 'Сумма', children: <Amount value={balance.amount} /> },
    ...(balance.source_ref ? [{ key: 'source', label: 'Источник', children: balance.source_ref }] : []),
    { key: 'batch', label: 'Загрузка', children: batchText(balance) },
  ];

  return (
    <Modal
      open
      title="Подтвердить начальный остаток?"
      okText={OPENING_BALANCE_MESSAGES.confirm}
      cancelText="Отмена"
      okButtonProps={{ disabled: !reason.trim(), loading: busy }}
      cancelButtonProps={{ disabled: busy }}
      onOk={() => void confirm()}
      onCancel={onClose}
      mask={{ closable: !busy }}
    >
      <Flex vertical gap="small">
        <Descriptions size="small" column={1} items={facts} />
        <Alert type="warning" showIcon title={OPENING_BALANCE_MESSAGES.warning} />
        {error && <Alert type="error" showIcon title={errorText(error)} />}
        {/* Подсказка над полем: счётчик символов antd стоит под полем и наезжал бы на неё. */}
        {!reason.trim() && (
          <Typography.Text type="secondary">{OPENING_BALANCE_MESSAGES.reasonRequired}</Typography.Text>
        )}
        <div style={{ marginBottom: 20 }}>
          <Input.TextArea
            aria-label="Причина или комментарий"
            placeholder="Причина или комментарий"
            value={reason}
            maxLength={MAX_CONFIRM_REASON_LENGTH}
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
