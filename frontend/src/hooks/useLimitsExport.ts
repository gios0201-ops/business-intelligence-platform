import { App } from 'antd';
import { useCallback, useState } from 'react';

import { isAbortError } from '../api/client';
import { downloadLimitsExport, type AsOfPeriod, type LimitsExporter } from '../api/limits';
import { saveDownloadedFile } from '../utils/download';

const FALLBACK_NAME = 'limits.xlsx';
const FAILURE_TEXT = 'Не удалось выгрузить лимиты. Попробуйте ещё раз.';

export interface LimitsExportState {
  exporting: boolean;
  download: () => void;
}

/**
 * Выгрузка лимитов года в XLSX, как у Dashboard: файл строит backend из того же результата, что
 * и страницу (`GET /api/v1/limits/export`), frontend только сохраняет его. `year = null` — год ещё
 * не выбран, выгружать нечего.
 */
export function useLimitsExport(
  year: number | null,
  exporter: LimitsExporter = downloadLimitsExport,
  asOf: AsOfPeriod = null,
): LimitsExportState {
  const { message } = App.useApp();
  const [exporting, setExporting] = useState(false);

  const download = useCallback(() => {
    if (year === null) {
      return;
    }
    setExporting(true);
    exporter(year, asOf)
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
  }, [asOf, exporter, message, year]);

  return { exporting, download };
}
