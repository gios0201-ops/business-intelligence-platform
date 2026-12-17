import { App } from 'antd';
import { useCallback, useState } from 'react';

import { isAbortError } from '../api/client';
import {
  downloadReferenceExport,
  type ReferenceExporter,
  type ReferencePeriod,
} from '../api/reference';
import { saveDownloadedFile } from '../utils/download';

const FALLBACK_NAME = 'reference.xlsx';
const FAILURE_TEXT = 'Не удалось выгрузить справку. Попробуйте ещё раз.';

export interface ReferenceExportState {
  exporting: boolean;
  download: () => void;
}

/**
 * Выгрузка Справки в XLSX, как у Dashboard и лимитов: файл строит backend из того же
 * результата, что и страницу (`GET /api/v1/reference/export`), frontend только сохраняет его.
 * `period = null` — период ещё не выбран, выгружать нечего.
 */
export function useReferenceExport(
  period: ReferencePeriod | null,
  exporter: ReferenceExporter = downloadReferenceExport,
): ReferenceExportState {
  const { message } = App.useApp();
  const [exporting, setExporting] = useState(false);

  const download = useCallback(() => {
    if (period === null) {
      return;
    }
    setExporting(true);
    exporter(period)
      .then((file) => {
        saveDownloadedFile(file, FALLBACK_NAME);
        setExporting(false);
      })
      .catch((reason: unknown) => {
        setExporting(false);
        if (isAbortError(reason)) {
          return;
        }
        // Текст отказа backend наружу не выносится: пользователю нужен понятный итог.
        message.error(FAILURE_TEXT);
      });
  }, [exporter, message, period]);

  return { exporting, download };
}
