import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';

import App from '../../App';
import { ADMIN_SESSION, USER_SESSION, fakeAuthApi, jsonResponse, stubApi } from '../../test/auth';

afterEach(() => vi.restoreAllMocks());

const sample = {
  id: 'a'.repeat(64), component: 'Mail', category: 'MAIL', severity: 'ERROR', status: 'ACTIVE',
  short_message: 'Connection refused', request_id: 'request_123',
  first_seen: Date.now() / 1000, last_seen: Date.now() / 1000, occurrence_count: 43, recovered_at: null,
};

function show(items = [sample], available = true) {
  window.history.replaceState(null, '', '/admin/diagnostics');
  stubApi({
    'GET /api/v1/admin/incidents': () => jsonResponse({ items, history_available: available }),
    'GET /api/v1/admin/system-health': () => jsonResponse({ API: 'AVAILABLE', Mail: 'UNAVAILABLE' }),
    'GET /api/v1/admin/mail-health': () => jsonResponse({ state: 'UNAVAILABLE', failure_count: 43, last_failure: null, last_success: null, last_probe: null, probe_result: 'FAILED' }),
    ['GET /api/v1/admin/incidents/' + sample.id]: () => jsonResponse({ ...sample, copy_payload: 'Component: Mail\nReason: Connection refused\nRequest ID: request_123' }),
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => ADMIN_SESSION) })} />);
}

it('ADMIN: health, incidents, detail and safe copy', async () => {
  const copy = vi.fn(async () => {});
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: copy }, configurable: true });
  show();
  expect(await screen.findByText('Connection refused')).toBeInTheDocument();
  expect(screen.getByText('Недоступен')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Connection refused' }));
  expect(await screen.findByText('Детали инцидента')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Скопировать диагностику' }));
  await waitFor(() => expect(copy).toHaveBeenCalledWith(expect.stringContaining('Request ID: request_123')));
});

it('search, empty state and storage fallback are visible', async () => {
  show([sample], false);
  expect(await screen.findByText('Connection refused')).toBeInTheDocument();
  expect(screen.getByText('Хранилище истории недоступно, показан текущий статус')).toBeInTheDocument();
  fireEvent.change(screen.getByRole('textbox', { name: 'Поиск инцидентов' }), { target: { value: 'unmatched' } });
  expect(await screen.findByText('Нет доступных инцидентов')).toBeInTheDocument();
});

it('USER does not request ADMIN diagnostics', async () => {
  window.history.replaceState(null, '', '/admin/diagnostics');
  const fetch = stubApi({});
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => USER_SESSION) })} />);
  expect(await screen.findByText('Нет доступа')).toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
});
