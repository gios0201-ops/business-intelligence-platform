import { Alert, Flex, Modal, Typography } from 'antd';
import { useState } from 'react';

import { cancelImport } from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type { CancellationResult } from '../../../api/types';

interface CancelDialogProps {
  /** Какую загрузку отменяем; `null` — окно закрыто. */
  batchId: number | null;
  onClose: () => void;
  onCancelled: (result: CancellationResult) => void;
  onFailed: (error: ApiError) => void;
}

/**
 * «Отменить загрузку?» — для файлов, которые ещё не применялись (2.5B).
 *
 * Отмена не трогает бизнес-данные: у непринятой загрузки их нет. Файл убирается из хранилища,
 * а запись загрузки и записи аудита остаются в истории.
 */
export function CancelDialog({ batchId, onClose, onCancelled, onFailed }: CancelDialogProps) {
  const [busy, setBusy] = useState(false);
  if (batchId === null) {
    return null;
  }

  async function confirm() {
    if (batchId === null) {
      return;
    }
    setBusy(true);
    try {
      onCancelled(await cancelImport(batchId));
    } catch (error: unknown) {
      onFailed(error instanceof ApiError ? error : new ApiError('network'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title="Отменить загрузку?"
      okText="Отменить загрузку"
      cancelText="Закрыть"
      okButtonProps={{ danger: true, loading: busy }}
      cancelButtonProps={{ disabled: busy }}
      onOk={() => void confirm()}
      onCancel={onClose}
      mask={{ closable: !busy }}
    >
      <Flex vertical gap="small">
        <Typography.Text>
          Загрузка № {batchId} будет закрыта, а её файл — удалён из хранилища.
        </Typography.Text>
        <Alert
          type="info"
          showIcon
          title="Данные не затрагиваются"
          description="Эта загрузка не применялась, поэтому бизнес-строк у неё нет. Запись о загрузке и записи аудита останутся в истории."
        />
      </Flex>
    </Modal>
  );
}
