// Modified for the Nova BI demo edition. See NOTICE.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from './App';
import { ApiError } from './api/client';
import type { AuthSession } from './api/types';
import type { AuthApi } from './auth/AuthProvider';
import {
  ADMIN_SESSION,
  authRequired,
  fakeAuthApi,
  jsonResponse,
  NO_ROLE_SESSION,
  requestKeys,
  stubApi,
  USER_SESSION,
} from './test/auth';
import { ytdDashboard, dashboardPeriodCatalog } from './test/fixtures/dashboard';

const DASHBOARD_YTD = 'GET /api/v1/dashboard?year=2026';
/** Календарь периодов: годы фильтра и варианты сравнения — один запрос перед Dashboard. */
const PERIODS = 'GET /api/v1/periods';
const ADMIN_USERS_LIST = 'GET /api/v1/admin/users?limit=50&offset=0&active=true';

function renderApp(url: string, api: Partial<AuthApi> = {}, routes: Parameters<typeof stubApi>[0] = {}) {
  window.history.replaceState(null, '', url);
  const fetchMock = stubApi({
    [PERIODS]: () => jsonResponse(dashboardPeriodCatalog),
    [DASHBOARD_YTD]: () => jsonResponse(ytdDashboard),
    [ADMIN_USERS_LIST]: () => jsonResponse({ items: [], total: 0, limit: 50, offset: 0 }),
    ...routes,
  });
  const authApi = fakeAuthApi(api);
  render(
    <StrictMode>
      <App authApi={authApi} />
    </StrictMode>,
  );
  return { fetchMock, authApi };
}

const signedIn = (session: AuthSession) => ({ getMe: vi.fn(async () => session) });

async function waitForDashboard() {
  // Первый тест файла загружает ленивую страницу Dashboard «холодной»: при полном параллельном
  // прогоне это дольше стандартной секунды `findBy*`, хотя в одиночку файл проходит.
  await screen.findByRole('status', { name: 'Статус данных' }, { timeout: 5_000 });
}

async function waitForLogin() {
  return screen.findByLabelText('Email');
}

async function loginThroughForm(email = 'user@nova.test', code = '482913') {
  fireEvent.change(await waitForLogin(), { target: { value: email } });
  fireEvent.click(screen.getByRole('button', { name: 'Получить код' }));
  fireEvent.change(await screen.findByLabelText('Код из письма'), { target: { value: code } });
  fireEvent.click(screen.getByRole('button', { name: 'Войти' }));
}

function navItems() {
  return screen.queryAllByRole('menuitem').map((item) => item.textContent);
}

async function openUserMenu() {
  fireEvent.click(screen.getByRole('button', { name: 'Меню пользователя' }));
  return screen.findByRole('button', { name: 'Выйти' });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('bootstrap /me', () => {
  it('A. 401 AUTH_REQUIRED → форма входа без пароля и регистрации', async () => {
    const { authApi, fetchMock } = renderApp('/dashboard');

    expect(await waitForLogin()).toBeInTheDocument();
    expect(screen.getByText('Вход в систему')).toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
    expect(document.querySelector('input[type="password"]')).toBeNull();
    expect(screen.queryByText(/пароль|регистрац/i)).not.toBeInTheDocument();
    expect(authApi.getMe).toHaveBeenCalledTimes(1);
    // Запрос оболочки за датой актуализации не в счёт: разделы его не делают (2.5G).
    expect(requestKeys(fetchMock)).toEqual([]);
  });

  it('B. 200 USER → Dashboard в оболочке, без пункта администрирования', async () => {
    renderApp('/dashboard', signedIn(USER_SESSION));
    await waitForDashboard();

    expect(navItems()).toContain('Dashboard');
    expect(navItems()).not.toContain('Администрирование');
    expect(screen.getByRole('button', { name: 'Меню пользователя' })).toHaveTextContent('U');
  });

  it('C. 200 ADMIN → Dashboard и пункт «Администрирование»', async () => {
    renderApp('/dashboard', signedIn(ADMIN_SESSION));
    await waitForDashboard();

    expect(navItems()).toEqual(expect.arrayContaining(['Dashboard', 'Администрирование']));
  });

  it('D. пока /me не ответил — экран загрузки, форма входа не мелькает', async () => {
    let resolveMe: (session: AuthSession) => void = () => undefined;
    const getMe = vi.fn(() => new Promise<AuthSession>((resolve) => (resolveMe = resolve)));
    renderApp('/dashboard?year=2026', { getMe });

    expect(screen.getByLabelText('Проверка сессии')).toBeInTheDocument();
    await waitFor(() => expect(getMe).toHaveBeenCalledTimes(1));
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument();
    expect(screen.queryByText('Вход в систему')).not.toBeInTheDocument();

    await act(async () => resolveMe(USER_SESSION));
    await waitForDashboard();
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument();
    expect(getMe).toHaveBeenCalledTimes(1);
  });

  it('сеть или 5xx при /me — экран ошибки с повтором, а не форма входа', async () => {
    const getMe = vi
      .fn<AuthApi['getMe']>()
      .mockRejectedValueOnce(new ApiError('http', { status: 502 }))
      .mockResolvedValueOnce(USER_SESSION);
    renderApp('/dashboard', { getMe });

    expect(await screen.findByText('Сервис временно недоступен')).toBeInTheDocument();
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Повторить' }));
    await waitForDashboard();
    expect(getMe).toHaveBeenCalledTimes(2);
  });
});

describe('вход', () => {
  it('K. успешный verify-code → оболочка и Dashboard без повторного /me', async () => {
    const { authApi, fetchMock } = renderApp('/login');
    await loginThroughForm();
    await waitForDashboard();

    expect(authApi.requestCode).toHaveBeenCalledTimes(1);
    expect(authApi.verifyCode).toHaveBeenCalledWith('user@nova.test', '482913');
    expect(authApi.getMe).toHaveBeenCalledTimes(1);
    expect(requestKeys(fetchMock)).toEqual([PERIODS, DASHBOARD_YTD]);
    expect(window.location.pathname).toBe('/dashboard');
    expect(screen.queryByLabelText('Код из письма')).not.toBeInTheDocument();
  });

  it('S. после входа возвращает в раздел, открытый без сессии', async () => {
    renderApp('/admin/users', { verifyCode: vi.fn(async () => ADMIN_SESSION) });

    await waitForLogin();
    expect(`${window.location.pathname}${window.location.search}`).toBe(
      `/login?next=${encodeURIComponent('/admin/users')}`,
    );
    await loginThroughForm('admin@nova.test');

    expect(await screen.findByRole('heading', { name: 'Администрирование' })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/admin/users');
  });

  it('T. внешний или неизвестный адрес возврата игнорируется', async () => {
    renderApp(`/login?next=${encodeURIComponent('https://evil.example/steal')}`);
    await loginThroughForm();
    await waitForDashboard();

    expect(window.location.pathname).toBe('/dashboard');
    expect(window.location.href).not.toContain('evil');
  });

  it('R. период Dashboard сохраняется в адресе и после перезагрузки через /me', async () => {
    renderApp('/dashboard?year=2026&month=8', signedIn(USER_SESSION), {
      'GET /api/v1/dashboard?year=2026&month=8': () => jsonResponse(ytdDashboard),
    });
    await waitForDashboard();

    expect(`${window.location.pathname}${window.location.search}`).toBe('/dashboard?year=2026&month=8');
  });

  it('аутентифицированный пользователь на /login и на / попадает в Dashboard', async () => {
    renderApp('/?year=2026', signedIn(USER_SESSION));
    await waitForDashboard();
    expect(`${window.location.pathname}${window.location.search}`).toBe('/dashboard?year=2026');
  });
});

describe('HTTP: число запросов и хранение сессии', () => {
  it('холодная загрузка с сессией: один /me, затем один Dashboard', async () => {
    window.history.replaceState(null, '', '/dashboard?year=2026');
    const fetchMock = stubApi({
      'GET /api/v1/auth/me': () => jsonResponse(USER_SESSION),
      [PERIODS]: () => jsonResponse(dashboardPeriodCatalog),
      [DASHBOARD_YTD]: () => jsonResponse(ytdDashboard),
    });
    render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
    await waitForDashboard();

    expect(requestKeys(fetchMock)).toEqual(['GET /api/v1/auth/me', PERIODS, DASHBOARD_YTD]);
  });

  it('L. вход: request-code, verify-code, Dashboard; токен и код нигде не остаются', async () => {
    window.history.replaceState(null, '', '/login');
    const fetchMock = stubApi({
      'GET /api/v1/auth/me': () =>
        jsonResponse({ error: { code: 'AUTH_REQUIRED', message: 'Authentication required' } }, 401),
      'POST /api/v1/auth/request-code': () => jsonResponse({ status: 'accepted' }, 202),
      // Даже если бы backend прислал лишнее поле, оно не должно попасть в состояние и DOM.
      'POST /api/v1/auth/verify-code': () =>
        jsonResponse({ ...USER_SESSION, session_token: 'server-side-token-value' }),
      [PERIODS]: () => jsonResponse(dashboardPeriodCatalog),
      [DASHBOARD_YTD]: () => jsonResponse(ytdDashboard),
    });
    render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
    await loginThroughForm('user@nova.test', '482913');
    await waitForDashboard();

    expect(requestKeys(fetchMock)).toEqual([
      'GET /api/v1/auth/me',
      'POST /api/v1/auth/request-code',
      'POST /api/v1/auth/verify-code',
      PERIODS,
      DASHBOARD_YTD,
    ]);
    expect(fetchMock.mock.calls.every(([, init]) => init?.credentials === 'same-origin')).toBe(true);
    expect(document.body.innerHTML).not.toContain('server-side-token-value');
    expect(document.body.innerHTML).not.toContain('482913');
    expect(document.cookie).toBe('');
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(window.location.href).not.toMatch(/token|code=|otp/i);
  });
});

describe('доступ к разделам', () => {
  it('M. 401 от Dashboard у вошедшего пользователя → вход с пояснением, затем возврат', async () => {
    let dashboardCalls = 0;
    renderApp('/dashboard?year=2026', signedIn(USER_SESSION), {
      [DASHBOARD_YTD]: () =>
        ++dashboardCalls === 1
          ? jsonResponse({ error: { code: 'AUTH_REQUIRED', message: 'Authentication required' } }, 401)
          : jsonResponse(ytdDashboard),
    });

    expect(await screen.findByText('Сессия завершена. Войдите снова.')).toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
    expect(screen.queryByText('Не удалось загрузить данные Dashboard')).not.toBeInTheDocument();

    await loginThroughForm();
    await waitForDashboard();
    expect(`${window.location.pathname}${window.location.search}`).toBe('/dashboard?year=2026');
  });

  it('N. 403 от Dashboard → «Нет доступа», а не форма входа', async () => {
    renderApp('/dashboard', signedIn(USER_SESSION), {
      [DASHBOARD_YTD]: () => jsonResponse({ error: { code: 'FORBIDDEN', message: 'Access denied' } }, 403),
    });

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument();
    expect(window.location.pathname).toBe('/dashboard');
  });

  it('пользователь без ролей — «Нет доступа» без запроса Dashboard', async () => {
    const { fetchMock } = renderApp('/dashboard', signedIn(NO_ROLE_SESSION));

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(navItems()).toEqual([]);
    // Запрос оболочки за датой актуализации не в счёт: разделы его не делают (2.5G).
    expect(requestKeys(fetchMock)).toEqual([]);
  });

  it('O. USER, открывший /admin вручную, видит «Нет доступа»', async () => {
    renderApp('/admin', signedIn(USER_SESSION));

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Администрирование' })).not.toBeInTheDocument();
    expect(navItems()).not.toContain('Администрирование');

    fireEvent.click(screen.getByRole('button', { name: 'Перейти к Dashboard' }));
    await waitForDashboard();
  });

  it('C. USER на /admin/users — «Нет доступа» без запроса списка пользователей', async () => {
    const { fetchMock } = renderApp('/admin/users', signedIn(USER_SESSION));

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Добавить пользователя' })).not.toBeInTheDocument();
    // Запрос оболочки за датой актуализации не в счёт: разделы его не делают (2.5G).
    expect(requestKeys(fetchMock)).toEqual([]);
  });

  it('P. ADMIN открывает администрирование: /admin ведёт в раздел пользователей', async () => {
    const { fetchMock } = renderApp('/dashboard', signedIn(ADMIN_SESSION));
    await waitForDashboard();

    fireEvent.click(screen.getAllByRole('menuitem', { name: 'Администрирование' })[0] as HTMLElement);
    const main = (await screen.findByRole('heading', { name: 'Администрирование' })).closest('main');

    expect(window.location.pathname).toBe('/admin/users');
    expect(within(main as HTMLElement).getByRole('tab', { name: 'Пользователи' })).toBeInTheDocument();
    // Этап 11: вкладка загрузки данных рабочая.
    expect(within(main as HTMLElement).getByRole('tab', { name: 'Загрузка данных' })).not.toHaveAttribute(
      'aria-disabled',
      'true',
    );
    await waitFor(() =>
      expect(requestKeys(fetchMock)).toEqual([PERIODS, DASHBOARD_YTD, ADMIN_USERS_LIST]),
    );
  });

  it('/admin перенаправляет на /admin/users', async () => {
    renderApp('/admin', signedIn(ADMIN_SESSION));

    expect(await screen.findByRole('heading', { name: 'Администрирование' })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/admin/users');
  });
});

describe('выход', () => {
  it('Q. 204 → форма входа; повторный клик не шлёт второй запрос', async () => {
    let finish: () => void = () => undefined;
    const logout = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    renderApp('/dashboard', { ...signedIn(ADMIN_SESSION), logout });
    await waitForDashboard();

    const button = await openUserMenu();
    expect(screen.getByText('admin@nova.test')).toBeInTheDocument();
    expect(screen.getByText('Администратор')).toBeInTheDocument();
    fireEvent.click(button);
    fireEvent.click(button);
    await act(async () => finish());

    expect(await waitForLogin()).toBeInTheDocument();
    expect(logout).toHaveBeenCalledTimes(1);
    expect(window.location.pathname).toBe('/login');
    expect(screen.queryByLabelText('Код из письма')).not.toBeInTheDocument();
  });

  it('R. сетевая ошибка → пользователь остаётся, выход не объявлен успешным', async () => {
    const logout = vi.fn(async () => Promise.reject(new ApiError('network')));
    renderApp('/dashboard', { ...signedIn(USER_SESSION), logout });
    await waitForDashboard();

    fireEvent.click(await openUserMenu());

    expect(
      await screen.findByText('Выход не выполнен: не удалось связаться с сервером.'),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument();
    expect(window.location.pathname).toBe('/dashboard');
  });

  it('после выхода следующий вход не возвращает в прежний раздел', async () => {
    renderApp('/admin', { ...signedIn(ADMIN_SESSION), verifyCode: vi.fn(async () => ADMIN_SESSION) });
    await screen.findByRole('heading', { name: 'Администрирование' });

    fireEvent.click(await openUserMenu());
    await loginThroughForm('admin@nova.test');
    await waitForDashboard();

    expect(window.location.pathname).toBe('/dashboard');
  });

  it('после выхода /me снова 401: перезагрузка показывает вход', async () => {
    const getMe = vi.fn<AuthApi['getMe']>(async () => Promise.reject(authRequired()));
    renderApp('/dashboard', { getMe });

    expect(await waitForLogin()).toBeInTheDocument();
  });
});
