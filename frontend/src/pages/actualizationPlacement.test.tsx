import { render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../App';
import type { DashboardFetcher } from '../api/dashboard';
import type { ReferenceFetcher } from '../api/reference';
import type { Actualization, DashboardResponse, ReferenceResponse } from '../api/types';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  renderAuthenticated,
  stubApi,
} from '../test/auth';
import { closedMonthDashboard, dashboardPeriodCatalog } from '../test/fixtures/dashboard';
import { monthReference } from '../test/fixtures/reference';
import { DashboardPage } from './DashboardPage';
import { ReferencePage } from './ReferencePage';

const JANUARY: Actualization = {
  status: 'COMPLETE',
  effective_date: '2026-09-25',
  missing_periods: [],
};

const loadCatalog = async () => dashboardPeriodCatalog;
const BANNER = 'Актуальность данных';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function dashboard(actualization: Actualization): DashboardResponse {
  return {
    ...closedMonthDashboard,
    meta: { ...closedMonthDashboard.meta, requested_period: '2026-03', actualization },
  };
}

function renderDashboard(response: DashboardResponse) {
  window.history.replaceState(null, '', '/dashboard?year=2026&month=3');
  const fetcher = vi.fn<DashboardFetcher>(async () => response);
  renderAuthenticated(<DashboardPage fetcher={fetcher} catalogLoader={loadCatalog} />);
}

function renderReference(actualization: Actualization) {
  window.history.replaceState(null, '', '/reference?year=2026&month=8');
  const response: ReferenceResponse = {
    ...monthReference,
    meta: { ...monthReference.meta, actualization },
  };
  const fetcher = vi.fn<ReferenceFetcher>(async () => response);
  renderAuthenticated(
    <ReferencePage fetcher={fetcher} catalogLoader={loadCatalog} exporter={vi.fn()} />,
  );
}

describe('Дата актуализации на страницах (2.5H)', () => {
  it('Dashboard: плашка стоит перед аналитикой, а не в шапке', async () => {
    renderDashboard(dashboard(JANUARY));

    const banner = await screen.findByRole('status', { name: BANNER });
    expect(banner).toHaveTextContent('Данные за март 2026 актуализированы на 25.09.2026');
    // Плашка идёт раньше первого аналитического блока — карточек KPI.
    const [kpi] = await screen.findAllByText('Доход');
    expect(banner.compareDocumentPosition(kpi) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('Dashboard: без даты плашки нет', async () => {
    renderDashboard(dashboard({ status: 'NONE', effective_date: null, missing_periods: [] }));

    await screen.findAllByText('Доход');
    expect(screen.queryByRole('status', { name: BANNER })).not.toBeInTheDocument();
    expect(screen.queryByText(/актуализирован/)).not.toBeInTheDocument();
  });

  it('Справка: та же плашка перед содержимым раздела', async () => {
    renderReference(JANUARY);

    const banner = await screen.findByRole('status', { name: BANNER });
    expect(banner).toHaveTextContent('Данные за август 2026 актуализированы на 25.09.2026');
    const section = await screen.findByText('Доходы');
    expect(banner.compareDocumentPosition(section) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('шапка приложения даты не показывает', async () => {
    window.history.replaceState(null, '', '/admin/users');
    stubApi({
      'GET /api/v1/admin/users?limit=20&offset=0': () =>
        jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }),
    });
    render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => ADMIN_SESSION) })} />);

    const header = await screen.findByRole('banner');
    expect(within(header).queryByText(/актуализирован/)).not.toBeInTheDocument();
    // И самого раздела настроек с глобальной датой больше нет.
    expect(screen.queryByRole('tab', { name: 'Настройки' })).not.toBeInTheDocument();
  });

  it('телефон: длинный текст плашки не ломает ширину страницы', async () => {
    window.matchMedia = (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    });
    renderDashboard(
      dashboard({
        status: 'INCOMPLETE',
        effective_date: null,
        missing_periods: ['2026-01', '2026-02', '2026-03'],
      }),
    );

    const banner = await screen.findByRole('status', { name: BANNER });
    expect(banner).toHaveTextContent('Период актуализирован не полностью');
    expect(banner).toHaveTextContent('январь 2026, февраль 2026, март 2026');
    // Текст переносится, а не растягивает строку: nowrap здесь не задан.
    expect(banner).not.toHaveStyle({ whiteSpace: 'nowrap' });
  });
});
