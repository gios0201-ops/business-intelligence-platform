import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../../App';
import { CSRF_HEADER } from '../../../api/client';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  requestKeys,
  stubApi,
  USER_SESSION,
  type RouteHandler,
} from '../../../test/auth';
import { dashboardPeriodCatalog, ytdDashboard } from '../../../test/fixtures/dashboard';
import { balanceOverview, UNCONFIRMED_BALANCE } from '../../../test/fixtures/openingBalance';
import { PERIODS_2026, PERIODS_2026_SEP_CLOSED } from '../../../test/fixtures/periods';

const LIST = 'GET /api/v1/admin/periods';
const LIST_2027 = 'GET /api/v1/admin/periods?year=2027';
/** Карточка начального остатка запрашивает остаток выбранного года. */
const BALANCE = 'GET /api/v1/admin/opening-balance?year=2026';
const BALANCE_2027 = 'GET /api/v1/admin/opening-balance?year=2027';
const CLOSE_SEP = 'POST /api/v1/admin/periods/FIN_FACT/2026-09/close';
const REOPEN_MAR = 'POST /api/v1/admin/periods/FIN_FACT/2026-03/reopen';
const CLOSE_SEP_HEADCOUNT = 'POST /api/v1/admin/periods/HEADCOUNT_FACT/2026-09/close';
const CLOSE_OCT = 'POST /api/v1/admin/periods/FIN_FACT/2026-10/close';
const DASHBOARD_YTD = 'GET /api/v1/dashboard?year=2026';
const CATALOG = 'GET /api/v1/periods';

vi.setConfig({ testTimeout: 20_000 });

/** В тестовом окружении `matchMedia` ни на что не отвечает «да» — это экран телефона. */
const narrowMatchMedia = window.matchMedia;

afterEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = narrowMatchMedia;
});

function useWideScreen() {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
}

function renderPeriods(
  routes: Record<string, RouteHandler> = {},
  { path = '/admin/periods', session = ADMIN_SESSION } = {},
) {
  window.history.replaceState(null, '', path);
  const fetchMock = stubApi({
    [LIST]: () => jsonResponse(PERIODS_2026),
    [BALANCE]: () => jsonResponse(balanceOverview(UNCONFIRMED_BALANCE)),
    ...routes,
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => session) })} />);
  return fetchMock;
}

/** Кнопка по тексту: `getByRole` с antd в jsdom слишком медленный. */
function button(label: string, container: ParentNode = document): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find(
    (element) => element.textContent?.trim() === label,
  );
  if (!found) {
    throw new Error(`button not found: ${label}`);
  }
  return found;
}

function action(label: string): HTMLButtonElement {
  const found = document.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
  if (!found) {
    throw new Error(`action not found: ${label}`);
  }
  return found;
}

function cell(period: string, dataset: 'fin_fact' | 'headcount_fact'): HTMLElement {
  const found = document.querySelector<HTMLElement>(`[data-testid="${period}:${dataset}"]`);
  if (!found) {
    throw new Error(`cell not found: ${period} ${dataset}`);
  }
  return found;
}

async function waitForTable() {
  await waitFor(() => expect(cell('2026-09', 'fin_fact')).toBeInTheDocument());
  // Карточка остатка загружается следом за таблицей: ждём её, чтобы порядок запросов был стабильным.
  await waitFor(() =>
    expect(document.querySelector('[data-testid="opening-balance"]')).toHaveTextContent('1 500 000,00'),
  );
}

async function dialog(): Promise<HTMLElement> {
  return waitFor(() => {
    const dialogs = Array.from(document.querySelectorAll<HTMLElement>('.ant-modal[role="dialog"], [role="dialog"]'));
    const last = dialogs[dialogs.length - 1];
    if (!last) {
      throw new Error('dialog not found');
    }
    return last;
  });
}

async function typeReason(modal: HTMLElement, label: string, value: string, okText: string) {
  fireEvent.change(within(modal).getByLabelText(label), { target: { value } });
  await waitFor(() => expect(button(okText, modal)).not.toBeDisabled());
}

describe('Периоды: доступ и таблица', () => {
  it('USER не видит раздел и действий: «Нет доступа» без запросов к Admin API', async () => {
    const fetchMock = renderPeriods({}, { session: USER_SESSION });

    expect(await screen.findByText('У вашей учётной записи нет доступа к этому разделу.')).toBeInTheDocument();
    expect(screen.queryByText('Периоды')).not.toBeInTheDocument();
    expect(document.querySelector('button[aria-label^="Закрыть"]')).toBeNull();
    // Запрос оболочки за датой актуализации не в счёт: разделы его не делают (2.5G).
    expect(requestKeys(fetchMock)).toEqual([]);
  });

  it('ADMIN видит вкладку «Периоды» и переходит в раздел', async () => {
    renderPeriods(
      {
        'GET /api/v1/admin/users?limit=50&offset=0': () =>
          jsonResponse({ items: [], total: 0, limit: 50, offset: 0 }),
      },
      { path: '/admin/users' },
    );

    fireEvent.click(await screen.findByText('Периоды'));

    await waitForTable();
    expect(window.location.pathname).toBe('/admin/periods');
  });

  it('статусы показаны по-русски, действия — только там, где их разрешил backend', async () => {
    renderPeriods();
    await waitForTable();

    expect(cell('2026-01', 'fin_fact')).toHaveTextContent('Закрыт');
    expect(cell('2026-01', 'fin_fact')).toHaveTextContent('Переоткрыть');
    expect(cell('2026-09', 'fin_fact')).toHaveTextContent('Открыт');
    expect(cell('2026-09', 'fin_fact')).toHaveTextContent('Закрыть');
    expect(cell('2026-11', 'fin_fact')).toHaveTextContent('Нет данных');
    expect(cell('2026-11', 'fin_fact')).toHaveTextContent('Откроется после применения загрузки');
    expect(within(cell('2026-11', 'fin_fact')).queryByRole('button')).toBeNull();
    expect(cell('2026-10', 'headcount_fact')).toHaveTextContent('Нет данных');
    expect(document.body).not.toHaveTextContent(/NO_DATA|CLOSED|OPEN\b/);

    // Октябрь открыт, но сентябрь ещё не закрыт: закрыть можно, итог от этого не изменится.
    expect(cell('2026-10', 'fin_fact')).toHaveTextContent('Закрыты не все предыдущие месяцы');
    expect(cell('2026-09', 'fin_fact')).not.toHaveTextContent('Закрыты не все предыдущие месяцы');

    expect(screen.getByText('Итог с начала года (финансовый факт): январь–август 2026')).toBeInTheDocument();
    expect(screen.getByText('Средняя фактическая численность: январь–август 2026')).toBeInTheDocument();
  });

  it('телефон: одна колонка «Месяц», наборы подписаны внутри строки', async () => {
    renderPeriods();
    await waitForTable();

    const headers = Array.from(document.querySelectorAll('thead th')).map((th) => th.textContent);
    expect(headers).toEqual(['Месяц']);
    const row = cell('2026-09', 'fin_fact').closest('tr') as HTMLElement;
    expect(row).toHaveTextContent('Финансовый факт');
    expect(row).toHaveTextContent('Численность');
    expect(document.querySelector('.ant-table-content')?.getAttribute('style') ?? '').not.toMatch(/overflow-x/);
  });

  it('компьютер: колонки «Месяц», «Финансовый факт», «Численность»', async () => {
    useWideScreen();
    renderPeriods();
    await waitForTable();

    const headers = Array.from(document.querySelectorAll('thead th')).map((th) => th.textContent);
    expect(headers).toEqual(['Месяц', 'Финансовый факт', 'Численность']);
  });

  it('выбор года уходит в запрос и в адрес', async () => {
    const fetchMock = renderPeriods({
      [LIST_2027]: () => jsonResponse({ ...PERIODS_2026, year: 2027, items: [] }),
      [BALANCE_2027]: () => jsonResponse(balanceOverview(null, 2027)),
    });
    await waitForTable();

    fireEvent.mouseDown(screen.getByLabelText('Год').closest('.ant-select') as HTMLElement);
    const option = await waitFor(() => {
      const found = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option')).find(
        (element) => element.textContent === '2027',
      );
      if (!found) {
        throw new Error('year option not found');
      }
      return found;
    });
    fireEvent.click(option);

    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, LIST_2027, BALANCE_2027]));
    expect(window.location.search).toBe('?year=2027');
    expect(await screen.findByText('Нет месяцев в календаре этого года')).toBeInTheDocument();
  });
});

describe('Периоды: закрытие', () => {
  it('окно закрытия: период, данные, переход статуса, предупреждение и последствие', async () => {
    renderPeriods();
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, финансовый факт'));
    const modal = await dialog();

    expect(modal).toHaveTextContent('Закрыть период?');
    expect(modal).toHaveTextContent('Сентябрь 2026');
    expect(modal).toHaveTextContent('Финансовый факт');
    expect(modal).toHaveTextContent('Открыт→Закрыт');
    expect(modal).toHaveTextContent('После закрытия данные месяца считаются окончательными');
    expect(modal).toHaveTextContent(
      'После закрытия сентября 2026 итог с начала года будет включать январь–сентябрь 2026 (сейчас — январь–август 2026).',
    );
  });

  it('без причины подтверждение недоступно; пробелы не считаются причиной', async () => {
    renderPeriods();
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, финансовый факт'));
    const modal = await dialog();

    expect(button('Закрыть период', modal)).toBeDisabled();
    expect(modal).toHaveTextContent('Укажите причину');
    fireEvent.change(within(modal).getByLabelText('Причина закрытия'), { target: { value: '   ' } });
    expect(button('Закрыть период', modal)).toBeDisabled();
    expect(within(modal).getByLabelText('Причина закрытия')).toHaveAttribute('maxlength', '500');
  });

  it('отмена закрывает окно без запроса', async () => {
    const fetchMock = renderPeriods();
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, финансовый факт'));
    const modal = await dialog();
    fireEvent.click(button('Отмена', modal));

    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE]);
  });

  it('успех: причина и CSRF-заголовок уходят в backend, таблица перечитывается', async () => {
    let lists = 0;
    const close = vi.fn<RouteHandler>(() =>
      jsonResponse({
        dataset_type: 'FIN_FACT',
        period: '2026-09',
        from_status: 'OPEN',
        to_status: 'CLOSED',
        changed: true,
      }),
    );
    const fetchMock = renderPeriods({
      [LIST]: () => jsonResponse(lists++ === 0 ? PERIODS_2026 : PERIODS_2026_SEP_CLOSED),
      [CLOSE_SEP]: close,
    });
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, финансовый факт'));
    const modal = await dialog();
    await typeReason(modal, 'Причина закрытия', '  Сентябрь сверен  ', 'Закрыть период');
    fireEvent.click(button('Закрыть период', modal));

    expect(await screen.findByText('Сентябрь 2026 · финансовый факт: период закрыт.')).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    const init = close.mock.calls[0]?.[0];
    expect(JSON.parse(String(init?.body))).toEqual({ reason: 'Сентябрь сверен' });
    expect(new Headers(init?.headers).get(CSRF_HEADER)).toBe('1');
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, CLOSE_SEP, LIST]));
    await waitFor(() => expect(cell('2026-09', 'fin_fact')).toHaveTextContent('Закрыт'));
    expect(screen.getByText('Итог с начала года (финансовый факт): январь–сентябрь 2026')).toBeInTheDocument();
  });

  it('закрытие вне очереди: предупреждение называет первый незакрытый месяц', async () => {
    renderPeriods();
    await waitForTable();

    fireEvent.click(action('Закрыть: Октябрь 2026, финансовый факт'));
    const modal = await dialog();

    expect(modal).toHaveTextContent('Итог с начала года не изменится: январь–август 2026.');
    expect(modal).toHaveTextContent(
      'Октябрь 2026 войдёт в итог только после закрытия всех предыдущих месяцев (первый незакрытый — сентябрь 2026)',
    );
    expect(modal.querySelector('.ant-alert-warning')).not.toBeNull();
  });

  it('численность: последствие — для средней фактической численности', async () => {
    renderPeriods();
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, численность'));
    const modal = await dialog();

    expect(modal).toHaveTextContent('Численность');
    expect(modal).toHaveTextContent(
      'После закрытия сентября 2026 средняя фактическая численность будет считаться за январь–сентябрь 2026 (сейчас — январь–август 2026).',
    );
  });

  it('ошибка backend: понятный текст в окне, таблица перечитывается при конфликте статуса', async () => {
    const fetchMock = renderPeriods({
      [CLOSE_OCT]: () =>
        jsonResponse(
          { error: { code: 'PERIOD_STATUS_CONFLICT', message: 'Period status does not allow this operation' } },
          409,
        ),
    });
    await waitForTable();

    fireEvent.click(action('Закрыть: Октябрь 2026, финансовый факт'));
    const modal = await dialog();
    await typeReason(modal, 'Причина закрытия', 'проверка', 'Закрыть период');
    fireEvent.click(button('Закрыть период', modal));

    expect(await within(modal).findByText(/возможно, его уже изменил другой администратор/)).toBeInTheDocument();
    expect(modal).not.toHaveTextContent('PERIOD_STATUS_CONFLICT');
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, CLOSE_OCT, LIST]));
    expect(document.querySelector('.ant-modal')).not.toBeNull();
  });

  it('сбой сервера: окно остаётся открытым с причиной для повтора', async () => {
    const fetchMock = renderPeriods({
      [CLOSE_SEP_HEADCOUNT]: () =>
        jsonResponse({ error: { code: 'INTERNAL_ERROR', message: 'Internal server error' } }, 500),
    });
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, численность'));
    const modal = await dialog();
    await typeReason(modal, 'Причина закрытия', 'проверка', 'Закрыть период');
    fireEvent.click(button('Закрыть период', modal));

    await waitFor(() => expect(modal.querySelector('.ant-alert-error')).not.toBeNull());
    expect(within(modal).getByLabelText('Причина закрытия')).toHaveValue('проверка');
    expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, CLOSE_SEP_HEADCOUNT]);
  });
});

describe('Периоды: переоткрытие', () => {
  it('окно переоткрытия: CLOSED → OPEN, предупреждение и месяцы, выпадающие из итога', async () => {
    renderPeriods();
    await waitForTable();

    fireEvent.click(action('Переоткрыть: Март 2026, финансовый факт'));
    const modal = await dialog();

    expect(modal).toHaveTextContent('Переоткрыть период?');
    expect(modal).toHaveTextContent('Март 2026');
    expect(modal).toHaveTextContent('Закрыт→Открыт');
    expect(modal).toHaveTextContent('Итоговые показатели могут измениться');
    expect(modal).toHaveTextContent(
      'После переоткрытия марта 2026 итог с начала года будет включать январь–февраль 2026 (сейчас — январь–август 2026): итог с начала года считается только по непрерывной цепочке закрытых месяцев с января.',
    );
    expect(modal).toHaveTextContent(
      'Месяцы апрель–август 2026 останутся закрытыми, но выпадут из итога, пока март 2026 снова не закроют.',
    );
    expect(button('Переоткрыть период', modal)).toBeDisabled();
  });

  it('успех: причина обязательна, запрос уходит, таблица перечитывается', async () => {
    const reopen = vi.fn<RouteHandler>(() =>
      jsonResponse({
        dataset_type: 'FIN_FACT',
        period: '2026-03',
        from_status: 'CLOSED',
        to_status: 'OPEN',
        changed: true,
      }),
    );
    const fetchMock = renderPeriods({ [REOPEN_MAR]: reopen });
    await waitForTable();

    fireEvent.click(action('Переоткрыть: Март 2026, финансовый факт'));
    const modal = await dialog();
    await typeReason(modal, 'Причина переоткрытия', 'Нашли ошибку', 'Переоткрыть период');
    fireEvent.click(button('Переоткрыть период', modal));

    expect(await screen.findByText('Март 2026 · финансовый факт: период переоткрыт.')).toBeInTheDocument();
    expect(JSON.parse(String(reopen.mock.calls[0]?.[0]?.body))).toEqual({ reason: 'Нашли ошибку' });
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, REOPEN_MAR, LIST]));
  });

  it('статус уже изменён другим администратором: сообщение без ошибки', async () => {
    renderPeriods({
      [REOPEN_MAR]: () =>
        jsonResponse({
          dataset_type: 'FIN_FACT',
          period: '2026-03',
          from_status: 'OPEN',
          to_status: 'OPEN',
          changed: false,
        }),
    });
    await waitForTable();

    fireEvent.click(action('Переоткрыть: Март 2026, финансовый факт'));
    const modal = await dialog();
    await typeReason(modal, 'Причина переоткрытия', 'повтор', 'Переоткрыть период');
    fireEvent.click(button('Переоткрыть период', modal));

    expect(
      await screen.findByText('Март 2026 · финансовый факт: статус не изменился — период уже открыт.'),
    ).toBeInTheDocument();
  });
});

describe('Периоды и Dashboard', () => {
  it('после закрытия Dashboard запрашивает данные заново: кеша ответов нет', async () => {
    const fetchMock = renderPeriods({
      [CLOSE_SEP]: () =>
        jsonResponse({
          dataset_type: 'FIN_FACT',
          period: '2026-09',
          from_status: 'OPEN',
          to_status: 'CLOSED',
          changed: true,
        }),
      [CATALOG]: () => jsonResponse(dashboardPeriodCatalog),
      [DASHBOARD_YTD]: () => jsonResponse(ytdDashboard),
    });
    await waitForTable();

    fireEvent.click(action('Закрыть: Сентябрь 2026, финансовый факт'));
    const modal = await dialog();
    await typeReason(modal, 'Причина закрытия', 'сверено', 'Закрыть период');
    fireEvent.click(button('Закрыть период', modal));
    await screen.findByText('Сентябрь 2026 · финансовый факт: период закрыт.');

    fireEvent.click(screen.getAllByRole('menuitem', { name: 'Dashboard' })[0] as HTMLElement);

    await waitFor(() =>
      expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, CLOSE_SEP, LIST, CATALOG, DASHBOARD_YTD]),
    );
  });
});
