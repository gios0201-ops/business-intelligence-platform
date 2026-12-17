import { useCallback, useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router';

import type { DashboardPeriod } from '../api/dashboard';
import { buildDashboardQuery, parseDashboardQuery, type DashboardYears } from '../utils/periods';

export interface DashboardPeriodState {
  /** Выбор из адреса; `null` — годы ещё не известны (календарь периодов не загружен). */
  period: DashboardPeriod | null;
  select: (period: DashboardPeriod) => void;
  /** Год из адреса, за который данных нет: показан год по умолчанию, и это нужно сказать. */
  unavailableYear: number | null;
}

/**
 * Выбор данных, синхронизированный с query string (`?year=2026&month=8&group=PAYROLL`, период
 * сравнения — `&compare_year=2026&compare_month=3`) через React Router.
 *
 * Выбор выводится из адреса, поэтому «назад», «вперёд» и перезагрузка его сохраняют.
 * Некорректный URL сразу заменяется безопасным (без записи в истории), и ни неверный месяц, ни
 * несуществующий код фильтра не уходят в API. Смена выбора добавляет запись в историю.
 *
 * Год проверяется по доступным годам календаря (`available`). Пока календарь не загружен,
 * выбора нет (`period = null`): Dashboard не запрашивается за год, которого может не быть.
 */
export function useDashboardPeriod(available: DashboardYears | null): DashboardPeriodState {
  const location = useLocation();
  const navigate = useNavigate();
  const parsed = useMemo(
    () => (available ? parseDashboardQuery(location.search, available) : null),
    [location.search, available],
  );
  const expectedSearch = parsed ? buildDashboardQuery(parsed.period) : null;
  const { hash, pathname, search } = location;
  const [unavailableYear, setUnavailableYear] = useState<number | null>(null);
  const requestedUnavailable = parsed?.unavailableYear ?? null;

  useEffect(() => {
    if (requestedUnavailable !== null) {
      // Запоминается до исправления адреса: после него год из URL уже не виден.
      setUnavailableYear(requestedUnavailable);
    }
  }, [requestedUnavailable]);

  useEffect(() => {
    if (parsed && expectedSearch !== null && (parsed.corrected || search !== expectedSearch)) {
      navigate({ pathname, search: expectedSearch, hash }, { replace: true });
    }
  }, [expectedSearch, hash, navigate, parsed, pathname, search]);

  const select = useCallback(
    (next: DashboardPeriod) => {
      setUnavailableYear(null);
      const nextSearch = buildDashboardQuery(next);
      if (nextSearch !== search) {
        navigate({ pathname, search: nextSearch, hash });
      }
    },
    [hash, navigate, pathname, search],
  );

  const fields = parsed?.period;
  const year = fields?.year;
  const month = fields?.month;
  const quarter = fields?.quarter ?? null;
  const periodFrom = fields?.periodFrom ?? null;
  const periodTo = fields?.periodTo ?? null;
  const group = fields?.group ?? null;
  const category = fields?.category ?? null;
  const compareYear = fields?.compareYear ?? null;
  const compareMonth = fields?.compareMonth ?? null;
  const compareQuarter = fields?.compareQuarter ?? null;
  const period = useMemo<DashboardPeriod | null>(
    () =>
      year === undefined || month === undefined
        ? null
        : {
            year,
            month,
            quarter,
            periodFrom,
            periodTo,
            group,
            category,
            // Поля сравнения — только когда период сравнения выбран: старый выбор не меняется.
            ...(compareMonth !== null || compareQuarter !== null
              ? { compareYear: compareYear ?? year, compareMonth, compareQuarter }
              : {}),
          },
    [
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
    ],
  );
  return { period, select, unavailableYear };
}
