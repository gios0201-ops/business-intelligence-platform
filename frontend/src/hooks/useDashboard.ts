import { useCallback, useEffect, useState } from 'react';

import { ApiError, isAbortError } from '../api/client';
import { fetchDashboard, type DashboardFetcher, type DashboardPeriod } from '../api/dashboard';
import type { DashboardResponse } from '../api/types';

export interface DashboardState {
  /** Данные последнего успешно загруженного периода; при смене периода остаются до ответа. */
  data: DashboardResponse | null;
  loading: boolean;
  error: ApiError | null;
  reload: () => void;
}

/**
 * Загрузка Dashboard за выбранный период и фильтр: один HTTP-запрос на выбор (D54).
 *
 * Запрос стартует в следующей макрозадаче и отменяется при смене параметров или размонтировании:
 * - в dev-режиме React StrictMode эффект монтируется дважды подряд — первый запуск отменяется
 *   до отправки, и на сервер уходит один запрос, а не два;
 * - при быстром переключении месяцев ответ устаревшего запроса не перезапишет состояние:
 *   его `AbortController` уже отменён.
 *
 * Зависимости эффекта — отдельные поля выбора, а не объект: вызывающему не нужно заботиться о
 * ссылочной стабильности, и новый объект с теми же значениями не вызывает лишний запрос.
 *
 * `period = null` — выбор ещё не определён (годы не загружены): запроса нет, идёт загрузка.
 */
export function useDashboard(
  period: DashboardPeriod | null,
  fetcher: DashboardFetcher = fetchDashboard,
): DashboardState {
  const year = period?.year ?? null;
  const month = period?.month ?? null;
  const quarter = period?.quarter ?? null;
  const periodFrom = period?.periodFrom ?? null;
  const periodTo = period?.periodTo ?? null;
  const group = period?.group ?? null;
  const category = period?.category ?? null;
  const compareYear = period?.compareYear ?? null;
  const compareMonth = period?.compareMonth ?? null;
  const compareQuarter = period?.compareQuarter ?? null;
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (year === null) {
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    const start = setTimeout(() => {
      // Поля сравнения — только когда база выбрана: прежний выбор даёт прежний запрос.
      const compared =
        compareMonth !== null || compareQuarter !== null
          ? { compareYear: compareYear ?? year, compareMonth, compareQuarter }
          : {};
      fetcher(
        { year, month, quarter, periodFrom, periodTo, group, category, ...compared },
        controller.signal,
      )
        .then((response) => {
          if (controller.signal.aborted) {
            return;
          }
          setData(response);
          setLoading(false);
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted || isAbortError(reason)) {
            return;
          }
          setData(null);
          setError(reason instanceof ApiError ? reason : new ApiError('network'));
          setLoading(false);
        });
    }, 0);

    return () => {
      clearTimeout(start);
      controller.abort();
    };
  }, [
    year,
    month,
    quarter,
    periodFrom,
    periodTo,
    group,
    category,
    compareYear,
    compareMonth,
    compareQuarter,
    attempt,
    fetcher,
  ]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);

  return { data, loading, error, reload };
}
