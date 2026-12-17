// Modified for the Nova BI demo edition. See NOTICE.
import { act, renderHook, waitFor } from '@testing-library/react';
import { StrictMode, type ReactNode } from 'react';
import { BrowserRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/client';
import type { DashboardFetcher, DashboardPeriod } from '../api/dashboard';
import type { DashboardResponse } from '../api/types';
import { closedMonthDashboard, openMonthDashboard, ytdDashboard } from '../test/fixtures/dashboard';
import { useDashboard } from './useDashboard';
import { useDashboardPeriod } from './useDashboardPeriod';

function strict({ children }: { children: ReactNode }) {
  return <StrictMode>{children}</StrictMode>;
}

function router({ children }: { children: ReactNode }) {
  return <BrowserRouter>{children}</BrowserRouter>;
}

describe('useDashboard', () => {
  it('в StrictMode при монтировании уходит один запрос', async () => {
    const fetcher = vi.fn<DashboardFetcher>(async () => ytdDashboard);

    const { result } = renderHook(() => useDashboard({ year: 2026, month: null }, fetcher), { wrapper: strict });

    await waitFor(() => expect(result.current.data).toBe(ytdDashboard));
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(result.current.loading).toBe(false);
  });

  it('устаревший ответ не перезаписывает выбранный период', async () => {
    const pending = new Map<string, (value: DashboardResponse) => void>();
    const signals: AbortSignal[] = [];
    const fetcher = vi.fn<DashboardFetcher>(
      (period: DashboardPeriod, signal?: AbortSignal) =>
        new Promise((resolve) => {
          if (signal) {
            signals.push(signal);
          }
          pending.set(String(period.month), resolve);
        }),
    );

    const { result, rerender } = renderHook(
      ({ month }: { month: number | null }) => useDashboard({ year: 2026, month }, fetcher),
      { initialProps: { month: 3 as number | null } },
    );
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));

    rerender({ month: 4 });
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(signals[0]?.aborted).toBe(true);

    await act(async () => {
      pending.get('4')?.(openMonthDashboard);
    });
    await act(async () => {
      // Ответ за март приходит позже — он уже отменён и должен быть проигнорирован.
      pending.get('3')?.(closedMonthDashboard);
    });

    expect(result.current.data).toBe(openMonthDashboard);
  });

  it('ошибка API и повтор запроса', async () => {
    const fetcher = vi
      .fn<DashboardFetcher>()
      .mockRejectedValueOnce(new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 }))
      .mockResolvedValueOnce(ytdDashboard);

    const { result } = renderHook(() => useDashboard({ year: 2026, month: null }, fetcher));

    await waitFor(() => expect(result.current.error?.code).toBe('INTERNAL_ERROR'));
    expect(result.current.data).toBeNull();

    act(() => result.current.reload());
    await waitFor(() => expect(result.current.data).toBe(ytdDashboard));
    expect(result.current.error).toBeNull();
  });
});

/** Календарь с фактом только за 2026 год — для примера. */
const ONLY_2026 = { years: [2026], defaultYear: 2026 };
/** Факт за 2025 и 2026 годы — синтетический случай нескольких лет. */
const TWO_YEARS = { years: [2025, 2026], defaultYear: 2026 };

describe('useDashboardPeriod', () => {
  it('выбор периода пишет query string, «назад» возвращает прежний', async () => {
    window.history.replaceState(null, '', '/?year=2026');
    const { result } = renderHook(() => useDashboardPeriod(ONLY_2026), { wrapper: router });

    act(() => result.current.select({ year: 2026, month: 8 }));
    expect(window.location.search).toBe('?year=2026&month=8');
    expect(result.current.period).toEqual({ year: 2026, month: 8, quarter: null, periodFrom: null, periodTo: null, group: null, category: null });

    act(() => {
      window.history.replaceState(null, '', '/?year=2026');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    expect(result.current.period).toEqual({ year: 2026, month: null, quarter: null, periodFrom: null, periodTo: null, group: null, category: null });
  });

  it('некорректный месяц в URL заменяется безопасным адресом', () => {
    window.history.replaceState(null, '', '/?year=2026&month=13');
    const { result } = renderHook(() => useDashboardPeriod(ONLY_2026), { wrapper: router });

    expect(result.current.period).toEqual({ year: 2026, month: null, quarter: null, periodFrom: null, periodTo: null, group: null, category: null });
    expect(window.location.search).toBe('?year=2026');
  });

  it('пока годы не известны, выбора нет и адрес не трогается', () => {
    window.history.replaceState(null, '', '/?year=2025&month=3');
    const { result } = renderHook(() => useDashboardPeriod(null), { wrapper: router });

    expect(result.current.period).toBeNull();
    expect(window.location.search).toBe('?year=2025&month=3');
  });

  it('год без данных заменяется годом по умолчанию, и это не скрывается', () => {
    window.history.replaceState(null, '', '/?year=2025&month=3');
    const { result } = renderHook(() => useDashboardPeriod(ONLY_2026), { wrapper: router });

    expect(result.current.period).toMatchObject({ year: 2026, month: 3 });
    expect(window.location.search).toBe('?year=2026&month=3');
    expect(result.current.unavailableYear).toBe(2025);

    act(() => result.current.select({ year: 2026, month: 4 }));
    expect(result.current.unavailableYear).toBeNull();
  });

  it('несколько лет с данными: переключение на 2025 сохраняется в адресе и после перезагрузки', () => {
    window.history.replaceState(null, '', '/?year=2026&month=8&compare_year=2026&compare_month=3');
    const { result, unmount } = renderHook(() => useDashboardPeriod(TWO_YEARS), { wrapper: router });

    const current = result.current.period;
    if (current === null) {
      throw new Error('период не определён');
    }
    act(() => result.current.select({ ...current, year: 2025 }));

    // База сравнения другого года остаётся: выбор основного года её не ломает.
    expect(window.location.search).toBe('?year=2025&month=8&compare_year=2026&compare_month=3');
    unmount();
    const reloaded = renderHook(() => useDashboardPeriod(TWO_YEARS), { wrapper: router });
    expect(reloaded.result.current.period).toMatchObject({
      year: 2025,
      month: 8,
      compareYear: 2026,
      compareMonth: 3,
    });
    expect(reloaded.result.current.unavailableYear).toBeNull();
  });
});

describe('useDashboard без выбора', () => {
  it('пока выбора нет, запроса нет', async () => {
    const fetcher = vi.fn<DashboardFetcher>(async () => ytdDashboard);

    const { result } = renderHook(() => useDashboard(null, fetcher));
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(fetcher).not.toHaveBeenCalled();
    expect(result.current.data).toBeNull();
  });
});
