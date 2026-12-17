// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../App';
import type { AdminUser } from '../../api/types';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  requestKeys,
  stubApi,
  type RouteHandler,
} from '../../test/auth';

// Список по умолчанию — только активные пользователи (2.5F), поэтому в запросе есть active=true.
const LIST = 'GET /api/v1/admin/users?limit=50&offset=0&active=true';
const LIST_ALL = 'GET /api/v1/admin/users?limit=50&offset=0';
const LIST_INACTIVE = 'GET /api/v1/admin/users?limit=50&offset=0&active=false';
const CREATE = 'POST /api/v1/admin/users';

const SELF: AdminUser = {
  id: 1,
  email: ADMIN_SESSION.user.email,
  full_name: ADMIN_SESSION.user.full_name,
  is_active: true,
  roles: ['ADMIN'],
  created_at: '2026-09-01T09:00:00Z',
  last_login_at: '2026-09-14T08:00:00Z',
};
const MEMBER: AdminUser = {
  id: 2,
  email: 'user@nova.test',
  full_name: null,
  is_active: true,
  roles: ['USER'],
  created_at: '2026-09-02T09:00:00Z',
  last_login_at: null,
};
const DISABLED: AdminUser = {
  id: 3,
  email: 'guest@nova.test',
  full_name: 'Отключённый Пользователь',
  is_active: false,
  roles: [],
  created_at: '2026-09-03T09:00:00Z',
  last_login_at: null,
};

function page(items: AdminUser[]) {
  return jsonResponse({ items, total: items.length, limit: 50, offset: 0 });
}

function errorBody(code: string, status: number) {
  return jsonResponse({ error: { code, message: 'technical message' } }, status);
}

function renderUsers(routes: Record<string, RouteHandler> = {}, items = [SELF, MEMBER, DISABLED]) {
  window.history.replaceState(null, '', '/admin/users');
  const fetchMock = stubApi({ [LIST]: () => page(items), ...routes });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => ADMIN_SESSION) })} />);
  return fetchMock;
}

function row(text: string): HTMLElement {
  return screen.getByText(text).closest('tr') as HTMLElement;
}

/**
 * Кнопка по тексту без `getByRole`: проверка видимости через getComputedStyle по сотням правил
 * CSS-in-JS antd в jsdom занимает секунды на каждый запрос.
 */
function buttonIn(container: HTMLElement, label: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll('button')).find(
    (element) => element.textContent?.trim() === label,
  );
  if (!button) {
    throw new Error(`button not found: ${label}`);
  }
  return button;
}

async function openDialog(): Promise<HTMLElement> {
  return waitFor(() => {
    const dialogs = Array.from(document.querySelectorAll<HTMLElement>('.ant-modal[role="dialog"], [role="dialog"]'));
    const visible = dialogs.filter((dialog) => !dialog.closest('.ant-modal-wrap[style*="display: none"]'));
    const last = visible[visible.length - 1];
    if (!last) {
      throw new Error('dialog not found');
    }
    return last;
  });
}

/** Выбор значения в фильтре статуса: пункт списка, а не подпись выбранного значения. */
async function chooseStatus(label: string): Promise<void> {
  const input = screen.getByLabelText('Статус');
  const select = input.closest('.ant-select') ?? input;
  fireEvent.mouseDown(select);
  const option = await waitFor(() => {
    const found = document.querySelector(`.ant-select-item-option[title="${label}"]`);
    if (!(found instanceof HTMLElement)) {
      throw new Error(`пункт «${label}» не найден`);
    }
    return found;
  });
  fireEvent.click(option);
}

async function waitForTable() {
  // Первый тест файла рендерит таблицу antd «холодной»: при полном параллельном прогоне это
  // дольше стандартной секунды `findBy*`, хотя в одиночку файл проходит.
  await screen.findByText(SELF.email, {}, { timeout: 5_000 });
}

function bodyOf(fetchMock: ReturnType<typeof stubApi>, key: string): unknown {
  const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method ?? 'GET'} ${String(input)}` === key);
  return JSON.parse(String(call?.[1]?.body));
}

// Сценарии с модальными окнами antd в jsdom дольше стандартных 5 секунд.
vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
});



describe('Пользователи: список', () => {
  it('D/E. ADMIN видит таблицу: роли, статусы, собственная запись', async () => {
    const fetchMock = renderUsers();
    await waitForTable();

    expect(screen.getByRole('heading', { name: 'Администрирование' })).toBeInTheDocument();
    expect(within(row(SELF.email)).getByText('Администратор')).toBeInTheDocument();
    expect(within(row(SELF.email)).getByText('вы')).toBeInTheDocument();
    expect(within(row(MEMBER.email)).getByText('Пользователь')).toBeInTheDocument();
    expect(within(row(MEMBER.email)).getByText('Активен')).toBeInTheDocument();
    expect(within(row(DISABLED.email)).getByText('Отключён')).toBeInTheDocument();
    expect(within(row(DISABLED.email)).getByText('Нет ролей')).toBeInTheDocument();
    expect(screen.queryByText(/USER|ADMIN/)).not.toBeInTheDocument();
    expect(requestKeys(fetchMock)).toEqual([LIST]);
  });

  it('2.5F. по умолчанию открывается рабочий список: запрос только активных', async () => {
    const fetchMock = renderUsers();
    await waitForTable();

    expect(requestKeys(fetchMock)).toEqual([LIST]);
    expect(requestKeys(fetchMock)[0]).toContain('active=true');
  });

  it('2.5F. фильтры «Отключённые» и «Все» переключают запрос', async () => {
    const fetchMock = renderUsers({
      [LIST_INACTIVE]: () => page([DISABLED]),
      [LIST_ALL]: () => page([SELF, MEMBER, DISABLED]),
    });
    await waitForTable();

    await chooseStatus('Отключённые');
    await waitFor(() => expect(requestKeys(fetchMock)).toContain(LIST_INACTIVE));

    await chooseStatus('Все');
    await waitFor(() => expect(requestKeys(fetchMock)).toContain(LIST_ALL));
  });

  it('2.5F. действие зависит от состояния: «Отключить» у активного, «Восстановить» у отключённого', async () => {
    renderUsers();
    await waitForTable();

    expect(buttonIn(row(MEMBER.email), 'Отключить')).toBeInTheDocument();
    expect(buttonIn(row(DISABLED.email), 'Восстановить')).toBeInTheDocument();
  });

  it('2.5F. собственную запись отключить нельзя: действие заблокировано', async () => {
    renderUsers();
    await waitForTable();

    expect(buttonIn(row(SELF.email), 'Отключить')).toBeDisabled();
  });

  it('пустой список и ошибка загрузки с повтором', async () => {
    let calls = 0;
    renderUsers({ [LIST]: () => (++calls === 1 ? errorBody('INTERNAL_ERROR', 500) : page([])) });

    expect(await screen.findByText('Не удалось загрузить список пользователей')).toBeInTheDocument();
    fireEvent.click(buttonIn(document.body, 'Повторить'));

    expect(await screen.findByText('Активных пользователей нет')).toBeInTheDocument();
  });

  it('401 при загрузке списка → вход, 403 → «Нет доступа»', async () => {
    renderUsers({ [LIST]: () => errorBody('AUTH_REQUIRED', 401) });
    expect(await screen.findByText('Сессия завершена. Войдите снова.')).toBeInTheDocument();
  });

  it('403 при загрузке списка → «Нет доступа»', async () => {
    renderUsers({ [LIST]: () => errorBody('FORBIDDEN', 403) });
    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
  });
});

describe('Пользователи: заведение', () => {
  async function openCreate() {
    await waitForTable();
    fireEvent.click(buttonIn(document.body, 'Добавить пользователя'));
    return openDialog();
  }

  it('F/G. новый пользователь с ролью USER по умолчанию; список обновляется', async () => {
    let lists = 0;
    const fetchMock = renderUsers({
      [LIST]: () => page(++lists === 1 ? [SELF] : [SELF, MEMBER]),
      [CREATE]: () => jsonResponse(MEMBER, 201),
    });
    const dialog = await openCreate();

    expect(within(dialog).getByRole('checkbox', { name: 'Пользователь' })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: 'Администратор' })).not.toBeChecked();
    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value: ' User@NOVA.test ' } });
    fireEvent.change(within(dialog).getByLabelText('Имя'), { target: { value: '  Иван Тестов ' } });
    fireEvent.click(buttonIn(dialog, 'Добавить'));

    expect(
      await screen.findByText('Пользователь создан. Он сможет войти по коду на email.'),
    ).toBeInTheDocument();
    expect(bodyOf(fetchMock, CREATE)).toEqual({
      email: 'user@nova.test',
      full_name: 'Иван Тестов',
      roles: ['USER'],
    });
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, CREATE, LIST]));
    expect(await screen.findByText(MEMBER.email)).toBeInTheDocument();
    expect(screen.queryByText(/письмо отправлено|код отправлен/i)).not.toBeInTheDocument();
  });

  it.each([
    ['user@example.com', 'Можно завести только адрес в доменах demo.test, nova.test, team.test'],
    ['user@nova.test.evil.com', 'Можно завести только адрес в доменах demo.test, nova.test, team.test'],
    ['not-an-email', 'Введите корректный email'],
  ])('H. %j отклоняется до запроса', async (value, text) => {
    const fetchMock = renderUsers();
    const dialog = await openCreate();

    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value } });
    fireEvent.click(buttonIn(dialog, 'Добавить'));

    expect(await within(dialog).findByText(text)).toBeInTheDocument();
    expect(requestKeys(fetchMock)).toEqual([LIST]);
  });

  it('I. существующий email — ошибка у поля, форма остаётся открытой', async () => {
    renderUsers({ [CREATE]: () => errorBody('USER_ALREADY_EXISTS', 409) });
    const dialog = await openCreate();

    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value: MEMBER.email } });
    fireEvent.click(buttonIn(dialog, 'Добавить'));

    expect(
      await within(dialog).findByText('Пользователь с таким email уже существует'),
    ).toBeInTheDocument();
    expect(await openDialog()).toBeInTheDocument();
    expect(screen.queryByText('USER_ALREADY_EXISTS')).not.toBeInTheDocument();
  });

  it('домен, отклонённый backend, показывается у поля', async () => {
    renderUsers({ [CREATE]: () => errorBody('EMAIL_DOMAIN_NOT_ALLOWED', 400) });
    const dialog = await openCreate();

    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value: 'new@demo.test' } });
    fireEvent.click(buttonIn(dialog, 'Добавить'));

    expect(
      await within(dialog).findByText('Можно завести только адрес в доменах demo.test, nova.test, team.test'),
    ).toBeInTheDocument();
  });
});

describe('Пользователи: изменение', () => {
  async function openEdit(email: string) {
    await waitForTable();
    fireEvent.click(buttonIn(row(email), 'Изменить'));
    return openDialog();
  }

  it('J. имя: отправляется только изменённое поле, email только для чтения', async () => {
    const key = `PATCH /api/v1/admin/users/${MEMBER.id}`;
    const fetchMock = renderUsers({ [key]: () => jsonResponse({ ...MEMBER, full_name: 'Новое Имя' }) });
    const dialog = await openEdit(MEMBER.email);

    expect(within(dialog).getByLabelText('Email')).toHaveAttribute('readonly');
    expect(buttonIn(dialog, 'Сохранить')).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText('Имя'), { target: { value: 'Новое Имя' } });
    fireEvent.click(buttonIn(dialog, 'Сохранить'));

    expect(await screen.findByText('Изменения сохранены')).toBeInTheDocument();
    expect(bodyOf(fetchMock, key)).toEqual({ full_name: 'Новое Имя' });
  });

  it('K. роли: USER → USER + ADMIN', async () => {
    const key = `PATCH /api/v1/admin/users/${MEMBER.id}`;
    const fetchMock = renderUsers({ [key]: () => jsonResponse({ ...MEMBER, roles: ['ADMIN', 'USER'] }) });
    const dialog = await openEdit(MEMBER.email);

    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'Администратор' }));
    fireEvent.click(buttonIn(dialog, 'Сохранить'));

    await screen.findByText('Изменения сохранены');
    expect(bodyOf(fetchMock, key)).toEqual({ roles: ['USER', 'ADMIN'] });
  });

  it('L. отключение — только после подтверждения', async () => {
    const key = `PATCH /api/v1/admin/users/${MEMBER.id}`;
    const fetchMock = renderUsers({ [key]: () => jsonResponse({ ...MEMBER, is_active: false }) });
    await waitForTable();

    fireEvent.click(buttonIn(row(MEMBER.email), 'Отключить'));
    let confirm = await openDialog();
    expect(within(confirm).getByText(/потеряет доступ к BI/)).toBeInTheDocument();
    expect(within(confirm).getByText(/записи аудита сохранятся/)).toBeInTheDocument();
    fireEvent.click(buttonIn(confirm, 'Отмена'));
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST]));
    expect(within(row(MEMBER.email)).getByText('Активен')).toBeInTheDocument();

    const cancelled = confirm;
    fireEvent.click(buttonIn(row(MEMBER.email), 'Отключить'));
    confirm = await waitFor(async () => {
      const next = await openDialog();
      expect(next).not.toBe(cancelled);
      return next;
    });
    fireEvent.click(buttonIn(confirm, 'Отключить'));

    expect(await screen.findByText('Пользователь отключён, его сессии завершены.')).toBeInTheDocument();
    expect(bodyOf(fetchMock, key)).toEqual({ is_active: false });
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, key, LIST]));
  });

  it('M. восстановление отключённого пользователя', async () => {
    const key = `PATCH /api/v1/admin/users/${DISABLED.id}`;
    const fetchMock = renderUsers({ [key]: () => jsonResponse({ ...DISABLED, is_active: true }) });
    await waitForTable();

    fireEvent.click(buttonIn(row(DISABLED.email), 'Восстановить'));

    expect(
      await screen.findByText('Пользователь включён. Для работы ему нужно войти по коду заново.'),
    ).toBeInTheDocument();
    expect(bodyOf(fetchMock, key)).toEqual({ is_active: true });
  });

  it('N/O. собственную запись нельзя отключить и лишить роли ADMIN; имя менять можно', async () => {
    const key = `PATCH /api/v1/admin/users/${SELF.id}`;
    const fetchMock = renderUsers({ [key]: () => jsonResponse({ ...SELF, full_name: 'Другое Имя' }) });
    await waitForTable();

    expect(buttonIn(row(SELF.email), 'Отключить')).toBeDisabled();
    const dialog = await openEdit(SELF.email);
    expect(within(dialog).getByRole('checkbox', { name: 'Администратор' })).toBeDisabled();
    expect(within(dialog).getByRole('switch', { name: 'Активен' })).toBeDisabled();

    fireEvent.change(within(dialog).getByLabelText('Имя'), { target: { value: 'Другое Имя' } });
    fireEvent.click(buttonIn(dialog, 'Сохранить'));

    await screen.findByText('Изменения сохранены');
    expect(bodyOf(fetchMock, key)).toEqual({ full_name: 'Другое Имя' });
    // Меню пользователя показывает новое имя без повторного /me.
    fireEvent.click(document.querySelector('button[aria-label="Меню пользователя"]') as HTMLElement);
    expect(await screen.findByText('Другое Имя', { selector: '.ant-popover *' })).toBeInTheDocument();
  });

  it('P. LAST_ACTIVE_ADMIN_REQUIRED — понятный текст без кода', async () => {
    const other: AdminUser = { ...MEMBER, roles: ['ADMIN'] };
    const key = `PATCH /api/v1/admin/users/${other.id}`;
    renderUsers({ [key]: () => errorBody('LAST_ACTIVE_ADMIN_REQUIRED', 409) }, [SELF, other]);
    const dialog = await openEdit(other.email);

    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'Администратор' }));
    fireEvent.click(within(dialog).getByRole('checkbox', { name: 'Пользователь' }));
    fireEvent.click(buttonIn(dialog, 'Сохранить'));

    expect(
      await within(dialog).findByText('В системе должен оставаться хотя бы один активный администратор.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/LAST_ACTIVE_ADMIN_REQUIRED|technical message/)).not.toBeInTheDocument();
  });

  it('Q. CSRF_FAILED — просьба обновить страницу, без автоматического повтора', async () => {
    const key = `PATCH /api/v1/admin/users/${DISABLED.id}`;
    const fetchMock = renderUsers({ [key]: () => errorBody('CSRF_FAILED', 403) });
    await waitForTable();

    fireEvent.click(buttonIn(row(DISABLED.email), 'Восстановить'));

    expect(
      await screen.findByText('Не удалось подтвердить безопасность запроса. Обновите страницу и повторите.'),
    ).toBeInTheDocument();
    expect(requestKeys(fetchMock).filter((item) => item === key)).toHaveLength(1);
    // CSRF_FAILED — не «Нет доступа» и не выход.
    expect(screen.queryByText('У вашей учётной записи нет доступа к этому разделу.')).not.toBeInTheDocument();
    expect(screen.getByText(MEMBER.email)).toBeInTheDocument();
  });
});
