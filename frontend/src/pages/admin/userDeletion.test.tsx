// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../App';
import type { AdminUser } from '../../api/types';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  stubApi,
  type RouteHandler,
} from '../../test/auth';

const USERS = 'GET /api/v1/admin/users?limit=50&offset=0&active=true';
const narrowMatchMedia = window.matchMedia;

vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.matchMedia = narrowMatchMedia;
});

function user(overrides: Partial<AdminUser> = {}): AdminUser {
  return {
    id: 7,
    email: 'уходящий@nova.test',
    full_name: 'Уходящий Пользователь',
    is_active: true,
    roles: ['USER'],
    created_at: '2026-09-01T08:00:00Z',
    last_login_at: null,
    ...overrides,
  };
}

const SELF = user({ id: 1, email: ADMIN_SESSION.user.email, roles: ['ADMIN'] });

function renderUsers(items: AdminUser[], routes: Record<string, RouteHandler> = {}) {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
  window.history.replaceState(null, '', '/admin/users');
  const fetchMock = stubApi({
    [USERS]: () => jsonResponse({ items, total: items.length, limit: 50, offset: 0 }),
    ...routes,
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => ADMIN_SESSION) })} />);
  return fetchMock;
}

function button(label: string, container: ParentNode = document): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find(
    (element) => element.textContent?.trim() === label,
  );
  if (!found) {
    throw new Error(`button not found: ${label}`);
  }
  return found;
}

async function dialog(): Promise<HTMLElement> {
  return waitFor(() => {
    const found = Array.from(document.querySelectorAll<HTMLElement>('[role="dialog"]')).pop();
    if (!found) {
      throw new Error('dialog not found');
    }
    return found;
  });
}

function row(email: string): HTMLElement {
  return screen.getByText(email).closest('tr') as HTMLElement;
}

describe('Удаление пользователя (2.5G)', () => {
  it('кнопка удаления есть у администратора и объясняет последствия', async () => {
    renderUsers([SELF, user()]);
    await screen.findByText('уходящий@nova.test');

    fireEvent.click(button('Удалить', row('уходящий@nova.test')));
    const modal = await dialog();

    expect(within(modal).getByText(/полностью удалён из системы/)).toBeInTheDocument();
    expect(within(modal).getByText(/Исторические загрузки и аудит будут сохранены/)).toBeInTheDocument();
  });

  it('без точного подтверждения кнопка удаления недоступна', async () => {
    renderUsers([SELF, user()]);
    await screen.findByText('уходящий@nova.test');
    fireEvent.click(button('Удалить', row('уходящий@nova.test')));
    const modal = await dialog();

    expect(button('Удалить пользователя', modal)).toBeDisabled();
    const input = within(modal).getByLabelText('Подтверждение удаления: email пользователя');
    fireEvent.change(input, { target: { value: 'не тот адрес' } });
    expect(button('Удалить пользователя', modal)).toBeDisabled();

    fireEvent.change(input, { target: { value: 'уходящий@nova.test' } });
    await waitFor(() => expect(button('Удалить пользователя', modal)).not.toBeDisabled());
  });

  it('подтверждённое удаление уходит в API и убирает строку из списка', async () => {
    let deleted = false;
    const fetchMock = renderUsers([SELF, user()], {
      'DELETE /api/v1/admin/users/7': () => {
        deleted = true;
        return jsonResponse({
          user_id: 7,
          email: 'уходящий@nova.test',
          full_name: 'Уходящий Пользователь',
          revoked_sessions: 1,
          removed_roles: 1,
        });
      },
      [USERS]: () =>
        jsonResponse(
          deleted
            ? { items: [SELF], total: 1, limit: 50, offset: 0 }
            : { items: [SELF, user()], total: 2, limit: 50, offset: 0 },
        ),
    });
    await screen.findByText('уходящий@nova.test');
    fireEvent.click(button('Удалить', row('уходящий@nova.test')));
    const modal = await dialog();
    fireEvent.change(within(modal).getByLabelText('Подтверждение удаления: email пользователя'), {
      target: { value: 'уходящий@nova.test' },
    });
    fireEvent.click(button('Удалить пользователя', modal));

    await waitFor(() => expect(deleted).toBe(true));
    const call = fetchMock.mock.calls.find(
      ([input, init]) => `${init?.method} ${String(input)}` === 'DELETE /api/v1/admin/users/7',
    );
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ confirmation: 'уходящий@nova.test' });
    // Строки в таблице больше нет: список перечитан после удаления.
    await waitFor(() => {
      const table = document.querySelector('table') as HTMLElement;
      expect(within(table).queryByText('уходящий@nova.test')).not.toBeInTheDocument();
    });
  });

  it('себя удалить нельзя: кнопка выключена с пояснением', async () => {
    renderUsers([SELF, user()]);
    await screen.findByText(ADMIN_SESSION.user.email);

    const self = button('Удалить', row(ADMIN_SESSION.user.email));
    expect(self).toBeDisabled();
  });

  it('отказ «последний администратор» объясняется по-русски', async () => {
    renderUsers([SELF, user({ id: 8, email: 'второй-админ@nova.test', roles: ['ADMIN'] })], {
      'DELETE /api/v1/admin/users/8': () =>
        jsonResponse(
          { error: { code: 'LAST_ACTIVE_ADMIN_REQUIRED', message: 'technical' } },
          409,
        ),
    });
    await screen.findByText('второй-админ@nova.test');
    fireEvent.click(button('Удалить', row('второй-админ@nova.test')));
    const modal = await dialog();
    fireEvent.change(within(modal).getByLabelText('Подтверждение удаления: email пользователя'), {
      target: { value: 'второй-админ@nova.test' },
    });
    fireEvent.click(button('Удалить пользователя', modal));

    expect(
      await within(modal).findByText(/хотя бы один активный администратор/),
    ).toBeInTheDocument();
    // Пользователь остался в таблице: отказ ничего не изменил.
    const table = document.querySelector('table') as HTMLElement;
    expect(within(table).getByText('второй-админ@nova.test')).toBeInTheDocument();
  });
});
