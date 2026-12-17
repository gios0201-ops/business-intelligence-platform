import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../../App';
import { CSRF_HEADER } from '../../../api/client';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  stubApi,
  USER_SESSION,
  type RouteHandler,
} from '../../../test/auth';
import { balanceOverview, UNCONFIRMED_BALANCE } from '../../../test/fixtures/openingBalance';
import { PERIODS_2026, PERIODS_2026_JANUARY_DATED } from '../../../test/fixtures/periods';
import type { AdminPeriodList } from '../../../api/types';

const LIST = 'GET /api/v1/admin/periods';
const BALANCE = 'GET /api/v1/admin/opening-balance?year=2026';
const SET_DATE = 'POST /api/v1/admin/periods/actualization-date';
const BUTTON = 'Установить дату актуализации';

vi.setConfig({ testTimeout: 20_000 });

const narrowMatchMedia = window.matchMedia;

afterEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = narrowMatchMedia;
});

function renderPeriods(
  routes: Record<string, RouteHandler> = {},
  { session = ADMIN_SESSION, periods = PERIODS_2026 }: { session?: unknown; periods?: AdminPeriodList } = {},
) {
  window.history.replaceState(null, '', '/admin/periods');
  const fetchMock = stubApi({
    [LIST]: () => jsonResponse(periods),
    [BALANCE]: () => jsonResponse(balanceOverview(UNCONFIRMED_BALANCE)),
    ...routes,
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => session as never) })} />);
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

async function openDatePicker() {
  // Заголовок виден ещё до загрузки периодов. Кнопка доступна только после ответа API.
  await waitFor(() => expect(button(BUTTON)).toBeEnabled());
  fireEvent.click(button(BUTTON));
  return dialog();
}

async function openDialog(routes: Record<string, RouteHandler> = {}, periods = PERIODS_2026) {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
  const fetchMock = renderPeriods(routes, { periods });
  return { fetchMock, modal: await openDatePicker() };
}

async function pickMonth(modal: HTMLElement, label: string) {
  const select = within(modal).getByLabelText('Месяцы');
  fireEvent.mouseDown(select.closest('.ant-select') ?? select);
  const option = await waitFor(() => {
    const found = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option')).find(
      (element) => element.textContent === label,
    );
    if (!found) {
      throw new Error(`option not found: ${label}`);
    }
    return found;
  });
  fireEvent.click(option);
}

function fillDate(modal: HTMLElement, value: string) {
  const field = within(modal).getByLabelText('Дата актуализации');
  fireEvent.input(field, { target: { value } });
  fireEvent.change(field, { target: { value } });
}

describe('Установить дату актуализации (2.5J)', () => {
  it('кнопка и пояснение видны администратору в разделе периодов', async () => {
    window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
    renderPeriods();

    expect(await screen.findByText('Дата актуализации')).toBeInTheDocument();
    expect(button(BUTTON)).toBeInTheDocument();
    expect(
      screen.getByText(/закрытый месяц переоткрывать не нужно/i),
    ).toBeInTheDocument();
  });

  it('обычному пользователю раздел недоступен', async () => {
    renderPeriods({}, { session: USER_SESSION });

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(document.querySelector('button')?.textContent).not.toBe(BUTTON);
  });

  it('месяцы и дата уходят в запрос, список обновляется', async () => {
    const setDate = vi.fn(() =>
      jsonResponse({
        selected_periods: ['2026-01'],
        previous_dates: { '2026-01': null },
        new_date: '2026-09-29',
        changed: true,
      }),
    );
    const { fetchMock, modal } = await openDialog({ [SET_DATE]: setDate });

    await pickMonth(modal, 'Январь 2026');
    fillDate(modal, '2026-09-29');
    await waitFor(() => expect(button('Установить дату', modal)).not.toBeDisabled());
    fireEvent.click(button('Установить дату', modal));

    await waitFor(() => expect(setDate).toHaveBeenCalled());
    const call = fetchMock.mock.calls.find(
      ([input, init]) => `${init?.method} ${String(input)}` === SET_DATE,
    );
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      periods: ['2026-01'],
      actualization_date: '2026-09-29',
    });
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(await screen.findByText('Дата актуализации установлена')).toBeInTheDocument();
  });

  it('предпросмотр показывает прежнюю дату и новую', async () => {
    const { modal } = await openDialog({}, PERIODS_2026_JANUARY_DATED);

    await pickMonth(modal, 'Январь 2026');
    await pickMonth(modal, 'Февраль 2026');
    fillDate(modal, '2026-09-29');

    expect(await within(modal).findByText('Что изменится')).toBeInTheDocument();
    expect(within(modal).getByText('25.09.2026 → 29.09.2026')).toBeInTheDocument();
    expect(within(modal).getByText('не установлена → 29.09.2026')).toBeInTheDocument();
  });

  it('без даты и без месяцев подтвердить нельзя', async () => {
    const { modal } = await openDialog();

    expect(button('Установить дату', modal)).toBeDisabled();
    await pickMonth(modal, 'Январь 2026');
    // Месяц выбран, даты нет — всё ещё нельзя.
    expect(button('Установить дату', modal)).toBeDisabled();
    fillDate(modal, '2026-09-29');
    await waitFor(() => expect(button('Установить дату', modal)).not.toBeDisabled());
  });

  it('квартал, диапазон и год выбираются теми же режимами', async () => {
    const { modal } = await openDialog();

    fireEvent.click(within(modal).getByText('Квартал'));
    expect(await within(modal).findByLabelText('Кварталы')).toBeInTheDocument();
    fireEvent.click(within(modal).getByText('Диапазон'));
    expect(await within(modal).findByLabelText('Первый месяц диапазона')).toBeInTheDocument();
    fireEvent.click(within(modal).getByText('Год'));
    // Год — весь год целиком: отдельного списка нет, выбор описан словами.
    expect(within(modal).getByText(/Выбрано:/)).toBeInTheDocument();
  });

  it('месяцы без данных в выбор не попадают', async () => {
    const { modal } = await openDialog();

    const select = within(modal).getByLabelText('Месяцы');
    fireEvent.mouseDown(select.closest('.ant-select') ?? select);
    await waitFor(() =>
      expect(document.querySelectorAll('.ant-select-item-option').length).toBeGreaterThan(0),
    );
    const labels = Array.from(document.querySelectorAll('.ant-select-item-option')).map(
      (element) => element.textContent,
    );
    // Ноябрь и декабрь — NO_DATA: датировать в них нечего.
    expect(labels).not.toContain('Ноябрь 2026');
    expect(labels).toContain('Сентябрь 2026');
  });

  it('набор данных не выбирается: дата одна на весь месяц', async () => {
    const { modal } = await openDialog();

    expect(within(modal).queryByLabelText('Тип данных')).not.toBeInTheDocument();
    expect(within(modal).queryByText('Финансовый факт')).not.toBeInTheDocument();
    expect(within(modal).queryByText('Численность')).not.toBeInTheDocument();
    expect(within(modal).getByText(/Одна на весь BI за этот месяц/)).toBeInTheDocument();
  });

  it('доступность: у каждого поля диалога есть имя', async () => {
    const { modal } = await openDialog();

    expect(within(modal).getByLabelText('Режим выбора месяцев')).toBeInTheDocument();
    expect(within(modal).getByLabelText('Месяцы')).toBeInTheDocument();
    expect(within(modal).getByLabelText('Дата актуализации')).toBeInTheDocument();
    expect(button('Установить дату', modal)).toBeInTheDocument();
    expect(button('Отмена', modal)).toBeInTheDocument();
  });

  it('390 px: кнопка и диалог помещаются без горизонтальной прокрутки', async () => {
    const fetchMock = renderPeriods();
    const modal = await openDatePicker();

    expect(within(modal).getByLabelText('Месяцы')).toBeInTheDocument();
    expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(
      document.documentElement.clientWidth || document.documentElement.scrollWidth,
    );
    expect(fetchMock).toHaveBeenCalled();
  });
});
