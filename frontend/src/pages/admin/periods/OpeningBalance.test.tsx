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
import {
  balanceOverview,
  CONFIRMED_BALANCE,
  confirmResult,
  UNCONFIRMED_BALANCE,
} from '../../../test/fixtures/openingBalance';
import { PERIODS_2026 } from '../../../test/fixtures/periods';

const LIST = 'GET /api/v1/admin/periods';
const BALANCE = 'GET /api/v1/admin/opening-balance?year=2026';
const CONFIRM = 'POST /api/v1/admin/opening-balance/confirm';

vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPage(routes: Record<string, RouteHandler> = {}, session = ADMIN_SESSION) {
  window.history.replaceState(null, '', '/admin/periods');
  const fetchMock = stubApi({
    [LIST]: () => jsonResponse(PERIODS_2026),
    [BALANCE]: () => jsonResponse(balanceOverview(UNCONFIRMED_BALANCE)),
    ...routes,
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => session) })} />);
  return fetchMock;
}

function card(): HTMLElement {
  const found = document.querySelector<HTMLElement>('[data-testid="opening-balance"]');
  if (!found) {
    throw new Error('opening balance card not found');
  }
  return found;
}

async function waitForCard(text: string | RegExp = /1 500 000,00/) {
  // Первый тест файла грузит admin-чанк и рендерит страницу «холодной»: при полном параллельном
  // прогоне это дольше стандартной секунды `waitFor`, хотя в одиночку файл проходит.
  await waitFor(() => expect(card()).toHaveTextContent(text), { timeout: 5_000 });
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
    const found = document.querySelector<HTMLElement>('.ant-modal');
    if (!found) {
      throw new Error('dialog not found');
    }
    return found;
  });
}

async function openDialog(): Promise<HTMLElement> {
  fireEvent.click(within(card()).getByLabelText('Подтвердить начальный остаток'));
  return dialog();
}

async function typeReason(modal: HTMLElement, value: string) {
  fireEvent.change(within(modal).getByLabelText('Причина или комментарий'), { target: { value } });
  await waitFor(() => expect(button('Подтвердить', modal)).not.toBeDisabled());
}

describe('Начальный остаток: карточка', () => {
  it('показывает дату, точную сумму, статус и загрузку; кнопка — только пока не подтверждён', async () => {
    renderPage();
    await waitForCard();

    const text = card();
    expect(text).toHaveTextContent('Начальный остаток на 01.01.2026');
    expect(text).toHaveTextContent('1 500 000,00 ₽');
    expect(text).toHaveTextContent('(1,50 млн ₽)');
    expect(text).toHaveTextContent('Не подтверждён');
    expect(text).toHaveTextContent('№ 5, версия 1 · Остаток 2026.xlsx');
    expect(text).not.toHaveTextContent('Источник'); // source_ref пуст — строки нет
    expect(within(card()).getByLabelText('Подтвердить начальный остаток')).toBeInTheDocument();
  });

  it('подтверждённый остаток: без кнопки, с тем, кто, когда и почему подтвердил', async () => {
    renderPage({ [BALANCE]: () => jsonResponse(balanceOverview(CONFIRMED_BALANCE)) });
    await waitForCard('Подтверждён');

    expect(card()).toHaveTextContent('admin@example.test');
    expect(card()).toHaveTextContent('Сверено с файлом экономистов');
    expect(within(card()).queryByLabelText('Подтвердить начальный остаток')).toBeNull();
  });

  it('года без остатка: понятный текст и без кнопки', async () => {
    renderPage({ [BALANCE]: () => jsonResponse(balanceOverview(null)) });
    await waitForCard('Начальный остаток за этот год не загружен.');

    expect(within(card()).queryByRole('button')).toBeNull();
  });

  it('неподтверждённый остаток: заметное предупреждение о необходимости подтверждения (2.5A)', async () => {
    renderPage();
    await waitForCard();

    const notice = within(card()).getByTestId('opening-balance-unconfirmed');
    expect(notice).toHaveTextContent('Начальный остаток требует подтверждения');
    expect(notice).toHaveTextContent('не проверено администратором');
  });

  it('подтверждённый остаток: предупреждения нет', async () => {
    renderPage({ [BALANCE]: () => jsonResponse(balanceOverview(CONFIRMED_BALANCE)) });
    await waitForCard('Подтверждён');

    expect(within(card()).queryByTestId('opening-balance-unconfirmed')).toBeNull();
  });

  it('остатка нет: ложного предупреждения о подтверждении не показывается', async () => {
    renderPage({ [BALANCE]: () => jsonResponse(balanceOverview(null)) });
    await waitForCard('Начальный остаток за этот год не загружен.');

    expect(within(card()).queryByTestId('opening-balance-unconfirmed')).toBeNull();
    expect(card()).not.toHaveTextContent('требует подтверждения');
  });

  it('USER не видит раздел и не запрашивает остаток', async () => {
    const fetchMock = renderPage({}, USER_SESSION);

    expect(await screen.findByText('У вашей учётной записи нет доступа к этому разделу.')).toBeInTheDocument();
    // Запрос оболочки за датой актуализации не в счёт: разделы его не делают (2.5G).
    expect(requestKeys(fetchMock)).toEqual([]);
  });
});

describe('Начальный остаток: подтверждение', () => {
  it('окно: дата, сумма, загрузка, предупреждение; без причины подтвердить нельзя', async () => {
    renderPage();
    await waitForCard();

    const modal = await openDialog();

    expect(modal).toHaveTextContent('Подтвердить начальный остаток?');
    expect(modal).toHaveTextContent('01.01.2026');
    expect(modal).toHaveTextContent('1 500 000,00 ₽');
    expect(modal).toHaveTextContent('№ 5, версия 1');
    expect(modal).toHaveTextContent(
      'Подтверждение фиксирует текущее значение как проверенное. Новая загрузка потребует повторного подтверждения.',
    );
    expect(button('Подтвердить', modal)).toBeDisabled();
    fireEvent.change(within(modal).getByLabelText('Причина или комментарий'), { target: { value: '   ' } });
    expect(button('Подтвердить', modal)).toBeDisabled();
    expect(within(modal).getByLabelText('Причина или комментарий')).toHaveAttribute('maxlength', '500');
  });

  it('отмена закрывает окно без запроса', async () => {
    const fetchMock = renderPage();
    await waitForCard();

    const modal = await openDialog();
    fireEvent.click(button('Отмена', modal));

    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE]);
  });

  it('успех: загрузка и причина уходят с CSRF, карточка обновляется без перезагрузки', async () => {
    const confirm = vi.fn<RouteHandler>(() => jsonResponse(confirmResult(CONFIRMED_BALANCE)));
    const fetchMock = renderPage({ [CONFIRM]: confirm });
    await waitForCard();

    const modal = await openDialog();
    await typeReason(modal, '  Сверено с файлом экономистов  ');
    fireEvent.click(button('Подтвердить', modal));

    expect(await screen.findByText('Начальный остаток на 01.01.2026 подтверждён.')).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    const init = confirm.mock.calls[0]?.[0];
    expect(JSON.parse(String(init?.body))).toEqual({ batch_id: 5, reason: 'Сверено с файлом экономистов' });
    expect(new Headers(init?.headers).get(CSRF_HEADER)).toBe('1');
    expect(card()).toHaveTextContent('Подтверждён');
    expect(within(card()).queryByLabelText('Подтвердить начальный остаток')).toBeNull();
    expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, CONFIRM]);
  });

  it('уже подтверждён другим администратором: сообщение без ошибки', async () => {
    renderPage({ [CONFIRM]: () => jsonResponse(confirmResult(CONFIRMED_BALANCE, false)) });
    await waitForCard();

    const modal = await openDialog();
    await typeReason(modal, 'повтор');
    fireEvent.click(button('Подтвердить', modal));

    expect(await screen.findByText('Начальный остаток на 01.01.2026 уже был подтверждён.')).toBeInTheDocument();
  });

  it('значение сменилось (409): понятный текст в окне и свежие сведения', async () => {
    const fetchMock = renderPage({
      [CONFIRM]: () =>
        jsonResponse(
          { error: { code: 'OPENING_BALANCE_NOT_ACTIVE', message: 'Opening balance import is not the active value' } },
          409,
        ),
    });
    await waitForCard();

    const modal = await openDialog();
    await typeReason(modal, 'проверка');
    fireEvent.click(button('Подтвердить', modal));

    expect(await within(modal).findByText(/активна другая загрузка остатка/)).toBeInTheDocument();
    expect(modal).not.toHaveTextContent('OPENING_BALANCE_NOT_ACTIVE');
    await waitFor(() => expect(requestKeys(fetchMock)).toEqual([LIST, BALANCE, CONFIRM, BALANCE]));
  });

  it('сбой сервера: окно остаётся открытым с причиной для повтора', async () => {
    renderPage({
      [CONFIRM]: () => jsonResponse({ error: { code: 'INTERNAL_ERROR', message: 'Internal server error' } }, 500),
    });
    await waitForCard();

    const modal = await openDialog();
    await typeReason(modal, 'проверка');
    fireEvent.click(button('Подтвердить', modal));

    await waitFor(() => expect(modal.querySelector('.ant-alert-error')).not.toBeNull());
    expect(within(modal).getByLabelText('Причина или комментарий')).toHaveValue('проверка');
    expect(card()).toHaveTextContent('Не подтверждён');
  });
});
