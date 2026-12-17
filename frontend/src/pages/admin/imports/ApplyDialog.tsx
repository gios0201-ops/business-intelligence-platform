import { Flex, Modal, Typography } from 'antd';

import type { ImportCatalog, ImportDetails } from '../../../api/types';
import { formatPeriod } from '../../../utils/periods';
import { IMPORT_MESSAGES } from './importMessages';
import { datasetTitle, periodList } from './importView';

interface ApplyDialogProps {
  open: boolean;
  details: ImportDetails;
  catalog: ImportCatalog | null;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

/**
 * Применение загрузки из её карточки: подтверждение с составом того, что изменится.
 *
 * Даты здесь нет: её ставит само применение по серверному времени (2.5K). Исправить её
 * можно отдельным действием в разделе «Периоды».
 */
export function ApplyDialog({
  open,
  details,
  catalog,
  busy,
  onCancel,
  onConfirm,
}: ApplyDialogProps) {
  return (
    <Modal
      open={open}
      onCancel={onCancel}
      onOk={onConfirm}
      title="Применить данные?"
      okText="Применить"
      okButtonProps={{ loading: busy }}
      cancelText="Отмена"
      destroyOnHidden
    >
      <Flex vertical gap="small">
        <Typography.Text>
          {datasetTitle(catalog, details.dataset_type)}:{' '}
          {details.summary ? periodList(details.summary.periods) : '—'}.
        </Typography.Text>
        {details.replaced_versions.length > 0 && (
          <Typography.Text>
            {IMPORT_MESSAGES.replaced}{' '}
            {details.replaced_versions.map((version) => formatPeriod(version.period)).join(', ')}.
          </Typography.Text>
        )}
        <Typography.Text type="secondary">
          Активная версия сменится только в периодах из файла. Дата актуализации этих месяцев
          станет сегодняшней.
        </Typography.Text>
      </Flex>
    </Modal>
  );
}
