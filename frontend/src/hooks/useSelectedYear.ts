import { useCallback, useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router';

import { buildDashboardQuery, parseDashboardQuery, type DashboardYears } from '../utils/periods';

export interface SelectedYearState {
  /** Год из адреса; `null` — годы ещё не известны (календарь периодов не загружен). */
  year: number | null;
  select: (year: number) => void;
  /** Год из адреса, за который данных нет: показан год по умолчанию, и это нужно сказать. */
  unavailableYear: number | null;
}

/**
 * Выбранный год раздела, у которого нет месяца и фильтров (лимиты). Источник тот же, что у
 * Dashboard: параметр `year` адреса и те же правила разбора (`parseDashboardQuery`) и годы
 * календаря (`dashboardYears`). В адресе раздела остаётся только `?year=`: месяц и фильтры
 * Dashboard к годовым лимитам не относятся.
 */
export function useSelectedYear(available: DashboardYears | null): SelectedYearState {
  const location = useLocation();
  const navigate = useNavigate();
  const parsed = useMemo(
    () => (available ? parseDashboardQuery(location.search, available) : null),
    [location.search, available],
  );
  const year = parsed?.period.year ?? null;
  const expectedSearch =
    year === null
      ? null
      : buildDashboardQuery({ year, month: null, quarter: null, group: null, category: null });
  const { hash, pathname, search } = location;
  const [unavailableYear, setUnavailableYear] = useState<number | null>(null);
  const requestedUnavailable = parsed?.unavailableYear ?? null;

  useEffect(() => {
    if (requestedUnavailable !== null) {
      setUnavailableYear(requestedUnavailable);
    }
  }, [requestedUnavailable]);

  useEffect(() => {
    if (expectedSearch !== null && search !== expectedSearch) {
      navigate({ pathname, search: expectedSearch, hash }, { replace: true });
    }
  }, [expectedSearch, hash, navigate, pathname, search]);

  const select = useCallback(
    (next: number) => {
      setUnavailableYear(null);
      const nextSearch = buildDashboardQuery({
        year: next,
        month: null,
        quarter: null,
        group: null,
        category: null,
      });
      if (nextSearch !== search) {
        navigate({ pathname, search: nextSearch, hash });
      }
    },
    [hash, navigate, pathname, search],
  );

  return { year, select, unavailableYear };
}
