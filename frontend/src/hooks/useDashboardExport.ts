import { App } from 'antd';
import { useCallback, useState } from 'react';

import { isAbortError } from '../api/client';
import { downloadDashboardExport, type DashboardPeriod } from '../api/dashboard';
import { saveDownloadedFile } from '../utils/download';

export type DashboardExporter = typeof downloadDashboardExport;

const FALLBACK_NAME = 'dashboard.xlsx';
const FAILURE_TEXT = 'Не удалось выгрузить данные. Попробуйте ещё раз.';

export interface DashboardExportState {
  exporting: boolean;
  download: () => void;
}

/**
 * Выгрузка текущего среза в XLSX. Файл забирается тем же API-клиентом, что и остальные данные:
 * прямой ссылки на backend в разметке нет, а имя файла задаёт `Content-Disposition`.
 */
export function useDashboardExport(
  period: DashboardPeriod,
  exporter: DashboardExporter = downloadDashboardExport,
): DashboardExportState {
  const { message } = App.useApp();
  const [exporting, setExporting] = useState(false);

  const download = useCallback(() => {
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
