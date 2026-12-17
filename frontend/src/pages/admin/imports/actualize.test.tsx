import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../../App';
import type { ImportDetails } from '../../../api/types';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  stubApi,
  type RouteHandler,
} from '../../../test/auth';
import { CATALOG, importDetails, importItem } from '../../../test/fixtures/imports';

const CATALOG_KEY = 'GET /api/v1/admin/imports/datasets';
const HISTORY = 'GET /api/v1/admin/imports?limit=20&offset=0';
const UPLOAD = 'POST /api/v1/admin/imports';
const DETAILS = 'GET /api/v1/admin/imports/41';
const APPLY = 'POST /api/v1/admin/imports/41/apply';

const narrowMatchMedia = window.matchMedia;

vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.matchMedia = narrowMatchMedia;
});

/** Файл января–июня: именно такой сценарий описан в требовании. */
const HALF_YEAR = ['2027-01', '2027-02', '2027-03', '2027-04', '2027-05', '2027-06'];

function validated(overrides: Partial<ImportDetails> = {}): ImportDetails {
  const base = importDetails();
  return {
    ...base,
    period_from: '2027-01',
    period_to: '2027-06',
    summary: { ...base.summary!, periods: HALF_YEAR as ImportDetails['active_periods'] },
    replaced_versions: [
      { period: '2027-01', batch_id: 7 },
      { period: '2027-03', batch_id: 7 },
    ],
    ...overrides,
  };
}

function renderPage(routes: Record<string, RouteHandler> = {}) {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
  window.history.replaceState(null, '', '/admin/imports');
  const fetchMock = stubApi({
    [CATALOG_KEY]: () => jsonResponse(CATALOG),
    [HISTORY]: () => jsonResponse({ items: [importItem()], total: 1, limit: 20, offset: 0 }),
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

async function openWizard(details: ImportDetails, routes: Record<string, RouteHandler> = {}) {
  const fetchMock = renderPage({
    [UPLOAD]: () => jsonResponse(details, 201),
    [DETAILS]: () => jsonResponse(details),
    ...routes,
  });
  await screen.findByText('История загрузок');
  fireEvent.click(button('Актуализировать данные'));
  const modal = await dialog();
  // Шаг 1: тип данных и файл — той же формой, что и обычная проверка файла.
  fireEvent.mouseDown(within(modal).getByLabelText('Тип данных'));
  const option = await waitFor(() => {
    const found = Array.from(
      document.querySelectorAll<HTMLElement>('.ant-select-item-option'),
    ).find((element) => element.textContent === 'Финансовый факт');
    if (!found) {
      throw new Error('dataset option not found');
    }
    return found;
  });
  fireEvent.click(option);
  const input = modal.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(input, {
    target: { files: [new File(['x'], 'Факт 2027.xlsx', { type: 'application/octet-stream' })] },
  });
  await waitFor(() => expect(button('Проверить файл', modal)).not.toBeDisabled());
  fireEvent.click(button('Проверить файл', modal));
  await within(modal).findByText('Файл проверен');
  return { fetchMock, modal };
}

describe('Актуализировать данные (2.5G)', () => {
  it('кнопка мастера видна администратору на странице загрузок', async () => {
    renderPage();
    await screen.findByText('История загрузок');

    expect(button('Актуализировать данные')).toBeInTheDocument();
    expect(
      screen.getByText(/заменить данные только за выбранные месяцы/),
    ).toBeInTheDocument();
  });

  it('месяцы файла показаны, выбор по умолчанию — весь файл', async () => {
    const { modal } = await openWizard(validated());

    expect(within(modal).getByText(/январь 2027/)).toBeInTheDocument();
    fireEvent.click(button('Далее', modal));
    expect(await within(modal).findByText(/Какие месяцы актуализировать/)).toBeInTheDocument();
    expect(within(modal).getByText(/Выбрано: Январь 2027 — июнь 2027/)).toBeInTheDocument();
  });

  it('выбор января и февраля уходит в применение, остальные месяцы не трогаются', async () => {
    const applied = vi.fn(() => jsonResponse({ ...validated(), status: 'APPLIED' }));
    const { fetchMock, modal } = await openWizard(validated(), { [APPLY]: applied });

    fireEvent.click(button('Далее', modal));
    fireEvent.click(within(modal).getByText('Месяц'));
    const select = within(modal).getByLabelText('Месяцы актуализации');
    fireEvent.mouseDown(select.closest('.ant-select') ?? select);
    for (const label of ['Январь 2027', 'Февраль 2027']) {
      const option = await waitFor(() => {
        const found = Array.from(
          document.querySelectorAll<HTMLElement>('.ant-select-item-option'),
        ).find((element) => element.textContent === label);
        if (!found) {
          throw new Error(`option not found: ${label}`);
        }
        return found;
      });
      fireEvent.click(option);
    }
    fireEvent.click(button('Далее', modal));
    await within(modal).findByText(/Актуализируем/);
    // Даты в мастере нет: её ставит само применение по серверному времени (2.5K).
    expect(within(modal).queryByLabelText('Дата актуализации')).not.toBeInTheDocument();
    fireEvent.click(button('Актуализировать', modal));

    await waitFor(() => expect(applied).toHaveBeenCalled());
    const call = fetchMock.mock.calls.find(
      ([input, init]) => `${init?.method} ${String(input)}` === APPLY,
    );
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ periods: ['2027-01', '2027-02'] });
  });

  it('закрытый месяц среди выбранных блокирует всю операцию', async () => {
    const { modal } = await openWizard(
      validated({ closed_periods: ['2027-02'] as ImportDetails['closed_periods'] }),
    );

    fireEvent.click(button('Далее', modal));
    fireEvent.click(button('Далее', modal));

    expect(await within(modal).findByText(/Среди выбранных месяцев есть закрытые/)).toBeInTheDocument();
    expect(within(modal).getByText(/февраль 2027 — закрыт/)).toBeInTheDocument();
    expect(button('Актуализировать', modal)).toBeDisabled();
  });

  it('годовой набор не показывает выбор месяцев', async () => {
    const annual = validated({
      dataset_type: 'OPENING_BALANCE',
      summary: { ...validated().summary!, periods: ['2027-01'] as ImportDetails['active_periods'] },
    });
    const { modal } = await openWizard(annual, {
      [UPLOAD]: () => jsonResponse(annual, 201),
    });

    fireEvent.click(button('Далее', modal));

    expect(
      await within(modal).findByText(/актуализируется целиком/),
    ).toBeInTheDocument();
    expect(within(modal).queryByLabelText('Месяцы актуализации')).not.toBeInTheDocument();
  });

  it('файл с ошибками не пускает дальше проверки', async () => {
    const broken = validated({
      status: 'VALIDATION_FAILED',
      counts: { ...validated().counts, errors: 2 },
    });
    const { modal } = await openWizard(broken, { [UPLOAD]: () => jsonResponse(broken, 201) }).catch(
      async () => {
        const found = await dialog();
        return { modal: found, fetchMock: null };
      },
    );

    expect(within(modal).getByText(/Ошибок: 2/)).toBeInTheDocument();
    expect(button('Далее', modal)).toBeDisabled();
  });
});
