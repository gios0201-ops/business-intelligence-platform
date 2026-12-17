import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../../api/client';
import type { LimitsFetcher } from '../../api/limits';
import type { Limits, LimitsReport } from '../../api/types';
import { renderAuthenticated } from '../../test/auth';
import { limitsReport, noLimitsInputReport } from '../../test/fixtures/limits';
import { LimitsPanel } from './LimitsPanel';

const NOT_LOADED: Limits = {
  available: false,
  reason: 'NO_LIMITS_INPUT',
  details: 'Для года нет применённой загрузки входных значений лимитов.',
};
const LOADED: Limits = { available: true, reason: null, details: null };

function renderPanel(limits: Limits, response: LimitsReport | ApiError = limitsReport) {
  const fetcher = vi.fn<LimitsFetcher>(async () => {
    if (response instanceof ApiError) {
      throw response;
    }
    return response;
  });
  renderAuthenticated(<LimitsPanel limits={limits} year={2026} fetcher={fetcher} />);
  return fetcher;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Dashboard: сводка лимитов', () => {
  it('25. лимиты года не загружены — бизнес-сообщение без запроса и без нулей', async () => {
    const fetcher = renderPanel(NOT_LOADED);

    expect(screen.getByText('Лимиты за 2026 год не загружены')).toBeInTheDocument();
    expect(screen.getByText(/это не ошибка и не нулевые лимиты/)).toBeInTheDocument();
    expect(screen.queryByText(/₽|%\s*$|Не удалось/)).not.toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('25. лимиты загружены — один запрос года и счётчики статусов без сумм', async () => {
    const fetcher = renderPanel(LOADED);

    const statuses = await screen.findByRole('list', { name: 'Статьи лимитов по статусам' });
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toBe(2026);
    expect(within(statuses).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Превышение: 1',
      'Остаток меньше 10 %: 1',
      'Нет данных: 1',
      'В лимите: 4',
    ]);
    expect(screen.getByText('Официально: закрытые месяцы по июль 2026')).toBeInTheDocument();
    expect(screen.getByText('Группы ГГЭ: превышение — 0, нет данных — 1 из 2.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Открыть лимиты 2026 года' })).toHaveAttribute(
      'href',
      '/limits?year=2026',
    );
    // Итога по статьям и сумм на Dashboard нет: только статусы.
    expect(screen.queryByText(/₽/)).not.toBeInTheDocument();
  });

  it('загрузку года откатили между запросами — то же бизнес-состояние', async () => {
    renderPanel(LOADED, noLimitsInputReport());

    expect(await screen.findByText('Лимиты за 2026 год не загружены')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Статьи лимитов по статусам' })).not.toBeInTheDocument();
  });

  it('ошибка сводки — сообщение с повтором, а не «не загружены»', async () => {
    const fetcher = renderPanel(LOADED, new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 }));

    expect(await screen.findByText('Не удалось загрузить сводку лимитов')).toBeInTheDocument();
    expect(screen.queryByText(/не загружены/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Повторить' }));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
  });
});

describe('26. источник доступности лимитов', () => {
  const sources = import.meta.glob<string>(
    [
      '../**/*.{ts,tsx}',
      '../../pages/DashboardPage.tsx',
      '../../pages/LimitsPage.tsx',
      '../../api/limits.ts',
      '../../api/dashboard.ts',
      '../../hooks/*.ts',
      '!../**/*.test.{ts,tsx}',
    ],
    { query: '?raw', import: 'default', eager: true },
  );

  it('Dashboard и лимиты не используют снимок факта лимитов', () => {
    expect(Object.keys(sources)).toEqual(
      expect.arrayContaining(['./LimitsPanel.tsx', '../limits/limitValues.tsx', '../../pages/LimitsPage.tsx']),
    );
    const offenders = Object.entries(sources)
      .filter(([, text]) => /SNAPSHOT/i.test(text))
      .map(([path]) => path);
    expect(offenders).toEqual([]);
  });

  it('доступность — только признак `available` из ответа backend', () => {
    const panel = sources['./LimitsPanel.tsx'] ?? '';
    expect(panel).toContain('limits.available ?');
    expect(panel).toContain('report.meta.available');
  });
});
