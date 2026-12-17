import { Alert, Descriptions, Flex, Input, Modal, Typography } from 'antd';
import type { DescriptionsProps } from 'antd';
import { useState } from 'react';

import { getImport, getRollbackPreview, rollbackImport } from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type {
  ImportCatalog,
  ImportDetails,
  RollbackPreview,
  RollbackPreviewPeriod,
} from '../../../api/types';
import { useApiResource } from '../../../hooks/useApiResource';
import { formatPeriod } from '../../../utils/periods';
import { IMPORT_MESSAGES, importErrorMessage, rollbackBlockText } from './importMessages';
import { DATE_FORMAT, datasetTitle, periodList, periodText } from './importView';

/** Причина отката — от 1 до 500 символов, как в контракте backend (`RollbackRequest`). */
export const MAX_ROLLBACK_REASON_LENGTH = 500;

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

function dateTime(value: string | null, who?: string | null): string {
  if (value === null) {
    return '—';
  }
  const at = DATE_FORMAT.format(new Date(value));
  return who ? `${at} · ${who}` : at;
}

/** «Февраль 2027 — снова станет активной загрузка № 7 (версия 1, файл …)». */
function restoreText(item: RollbackPreviewPeriod): string {
  const period = capitalize(formatPeriod(item.period));
  if (item.restores === null) {
    return `${period} — данных за период не останется`;
  }
  const file = item.restores.original_filename ? `, файл ${item.restores.original_filename}` : '';
  return `${period} — снова станет активной загрузка № ${item.restores.batch_id} (версия ${item.restores.version_no}${file})`;
}

interface RollbackDialogProps {
  /** Какую загрузку откатываем; `null` — окно закрыто. */
  batchId: number | null;
  catalog: ImportCatalog | null;
  onClose: () => void;
  onRolledBack: (details: ImportDetails) => void;
  onFailed: (error: ApiError) => void;
}

/**
 * «Откатить загрузку?» — одно окно для истории загрузок и для карточки загрузки.
 *
 * Откат выполняет backend (`POST …/rollback`); окно только показывает, что изменится. Какая
 * версия вернётся в каждом периоде, берётся из предпросмотра backend — той же логики, что
 * выбирает версию при откате, а не вычисляется здесь. Запрет отката не обходится: причина
 * показывается словами, подтверждение недоступно.
 */
export function RollbackDialog({ batchId, ...props }: RollbackDialogProps) {
  if (batchId === null) {
    return null;
  }
  // `key` сбрасывает причину и загруженные данные при выборе другой загрузки.
  return <RollbackModal key={batchId} batchId={batchId} {...props} />;
}

function RollbackModal({
  batchId,
  catalog,
  onClose,
  onRolledBack,
  onFailed,
}: RollbackDialogProps & { batchId: number }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const loaded = useApiResource(`rollback:${batchId}`, (signal) =>
    Promise.all([getImport(batchId, signal), getRollbackPreview(batchId, signal)]),
  );
  const [details, preview]: [ImportDetails | null, RollbackPreview | null] = loaded.data ?? [
    null,
    null,
  ];
  const allowed = preview?.can_rollback === true;
  const blocked = preview && !allowed ? rollbackBlockText(preview.rollback_block_reason) : null;

  async function confirm() {
    const text = reason.trim();
    if (!text || !allowed) {
      return;
    }
    setBusy(true);
    try {
      onRolledBack(await rollbackImport(batchId, text));
    } catch (error: unknown) {
      onFailed(asApiError(error));
    } finally {
      setBusy(false);
    }
  }

  const facts: DescriptionsProps['items'] = details
    ? [
        {
          key: 'import',
          label: 'Загрузка',
          children: `№ ${details.batch_id}, версия ${details.version_no}`,
        },
        { key: 'dataset', label: 'Тип данных', children: datasetTitle(catalog, details.dataset_type) },
        { key: 'file', label: 'Файл', children: details.original_filename ?? '—' },
        { key: 'uploaded', label: 'Загружено', children: dateTime(details.created_at, details.created_by) },
        { key: 'applied', label: 'Применил', children: dateTime(details.applied_at, details.applied_by) },
        { key: 'period', label: 'Период загрузки', children: periodText(details.period_from, details.period_to) },
        {
          key: 'active',
          label: 'Сейчас активна в периодах',
          children: details.active_periods.length > 0 ? periodList(details.active_periods) : '—',
        },
      ]
    : [];

  return (
    <Modal
      open
      title="Откатить загрузку?"
      okText="Откатить загрузку"
      cancelText="Отмена"
      okButtonProps={{ danger: true, disabled: !allowed || !reason.trim(), loading: busy }}
      cancelButtonProps={{ disabled: busy }}
      onOk={() => void confirm()}
      onCancel={onClose}
      mask={{ closable: !busy }}
    >
      <Flex vertical gap="small">
        {loaded.error ? (
          <Alert type="error" showIcon title={importErrorMessage(loaded.error)} />
        ) : !details || !preview ? (
          <Typography.Text type="secondary">Загрузка сведений…</Typography.Text>
        ) : (
          <>
            <Descriptions size="small" column={1} items={facts} />
            {blocked ? (
              <Alert type="warning" showIcon title="Откат недоступен" description={blocked} />
            ) : (
              <Flex vertical gap={4}>
                <Typography.Text strong>После отката:</Typography.Text>
                <ul style={{ margin: 0, paddingInlineStart: 20 }}>
                  {preview.periods.map((item) => (
                    <li key={item.period}>{restoreText(item)}</li>
                  ))}
                </ul>
                <Typography.Text type="secondary">
                  Откат не удаляет данные: строки этой загрузки остаются в истории, а активной
                  становится предыдущая применённая версия.
                </Typography.Text>
              </Flex>
            )}
          </>
        )}
        {allowed && (
          <>
            {/* Подсказка над полем: счётчик символов antd стоит под полем и наезжал бы на неё и на кнопки окна. */}
            {!reason.trim() && (
              <Typography.Text type="secondary">{IMPORT_MESSAGES.reasonRequired}</Typography.Text>
            )}
            <div style={{ marginBottom: 20 }}>
              <Input.TextArea
                aria-label="Причина отката"
                placeholder="Причина отката"
                value={reason}
                maxLength={MAX_ROLLBACK_REASON_LENGTH}
                showCount
                autoSize={{ minRows: 2, maxRows: 5 }}
                onChange={(event) => setReason(event.target.value)}
              />
            </div>
          </>
        )}
      </Flex>
    </Modal>
  );
}
