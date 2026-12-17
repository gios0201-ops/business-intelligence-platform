// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../../App';
import { CSRF_HEADER } from '../../../api/client';
import type { ImportDetails } from '../../../api/types';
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
  ACTIVATION_PREVIEW,
  APPLIED,
  APPLIED_ROW,
  CATALOG,
  FAILED,
  importDetails,
  importItem,
  LATEST_YEAR_ROW,
  LIMITS_DETAILS,
  PARTIAL_DETAILS,
  PARTIAL_ROW,
  ROLLBACK_PREVIEW,
  ROLLED_BACK_DETAILS,
  ROLLED_BACK_ROW,
  YEAR_SCOPE,
  yearPreview,
} from '../../../test/fixtures/imports';
import { IMPORT_MESSAGES } from './importMessages';

const CATALOG_KEY = 'GET /api/v1/admin/imports/datasets';
const HISTORY = 'GET /api/v1/admin/imports?limit=20&offset=0';
const UPLOAD = 'POST /api/v1/admin/imports';
const DETAILS = 'GET /api/v1/admin/imports/41';
const APPLY = 'POST /api/v1/admin/imports/41/apply';
const ROLLBACK = 'POST /api/v1/admin/imports/41/rollback';
const PREVIEW = 'GET /api/v1/admin/imports/41/rollback-preview';
const DETAILS_30 = 'GET /api/v1/admin/imports/30';
const ACTIVATION_PREVIEW_KEY = 'GET /api/v1/admin/imports/30/activation-preview';
const ACTIVATE = 'POST /api/v1/admin/imports/30/activate';
const CANCEL = 'POST /api/v1/admin/imports/41/cancel';

/** В тестовом окружении `matchMedia` ни на что не отвечает «да» — это экран телефона. */
const narrowMatchMedia = window.matchMedia;

/** Широкий экран (1440): таблица показывает колонку «Действие». */
function useWideScreen() {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
}

vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.matchMedia = narrowMatchMedia;
});

function errorBody(code: string, status: number, extra: Record<string, unknown> = {}) {
  return jsonResponse({ error: { code, message: 'technical message', ...extra } }, status);
}

function history(items = [importItem()]) {
  return jsonResponse({ items, total: items.length, limit: 20, offset: 0 });
}

function renderAt(path: string, routes: Record<string, RouteHandler> = {}, session = ADMIN_SESSION) {
  window.history.replaceState(null, '', path);
  const fetchMock = stubApi({
    [CATALOG_KEY]: () => jsonResponse(CATALOG),
    [HISTORY]: () => history(),
    ...routes,
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => session) })} />);
  return fetchMock;
}

function renderDetails(details: ImportDetails, routes: Record<string, RouteHandler> = {}) {
  return renderAt('/admin/imports/41', { [DETAILS]: () => jsonResponse(details), ...routes });
}

/** Кнопка по тексту: `getByRole` с antd в jsdom слишком медленный (см. AdminUsersPage.test). */
function button(label: string, container: ParentNode = document): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find(
    (element) => element.textContent?.trim() === label,
  );
  if (!found) {
    throw new Error(`button not found: ${label}`);
  }
  return found;
}

/** Подтверждение применения: дату ставит сам backend, вводить её не нужно (2.5K). */
async function confirmApply(box: HTMLElement): Promise<void> {
  expect(within(box).queryByLabelText('Дата актуализации')).not.toBeInTheDocument();
  await waitFor(() => expect(button('Применить', box)).not.toBeDisabled());
  fireEvent.click(button('Применить', box));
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

async function choose(label: string, option: string) {
  const input = screen.getByLabelText(label);
  fireEvent.mouseDown(input.closest('.ant-select') ?? input);
  const item = await waitFor(() => {
    const found = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option')).find(
      (element) => element.textContent === option,
    );
    if (!found) {
      throw new Error(`option not found: ${option}`);
    }
    return found;
  });
  fireEvent.click(item);
}

function selectFile(file: File) {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) {
    throw new Error('file input not found');
  }
  fireEvent.change(input, { target: { files: [file] } });
}

function xlsx(name = 'Синтетика 2027.xlsx', size = 4): File {
  return new File([new Uint8Array(size)], name);
}

async function waitForForm() {
  await screen.findByText('Проверка файла');
  await waitFor(() => expect(screen.getByLabelText('Тип данных')).toBeInTheDocument());
}

describe('Загрузка данных: доступ и форма', () => {
  it('A. USER не видит раздел и не делает запросов к Admin API', async () => {
    const fetchMock = renderAt('/admin/imports', {}, USER_SESSION);

    expect(await screen.findByText('У вашей учётной записи нет доступа к этому разделу.')).toBeInTheDocument();
    expect(screen.queryByText('Проверка файла')).not.toBeInTheDocument();
    // Запрос оболочки за датой актуализации допустим: Admin API раздел не трогает.
    expect(requestKeys(fetchMock)).toEqual([]);
  });

  it('B. ADMIN переходит на вкладку «Загрузка данных»: справочник и история', async () => {
    const fetchMock = renderAt('/admin/users', {
      'GET /api/v1/admin/users?limit=50&offset=0': () =>
        jsonResponse({ items: [], total: 0, limit: 50, offset: 0 }),
    });
    const tab = await screen.findByText('Загрузка данных');

    fireEvent.click(tab);

    await waitForForm();
    expect(window.location.pathname).toBe('/admin/imports');
    await waitFor(() =>
      expect(requestKeys(fetchMock)).toEqual(
        expect.arrayContaining([CATALOG_KEY, HISTORY]),
      ),
    );
    expect(await screen.findByText('Синтетика 2027.xlsx')).toBeInTheDocument();
  });

  it('C. типы данных — из ответа backend', async () => {
    renderAt('/admin/imports');
    await waitForForm();

    fireEvent.mouseDown(screen.getByLabelText('Тип данных').closest('.ant-select') as HTMLElement);

    const options = await waitFor(() => {
      const found = Array.from(document.querySelectorAll('.ant-select-item-option')).map((item) => item.textContent);
      expect(found.length).toBeGreaterThan(0);
      return found;
    });
    expect(options).toEqual(CATALOG.datasets.map((item) => item.title));
  });

  it('D/E. выбор файла ничего не отправляет; «Проверить файл» загружает форму и открывает карточку', async () => {
    const fetchMock = renderAt('/admin/imports', {
      [UPLOAD]: () => jsonResponse(importDetails(), 201),
      [DETAILS]: () => jsonResponse(importDetails()),
    });
    await waitForForm();
    expect(button('Проверить файл')).toBeDisabled();

    selectFile(xlsx());
    await screen.findByText('Синтетика 2027.xlsx', { selector: '.ant-upload-list *' });
    expect(button('Проверить файл')).toBeDisabled();
    expect(requestKeys(fetchMock)).not.toContain(UPLOAD);

    await choose('Тип данных', 'Финансовый факт');
    await waitFor(() => expect(button('Проверить файл')).not.toBeDisabled());
    fireEvent.click(button('Проверить файл'));

    expect(await screen.findByText('Загрузка № 41')).toBeInTheDocument();
    expect(window.location.pathname).toBe('/admin/imports/41');
    const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === UPLOAD);
    const form = call?.[1]?.body as FormData;
    expect(form.get('dataset_type')).toBe('FIN_FACT');
    expect((form.get('file') as File).name).toBe('Синтетика 2027.xlsx');
    expect(form.has('plan_version_code')).toBe(false);
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(await screen.findByText('Файл проверен. Проверьте сводку и примените данные.')).toBeInTheDocument();
  });

  it('F. план: нужна версия плана; выбор существующего кода подставляет название', async () => {
    const fetchMock = renderAt('/admin/imports', {
      [UPLOAD]: () => jsonResponse(importDetails({ dataset_type: 'FIN_PLAN' }), 201),
      [DETAILS]: () => jsonResponse(importDetails({ dataset_type: 'FIN_PLAN' })),
    });
    await waitForForm();
    await choose('Тип данных', 'Финансовый план');
    selectFile(xlsx());
    await screen.findByText('Синтетика 2027.xlsx', { selector: '.ant-upload-list *' });

    expect(button('Проверить файл')).toBeDisabled();
    const code = screen.getByLabelText('Код версии плана');
    fireEvent.change(code, { target: { value: 'synthetic_2027_v1' } });
    fireEvent.mouseDown(code);
    const option = await waitFor(() => {
      const found = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option')).find(
        (element) => element.textContent?.startsWith('SYNTHETIC_2027_V1 — Синтетический план 2027'),
      );
      if (!found) {
        throw new Error('no plan options');
      }
      return found;
    });
    fireEvent.click(option);
    await waitFor(() =>
      expect(screen.getByLabelText('Название версии плана')).toHaveValue('Синтетический план 2027'),
    );
    await waitFor(() => expect(button('Проверить файл')).not.toBeDisabled());
    fireEvent.click(button('Проверить файл'));

    await screen.findByText('Загрузка № 41');
    const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === UPLOAD);
    const form = call?.[1]?.body as FormData;
    expect(form.get('plan_version_code')).toBe('SYNTHETIC_2027_V1');
    expect(form.get('plan_version_name')).toBe('Синтетический план 2027');
  });

  it('F2. лимиты: год загрузки выбирается пользователем и уходит в запрос (2.5E)', async () => {
    const fetchMock = renderAt('/admin/imports', {
      [UPLOAD]: () => jsonResponse(importDetails({ dataset_type: 'LIMITS_INPUT' }), 201),
      [DETAILS]: () => jsonResponse(importDetails({ dataset_type: 'LIMITS_INPUT' })),
    });
    await waitForForm();
    await choose('Тип данных', 'Лимиты');
    selectFile(xlsx());
    await screen.findByText('Синтетика 2027.xlsx', { selector: '.ant-upload-list *' });

    // Без года загрузка невозможна: период, который она замещает, иначе неизвестен.
    expect(button('Проверить файл')).toBeDisabled();
    expect(screen.getByText(/«Дата актуальности» из шаблона убрана/)).toBeInTheDocument();
    await choose('Год загрузки', '2027');
    await waitFor(() => expect(button('Проверить файл')).not.toBeDisabled());
    fireEvent.click(button('Проверить файл'));

    await screen.findByText('Загрузка № 41');
    const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === UPLOAD);
    const form = call?.[1]?.body as FormData;
    expect(form.get('year')).toBe('2027');
  });

  it('G. файл не .xlsx и слишком большой файл отклоняются до запроса', async () => {
    const fetchMock = renderAt('/admin/imports');
    await waitForForm();

    selectFile(new File(['a;b'], 'данные.csv'));
    expect(await screen.findByText('Поддерживаются только файлы Excel в формате .xlsx.')).toBeInTheDocument();
    selectFile(xlsx('большой.xlsx', CATALOG.max_file_size_bytes + 1));
    expect(await screen.findByText('Файл слишком большой. Максимальный размер — 25 МБ.')).toBeInTheDocument();

    expect(requestKeys(fetchMock)).not.toContain(UPLOAD);
    expect(button('Проверить файл')).toBeDisabled();
  });

  async function submitFile(routes: Record<string, RouteHandler>) {
    const fetchMock = renderAt('/admin/imports', routes);
    await waitForForm();
    await choose('Тип данных', 'Финансовый факт');
    selectFile(xlsx());
    await waitFor(() => expect(button('Проверить файл')).not.toBeDisabled());
    fireEvent.click(button('Проверить файл'));
    return fetchMock;
  }

  it('H. дубликат: «Такой файл уже был загружен» и переход к существующей загрузке', async () => {
    await submitFile({
      [UPLOAD]: () => errorBody('IMPORT_DUPLICATE', 409, { batch_id: 41 }),
      [DETAILS]: () => jsonResponse(APPLIED),
    });

    expect(await screen.findByText('Такой файл уже был загружен')).toBeInTheDocument();
    expect(screen.queryByText('technical message')).not.toBeInTheDocument();
    fireEvent.click(button('Открыть существующую загрузку'));

    expect(await screen.findByText('Загрузка № 41')).toBeInTheDocument();
    expect(window.location.pathname).toBe('/admin/imports/41');
  });

  it('I. отказ приёма: замечания файла и понятные тексты без кодов', async () => {
    await submitFile({
      [UPLOAD]: () =>
        errorBody('IMPORT_FILE_REJECTED', 400, {
          issues: [{ code: 'DATASET_TYPE_MISMATCH', message: 'файл другого типа данных', sheet: '_META', row: null, column: null }],
        }),
    });

    expect(await screen.findByText('Файл не подходит для загрузки выбранного типа данных.')).toBeInTheDocument();
    expect(screen.getByText(/файл другого типа данных/)).toBeInTheDocument();
    expect(screen.queryByText(/DATASET_TYPE_MISMATCH/)).not.toBeInTheDocument();
  });

  it('I. 415 и 413 (в том числе ответ Nginx без JSON)', async () => {
    let calls = 0;
    await submitFile({
      [UPLOAD]: () =>
        ++calls === 1
          ? errorBody('IMPORT_FILE_TYPE_UNSUPPORTED', 415, { issues: [] })
          : new Response('<html>413</html>', { status: 413 }),
    });

    expect(await screen.findByText('Поддерживаются только файлы Excel в формате .xlsx.')).toBeInTheDocument();
    fireEvent.click(button('Проверить файл'));
    expect(await screen.findByText('Файл слишком большой. Максимальный размер — 25 МБ.')).toBeInTheDocument();
  });
});

describe('Загрузка данных: карточка', () => {
  it('J. проверенная загрузка: сводка, счётчики, «не применено», заменяемые периоды', async () => {
    renderDetails(importDetails());

    expect(await screen.findByText('Загрузка № 41')).toBeInTheDocument();
    expect(screen.getByText('Проверен, не применён')).toBeInTheDocument();
    expect(
      screen.getByText('Файл проверен, но данные ещё не внесены в систему: Dashboard не изменится, пока вы не нажмёте «Применить данные».'),
    ).toBeInTheDocument();
    expect(screen.getByText('Применение заменит активные данные за периоды:')).toBeInTheDocument();
    expect(screen.getByText('февраль 2027 (загрузка № 40)')).toBeInTheDocument();
    const summary = screen.getByText('Сводка файла').closest('.ant-card') as HTMLElement;
    expect(within(summary).getByText('ФОТ')).toBeInTheDocument();
    expect(within(summary).getByText('2 250 000,00 ₽')).toBeInTheDocument();
    expect(within(summary).getByText('3 750 000,00 ₽')).toBeInTheDocument();
    expect(within(summary).getByText(/январь 2027, февраль 2027/)).toBeInTheDocument();
    expect(screen.getByText('Финансовый факт')).toBeInTheDocument();
    expect(button('Применить данные')).not.toBeDisabled();
  });

  it('K2. файл лимитов: статьи и лимиты ГГЭ, корректировка с комментарием, бюджет не проекта', async () => {
    renderDetails(LIMITS_DETAILS);

    const card = (await screen.findByText('Лимиты в файле')).closest('.ant-card') as HTMLElement;
    // Дата без времени не сдвигается часовым поясом.
    expect(within(card).getByText(/Дата актуальности: 21\.09\.2026/)).toBeInTheDocument();
    expect(within(card).getByText('ТМЦ')).toBeInTheDocument();
    expect(within(card).getByText('Примечание: по данным экономистов')).toBeInTheDocument();
    expect(within(card).getByText('на 01.01.2026')).toBeInTheDocument();
    expect(within(card).getByText('без ГГЭ')).toBeInTheDocument();
    expect(within(card).getByText('90 600 000,00 ₽')).toBeInTheDocument();
    expect(within(card).getByText('150 900 000,00 ₽')).toBeInTheDocument();
    expect(within(card).getByText('материалы субподрядчиков')).toBeInTheDocument();
    expect(within(card).getByText('Статьи: Материалы')).toBeInTheDocument();
    expect(within(card).getByText(/Это не общий бюджет проекта/)).toBeInTheDocument();
    expect(within(card).getAllByText('подтверждено')).toHaveLength(2);
    expect(
      screen.getByText('В лимите ГГЭ учтена корректировка источника. Проверьте сумму и комментарий к ней.'),
    ).toBeInTheDocument();
  });

  it('K3. у файла без лимитов карточки лимитов нет', async () => {
    renderDetails(importDetails());

    expect(await screen.findByText('Сводка файла')).toBeInTheDocument();
    expect(screen.queryByText('Лимиты в файле')).not.toBeInTheDocument();
  });

  it('K. замечания фильтруются по уровню', async () => {
    renderDetails(FAILED);
    const card = (await screen.findByText('Замечания проверки')).closest('.ant-card') as HTMLElement;

    expect(within(card).getByText('Категория не найдена в справочнике')).toBeInTheDocument();
    expect(within(card).getByText('Строка повторяет строку 2')).toBeInTheDocument();
    fireEvent.click(within(card).getByText('Ошибки (1)'));
    await waitFor(() => expect(within(card).queryByText('Строка повторяет строку 2')).not.toBeInTheDocument());
    expect(within(card).getByText('Значение: Нет такой категории')).toBeInTheDocument();
    fireEvent.click(within(card).getByText('Предупреждения (1)'));
    await waitFor(() =>
      expect(within(card).queryByText('Категория не найдена в справочнике')).not.toBeInTheDocument(),
    );
    expect(screen.getByText('В файле есть ошибки. Исправьте файл и загрузите его заново.')).toBeInTheDocument();
    expect(screen.queryByText('Применить данные')).not.toBeInTheDocument();
  });

  it('L. применение только после подтверждения; ответ обновляет карточку', async () => {
    const fetchMock = renderDetails(importDetails(), { [APPLY]: () => jsonResponse(APPLIED) });
    await screen.findByText('Загрузка № 41');

    fireEvent.click(button('Применить данные'));
    let confirm = await dialog();
    expect(within(confirm).getByText(/Применение заменит активные данные за периоды: февраль 2027/)).toBeInTheDocument();
    fireEvent.click(button('Отмена', confirm));
    await waitFor(() => expect(button('Применить данные')).not.toBeDisabled());
    expect(requestKeys(fetchMock)).not.toContain(APPLY);

    fireEvent.click(button('Применить данные'));
    confirm = await dialog();
    await confirmApply(confirm);

    expect(await screen.findByText('Данные применены')).toBeInTheDocument();
    expect(await screen.findByText('Применён')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === APPLY);
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(button('Откатить')).not.toBeDisabled();
  });

  it('M. отказ применения из-за закрытого периода: текст и свежая карточка', async () => {
    let loads = 0;
    const fetchMock = renderDetails(importDetails(), {
      [DETAILS]: () =>
        jsonResponse(
          ++loads === 1
            ? importDetails()
            : importDetails({ can_apply: false, apply_block_reason: 'PERIOD_CLOSED', closed_periods: ['2027-02'] }),
        ),
      [APPLY]: () => errorBody('PERIOD_CLOSED', 409),
    });
    await screen.findByText('Загрузка № 41');

    fireEvent.click(button('Применить данные'));
    await confirmApply(await dialog());

    expect(
      await screen.findAllByText('Месяц уже закрыт: его данные считаются окончательными, поэтому загрузку применить нельзя. Чтобы изменить закрытый месяц, его сначала открывают.'),
    ).not.toHaveLength(0);
    await waitFor(() => expect(requestKeys(fetchMock).filter((key) => key === DETAILS)).toHaveLength(2));
    expect(await screen.findByText('Закрытые периоды: февраль 2027')).toBeInTheDocument();
  });

  it('N. снимок факта лимитов не применяется: причина объяснена', async () => {
    renderDetails(
      importDetails({
        dataset_type: 'LIMITS_ACTUAL_SNAPSHOT',
        can_apply: false,
        apply_block_reason: 'PENDING_BUSINESS_CONFIRMATION',
        replaced_versions: [],
        summary: {
          dimension: 'LIMIT_ARTICLE',
          measure: 'BUDGET',
          periods: ['2027-01'],
          total_amount_rub: '12000000.00',
          lines: [{ label: 'Материалы', amount_rub: '12000000.00', values: 1 }],
          as_of_dates: ['2027-03-01'],
          empty_values: 0,
        },
      }),
    );

    expect(await screen.findByText('Снимок факта лимитов не применяется')).toBeInTheDocument();
    expect(screen.getByText('Лимиты — факт текущего года')).toBeInTheDocument();
    expect(screen.getByText('Бюджет')).toBeInTheDocument();
    expect(screen.getByText(/дата актуальности: 01\.03\.2027/)).toBeInTheDocument();
    expect(screen.getByText('Применить данные').closest('button')).toBeDisabled();
  });

  it('O. закрытый период в карточке блокирует применение', async () => {
    renderDetails(
      importDetails({ can_apply: false, apply_block_reason: 'PERIOD_CLOSED', closed_periods: ['2027-01'] }),
    );

    expect(
      await screen.findByText('Месяц уже закрыт: его данные считаются окончательными, поэтому загрузку применить нельзя. Чтобы изменить закрытый месяц, его сначала открывают.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Закрытые периоды: январь 2027')).toBeInTheDocument();
    expect(screen.getByText('Применить данные').closest('button')).toBeDisabled();
  });

  it('P. откат требует причину и отправляет её', async () => {
    const fetchMock = renderDetails(APPLIED, {
      [PREVIEW]: () => jsonResponse(ROLLBACK_PREVIEW),
      [ROLLBACK]: () =>
        jsonResponse({ ...APPLIED, status: 'ROLLED_BACK', can_rollback: false, rollback_block_reason: 'STATUS', active_periods: [] }),
    });
    await screen.findByText('Загрузка № 41');

    fireEvent.click(button('Откатить'));
    const modal = await dialog();
    const reasonField = await within(modal).findByLabelText('Причина отката');
    expect(button('Откатить загрузку', modal)).toBeDisabled();
    fireEvent.change(reasonField, { target: { value: '  Загружен не тот месяц ' } });
    await waitFor(() => expect(button('Откатить загрузку', modal)).not.toBeDisabled());
    fireEvent.click(button('Откатить загрузку', modal));

    expect(await screen.findByText('Загрузка откачена')).toBeInTheDocument();
    expect(await screen.findByText('Откачен')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === ROLLBACK);
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ reason: 'Загружен не тот месяц' });
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
  });

  it('Q. откат недоступен для не последней версии', async () => {
    renderDetails({ ...APPLIED, status: 'SUPERSEDED', can_rollback: false, rollback_block_reason: 'NOT_LATEST_VERSION' });

    expect(await screen.findByText('Заменён новой версией')).toBeInTheDocument();
    expect(screen.getByText('Откатить').closest('button')).toBeDisabled();
    expect(screen.queryByText('Применить данные')).not.toBeInTheDocument();
  });
});

describe('Загрузка данных: история, шаблон, ошибки доступа', () => {
  it('R. статусы по-русски, фильтр статуса меняет запрос, пустой результат', async () => {
    const filteredKey = 'GET /api/v1/admin/imports?limit=20&offset=0&status=APPLIED';
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () =>
        history([
          importItem(),
          importItem({ batch_id: 40, status: 'ROLLED_BACK', original_filename: 'Старый.xlsx' }),
        ]),
      [filteredKey]: () => history([]),
    });
    const table = (await screen.findByText('История загрузок')).closest('.ant-card') as HTMLElement;

    expect(await within(table).findByText('Проверен, не применён')).toBeInTheDocument();
    expect(within(table).getByText('Откачен')).toBeInTheDocument();
    expect(within(table).queryByText('ROLLED_BACK')).not.toBeInTheDocument();
    expect(within(table).getAllByText(/Финансовый факт/)).not.toHaveLength(0);

    await choose('Фильтр по статусу', 'Применён');

    expect(await within(table).findByText('Загрузки не найдены')).toBeInTheDocument();
    expect(requestKeys(fetchMock)).toContain(filteredKey);
  });

  it('S. шаблон скачивается через API с именем файла из ответа', async () => {
    const created = vi.fn(() => 'blob:template');
    const revoked = vi.fn();
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const fetchMock = renderAt('/admin/imports', {
      'GET /api/v1/admin/imports/templates/FIN_FACT': () =>
        new Response('PK', { headers: { 'Content-Disposition': 'attachment; filename="nova_bi_fin_fact_v1.xlsx"' } }),
    });
    await waitForForm();
    expect(button('Скачать шаблон')).toBeDisabled();

    await choose('Тип данных', 'Финансовый факт');
    fireEvent.click(button('Скачать шаблон'));

    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    const link = click.mock.contexts[0] as HTMLAnchorElement;
    expect(link.download).toBe('nova_bi_fin_fact_v1.xlsx');
    expect(requestKeys(fetchMock)).toContain('GET /api/v1/admin/imports/templates/FIN_FACT');
    expect(revoked).toHaveBeenCalledWith('blob:template');
  });

  it('T. 401 при применении — вход заново; 403 — «Нет доступа»; CSRF — понятный текст', async () => {
    renderDetails(importDetails(), { [APPLY]: () => errorBody('AUTH_REQUIRED', 401) });
    await screen.findByText('Загрузка № 41');
    fireEvent.click(button('Применить данные'));
    await confirmApply(await dialog());
    expect(await screen.findByText('Сессия завершена. Войдите снова.')).toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
  });

  it('T. 403 на карточке — «Нет доступа»', async () => {
    renderAt('/admin/imports/41', { [DETAILS]: () => errorBody('FORBIDDEN', 403) });

    expect(await screen.findByText('У вашей учётной записи нет доступа к этому разделу.')).toBeInTheDocument();
  });

  it('T. отказ CSRF при откате — сообщение без выхода из системы', async () => {
    renderDetails(APPLIED, {
      [PREVIEW]: () => jsonResponse(ROLLBACK_PREVIEW),
      [ROLLBACK]: () => errorBody('CSRF_FAILED', 403),
    });
    await screen.findByText('Загрузка № 41');
    fireEvent.click(button('Откатить'));
    const modal = await dialog();
    fireEvent.change(await within(modal).findByLabelText('Причина отката'), { target: { value: 'проверка' } });
    await waitFor(() => expect(button('Откатить загрузку', modal)).not.toBeDisabled());
    fireEvent.click(button('Откатить загрузку', modal));

    expect(
      await screen.findByText('Не удалось подтвердить безопасность запроса. Обновите страницу и повторите.'),
    ).toBeInTheDocument();
    expect(window.location.pathname).toBe('/admin/imports/41');
  });

  it('неизвестная загрузка и некорректный адрес — «Загрузка не найдена»', async () => {
    renderAt('/admin/imports/abc');
    expect(await screen.findByText('Загрузка не найдена.')).toBeInTheDocument();
  });
});

describe('Загрузка данных: исходники', () => {
  const sources = import.meta.glob<string>(['../../../**/*.{ts,tsx}', '!../../../**/*.test.{ts,tsx}', '!../../../test/**'], {
    query: '?raw',
    import: 'default',
    eager: true,
  });
  const section = import.meta.glob<string>(['./*.{ts,tsx}', '!./*.test.{ts,tsx}'], {
    query: '?raw',
    import: 'default',
    eager: true,
  });

  it('C. список наборов данных не продублирован во frontend', () => {
    const codes = /['"`](FIN_FACT|FIN_PLAN|HEADCOUNT_PLAN|HEADCOUNT_FACT|OPENING_BALANCE|LIMITS_INPUT|LIMITS_ACTUAL_SNAPSHOT)['"`]/;
    expect(Object.keys(sources).length).toBeGreaterThan(20);
    expect(Object.entries(sources).filter(([, text]) => codes.test(text)).map(([path]) => path)).toEqual([]);
  });

  it('U. загрузка файла идёт через общий клиент: без ручного CSRF и fetch в разделе', () => {
    expect(Object.keys(section)).toEqual(
      expect.arrayContaining(['./AdminImportsPage.tsx', './AdminImportDetailsPage.tsx', './ImportUploadForm.tsx']),
    );
    for (const text of Object.values(section)) {
      expect(text).not.toMatch(/\bfetch\(|X-CSRF-Protection|XMLHttpRequest|<form\b|\baction=['"]/);
    }
  });
});

describe('Откат из истории загрузок (Phase 1.1)', () => {
  const CLOSED_ROW = importItem({
    batch_id: 42,
    status: 'APPLIED',
    original_filename: 'Факт март 2027.xlsx',
    can_rollback: false,
    rollback_block_reason: 'PERIOD_CLOSED',
  });

  it('кнопка — только у применённых; запрет объясняется причиной, а не молчит', async () => {
    renderAt('/admin/imports', {
      [HISTORY]: () => history([APPLIED_ROW, CLOSED_ROW, importItem({ batch_id: 43 })]),
    });
    await screen.findByText('Факт март 2027.xlsx');

    const buttons = Array.from(document.querySelectorAll('button')).filter(
      (element) => element.textContent?.trim() === 'Откатить',
    );
    expect(buttons).toHaveLength(2);
    expect(buttons[0]).not.toBeDisabled();
    expect(buttons[1]).toBeDisabled();
    expect(
      screen.getByLabelText(`Откат недоступен: ${IMPORT_MESSAGES.rollbackPeriodClosed}`),
    ).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/Удалить данные/);
  });

  it('окно показывает, что откатываем и что вернётся; причина обязательна; «Отмена» ничего не меняет', async () => {
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () => history([APPLIED_ROW]),
      [DETAILS]: () => jsonResponse(APPLIED),
      [PREVIEW]: () => jsonResponse(ROLLBACK_PREVIEW),
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Откатить'));
    const modal = await dialog();
    await within(modal).findByText('После отката:');

    expect(modal).toHaveTextContent('Откатить загрузку?');
    expect(modal).toHaveTextContent('№ 41, версия 2');
    expect(modal).toHaveTextContent('Синтетика 2027.xlsx');
    expect(modal).toHaveTextContent('admin@nova.test');
    expect(modal).toHaveTextContent(/Сейчас активна в периодах/);
    expect(modal).toHaveTextContent(
      'Январь 2027 — снова станет активной загрузка № 30 (версия 1, файл Факт январь 2027.xlsx)',
    );
    expect(modal).toHaveTextContent('Февраль 2027 — данных за период не останется');
    expect(modal).not.toHaveTextContent(/Удалить/);
    expect(button('Откатить загрузку', modal)).toBeDisabled();
    fireEvent.change(within(modal).getByLabelText('Причина отката'), { target: { value: '   ' } });
    expect(button('Откатить загрузку', modal)).toBeDisabled();

    fireEvent.click(button('Отмена', modal));

    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    expect(requestKeys(fetchMock)).not.toContain(ROLLBACK);
  });

  it('успешный откат: причина уходит в backend, история обновляется со статусом «Откачен»', async () => {
    let rolledBack = false;
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () =>
        history([
          rolledBack
            ? { ...APPLIED_ROW, status: 'ROLLED_BACK', can_rollback: false, rollback_block_reason: 'STATUS' }
            : APPLIED_ROW,
        ]),
      [DETAILS]: () => jsonResponse(APPLIED),
      [PREVIEW]: () => jsonResponse(ROLLBACK_PREVIEW),
      [ROLLBACK]: () => {
        rolledBack = true;
        return jsonResponse({ ...APPLIED, status: 'ROLLED_BACK', can_rollback: false, rollback_block_reason: 'STATUS', active_periods: [] });
      },
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Откатить'));
    const modal = await dialog();
    fireEvent.change(await within(modal).findByLabelText('Причина отката'), {
      target: { value: ' Загружен не тот месяц ' },
    });
    await waitFor(() => expect(button('Откатить загрузку', modal)).not.toBeDisabled());
    fireEvent.click(button('Откатить загрузку', modal));

    expect(await screen.findByText('Загрузка откачена')).toBeInTheDocument();
    expect(await screen.findByText('Откачен')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === ROLLBACK);
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ reason: 'Загружен не тот месяц' });
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(requestKeys(fetchMock).filter((key) => key === HISTORY)).toHaveLength(2);
  });

  it('отказ backend объясняется по-русски, история перечитывается', async () => {
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () => history([APPLIED_ROW]),
      [DETAILS]: () => jsonResponse(APPLIED),
      [PREVIEW]: () => jsonResponse(ROLLBACK_PREVIEW),
      [ROLLBACK]: () => errorBody('PERIOD_CLOSED', 409),
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Откатить'));
    const modal = await dialog();
    fireEvent.change(await within(modal).findByLabelText('Причина отката'), { target: { value: 'проверка' } });
    await waitFor(() => expect(button('Откатить загрузку', modal)).not.toBeDisabled());
    fireEvent.click(button('Откатить загрузку', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.rollbackPeriodClosed)).toBeInTheDocument();
    await waitFor(() =>
      expect(requestKeys(fetchMock).filter((key) => key === HISTORY)).toHaveLength(2),
    );
  });

  it('если откат уже запрещён, окно объясняет причину и не даёт подтвердить', async () => {
    renderAt('/admin/imports', {
      [HISTORY]: () => history([APPLIED_ROW]),
      [DETAILS]: () => jsonResponse(APPLIED),
      [PREVIEW]: () =>
        jsonResponse({ batch_id: 41, can_rollback: false, rollback_block_reason: 'NOT_LATEST_VERSION', periods: [] }),
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Откатить'));
    const modal = await dialog();

    expect(await within(modal).findByText(IMPORT_MESSAGES.notLatest)).toBeInTheDocument();
    expect(within(modal).queryByLabelText('Причина отката')).not.toBeInTheDocument();
    expect(button('Откатить загрузку', modal)).toBeDisabled();
  });
});

describe('История версий: возврат сохранённой версии (Phase 2.5B)', () => {
  const CLOSED_PREVIEW = {
    ...ACTIVATION_PREVIEW,
    can_activate: false,
    activation_block_reason: 'PERIOD_CLOSED' as const,
    periods: [{ ...ACTIVATION_PREVIEW.periods[0], closed: true }],
    closed_periods: ['2027-01'],
  };

  function renderHistory(routes: Record<string, RouteHandler> = {}, items = [APPLIED_ROW, ROLLED_BACK_ROW]) {
    return renderAt('/admin/imports', {
      [HISTORY]: () => history(items),
      [DETAILS_30]: () => jsonResponse(ROLLED_BACK_DETAILS),
      [ACTIVATION_PREVIEW_KEY]: () => jsonResponse(ACTIVATION_PREVIEW),
      ...routes,
    });
  }

  it('в истории видно, какая версия активна, а какую можно вернуть', async () => {
    renderHistory();
    await screen.findByText('Факт январь 2027.xlsx');

    // Активная версия помечена, кнопки «Сделать активной» у неё нет.
    expect(screen.getByText('Активна')).toBeInTheDocument();
    const buttons = Array.from(document.querySelectorAll('button')).filter(
      (element) => element.textContent?.trim() === 'Сделать активной',
    );
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).not.toBeDisabled();
    // Имя кнопки называет загрузку: в истории таких строк много.
    expect(buttons[0]).toHaveAccessibleName('Сделать активной загрузку № 30');
    // Возврат версии не говорит об удалении данных.
    expect(document.body).not.toHaveTextContent(/Удалить данные/);
  });

  it('окно активации показывает, что заменится, и обещает сохранность данных', async () => {
    const fetchMock = renderHistory();
    await screen.findByText('Факт январь 2027.xlsx');

    fireEvent.click(button('Сделать активной'));
    const modal = await dialog();
    await within(modal).findByText('После активации:');

    expect(modal).toHaveTextContent('Сделать версию активной?');
    expect(modal).toHaveTextContent('№ 30, версия 1');
    expect(modal).toHaveTextContent('Факт январь 2027.xlsx');
    expect(modal).toHaveTextContent(
      'Январь 2027 — заменит загрузку № 41 (версия 2, файл Синтетика 2027.xlsx)',
    );
    expect(modal).toHaveTextContent(/Данные не удаляются/);
    expect(modal).not.toHaveTextContent(/загруз(ите|ить) файл заново/i);

    fireEvent.click(button('Отмена', modal));
    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    expect(requestKeys(fetchMock)).not.toContain(ACTIVATE);
  });

  it('успешная активация: версия становится активной без повторной загрузки файла', async () => {
    let activated = false;
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () =>
        history(
          activated
            ? [
                { ...APPLIED_ROW, is_fully_active: false, active_periods: ['2027-02'] },
                { ...ROLLED_BACK_ROW, status: 'APPLIED', is_fully_active: true, active_periods: ['2027-01'] },
              ]
            : [APPLIED_ROW, ROLLED_BACK_ROW],
        ),
      [DETAILS_30]: () => jsonResponse(ROLLED_BACK_DETAILS),
      [ACTIVATION_PREVIEW_KEY]: () => jsonResponse(ACTIVATION_PREVIEW),
      [ACTIVATE]: () => {
        activated = true;
        return jsonResponse({
          changed: true,
          periods: ['2027-01'],
          details: { ...ROLLED_BACK_DETAILS, status: 'APPLIED', active_periods: ['2027-01'] },
        });
      },
    });
    await screen.findByText('Факт январь 2027.xlsx');

    fireEvent.click(button('Сделать активной'));
    const modal = await dialog();
    await within(modal).findByText('После активации:');
    fireEvent.click(button('Сделать активной', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.activated)).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(
      ([input, init]) => `${init?.method} ${String(input)}` === ACTIVATE,
    );
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    // Файл заново не отправлялся: активация — только переключение версий.
    expect(requestKeys(fetchMock)).not.toContain(UPLOAD);
    await waitFor(() =>
      expect(requestKeys(fetchMock).filter((key) => key === HISTORY)).toHaveLength(2),
    );
  });

  it('повторная активация ничего не меняет и говорит об этом', async () => {
    renderHistory({
      [ACTIVATE]: () =>
        jsonResponse({ changed: false, periods: [], details: ROLLED_BACK_DETAILS }),
    });
    await screen.findByText('Факт январь 2027.xlsx');

    fireEvent.click(button('Сделать активной'));
    const modal = await dialog();
    await within(modal).findByText('После активации:');
    fireEvent.click(button('Сделать активной', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.alreadyActive)).toBeInTheDocument();
  });

  it('закрытый период: причина названа, а окно показывает, какие месяцы открыть', async () => {
    const blocked = {
      ...ROLLED_BACK_ROW,
      can_activate: false,
      activation_block_reason: 'PERIOD_CLOSED' as const,
    };
    renderHistory(
      { [ACTIVATION_PREVIEW_KEY]: () => jsonResponse(CLOSED_PREVIEW) },
      [APPLIED_ROW, blocked],
    );
    await screen.findByText('Факт январь 2027.xlsx');

    // Закрытый месяц администратор может открыть сам, поэтому окно остаётся доступным.
    expect(button('Сделать активной')).not.toBeDisabled();
    expect(
      screen.getByLabelText(`Активация недоступна: ${IMPORT_MESSAGES.activationPeriodClosed}`),
    ).toBeInTheDocument();

    fireEvent.click(button('Сделать активной'));
    const modal = await dialog();
    expect(await within(modal).findByText(/Закрытые месяцы/)).toHaveTextContent('январь 2027');
    expect(within(modal).getByRole('link', { name: 'Перейти к периодам' })).toHaveAttribute(
      'href',
      '/admin/periods',
    );
    expect(button('Сделать активной', modal)).toBeDisabled();
  });

  it('запрет по статусу кнопку не открывает: окно ничего не добавит', async () => {
    const blocked = {
      ...ROLLED_BACK_ROW,
      can_activate: false,
      activation_block_reason: 'NEVER_APPLIED' as const,
    };
    renderHistory({}, [APPLIED_ROW, blocked]);
    await screen.findByText('Факт январь 2027.xlsx');

    expect(button('Сделать активной')).toBeDisabled();
    expect(
      screen.getByLabelText(`Активация недоступна: ${IMPORT_MESSAGES.activationNeverApplied}`),
    ).toBeInTheDocument();
  });

  it('отказ backend объясняется словами о переключении версии, история перечитывается', async () => {
    const fetchMock = renderHistory({ [ACTIVATE]: () => errorBody('PERIOD_CLOSED', 409) });
    await screen.findByText('Факт январь 2027.xlsx');

    fireEvent.click(button('Сделать активной'));
    const modal = await dialog();
    await within(modal).findByText('После активации:');
    fireEvent.click(button('Сделать активной', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.activationPeriodClosed)).toBeInTheDocument();
    await waitFor(() =>
      expect(requestKeys(fetchMock).filter((key) => key === HISTORY)).toHaveLength(2),
    );
  });

  it('если активация уже запрещена, окно объясняет причину и не даёт подтвердить', async () => {
    renderHistory({ [ACTIVATION_PREVIEW_KEY]: () => jsonResponse(CLOSED_PREVIEW) });
    await screen.findByText('Факт январь 2027.xlsx');

    fireEvent.click(button('Сделать активной'));
    const modal = await dialog();

    expect(
      await within(modal).findByText(IMPORT_MESSAGES.activationPeriodClosed),
    ).toBeInTheDocument();
    expect(within(modal).getByText(/Закрытые месяцы/)).toHaveTextContent('январь 2027');
    expect(within(modal).queryByText('После активации:')).not.toBeInTheDocument();
    expect(button('Сделать активной', modal)).toBeDisabled();
  });

  it('широкий экран: действия строки стоят в колонке «Действие»', async () => {
    useWideScreen();
    renderHistory();
    await screen.findByText('Факт январь 2027.xlsx');

    const headers = Array.from(document.querySelectorAll('th')).filter(
      (element) => element.textContent?.trim() === 'Действие',
    );
    expect(headers.length).toBeGreaterThan(0);
    expect(button('Сделать активной')).toBeInTheDocument();
    expect(button('Откатить')).toBeInTheDocument();
  });
});

describe('Отмена непринятой загрузки (Phase 2.5B)', () => {
  const CANCELLED_ROW = importItem({
    status: 'CANCELLED',
    can_cancel: false,
    cancel_block_reason: 'ALREADY_CANCELLED',
  });

  it('«Отменить загрузку» — только у непринятых; у применённой версии её нет', async () => {
    renderAt('/admin/imports', {
      [HISTORY]: () =>
        history([
          importItem(),
          importItem({ batch_id: 42, status: 'VALIDATION_FAILED', original_filename: 'С ошибками.xlsx' }),
          APPLIED_ROW,
          CANCELLED_ROW,
        ]),
    });
    await screen.findByText('С ошибками.xlsx');

    const buttons = Array.from(document.querySelectorAll('button')).filter(
      (element) => element.textContent?.trim() === 'Отменить загрузку',
    );
    expect(buttons).toHaveLength(2);
    expect(buttons[0]).toHaveAccessibleName('Отменить загрузку № 41');
    expect(screen.getByText('Отменён')).toBeInTheDocument();
  });

  it('окно отмены объясняет, что данные не затрагиваются, а запись остаётся', async () => {
    const fetchMock = renderAt('/admin/imports', { [HISTORY]: () => history([importItem()]) });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Отменить загрузку'));
    const modal = await dialog();

    expect(modal).toHaveTextContent('Отменить загрузку?');
    expect(modal).toHaveTextContent('файл — удалён из хранилища');
    expect(modal).toHaveTextContent(/бизнес-строк у неё нет/);
    expect(modal).toHaveTextContent(/останутся в истории/);

    fireEvent.click(button('Закрыть', modal));
    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
    expect(requestKeys(fetchMock)).not.toContain(CANCEL);
  });

  it('успешная отмена: сообщение, статус «Отменён» в истории', async () => {
    let cancelled = false;
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () => history([cancelled ? CANCELLED_ROW : importItem()]),
      [CANCEL]: () => {
        cancelled = true;
        return jsonResponse({
          changed: true,
          file_removed: true,
          details: {
            ...importDetails(),
            status: 'CANCELLED',
            can_cancel: false,
            cancel_block_reason: 'ALREADY_CANCELLED',
          },
        });
      },
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Отменить загрузку'));
    const modal = await dialog();
    fireEvent.click(button('Отменить загрузку', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.cancelled)).toBeInTheDocument();
    expect(await screen.findByText('Отменён')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(
      ([input, init]) => `${init?.method} ${String(input)}` === CANCEL,
    );
    expect(new Headers(call?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
  });

  it('повторная отмена ничего не меняет и говорит об этом', async () => {
    renderAt('/admin/imports', {
      [HISTORY]: () => history([importItem()]),
      [CANCEL]: () =>
        jsonResponse({ changed: false, file_removed: false, details: importDetails({ status: 'CANCELLED' }) }),
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Отменить загрузку'));
    const modal = await dialog();
    fireEvent.click(button('Отменить загрузку', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.cancelAlready)).toBeInTheDocument();
  });

  it('отказ backend объясняется по-русски, история перечитывается', async () => {
    const fetchMock = renderAt('/admin/imports', {
      [HISTORY]: () => history([importItem()]),
      [CANCEL]: () => errorBody('IMPORT_CANCEL_NOT_ALLOWED', 409),
    });
    await screen.findByText('Синтетика 2027.xlsx');

    fireEvent.click(button('Отменить загрузку'));
    const modal = await dialog();
    fireEvent.click(button('Отменить загрузку', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.cancelNotAllowed)).toBeInTheDocument();
    await waitFor(() =>
      expect(requestKeys(fetchMock).filter((key) => key === HISTORY)).toHaveLength(2),
    );
  });
});

describe('Выбор периодов активации (Phase 2.5C)', () => {
  const DETAILS_50 = 'GET /api/v1/admin/imports/50';
  const PREVIEW_50 = 'GET /api/v1/admin/imports/50/activation-preview';
  const ACTIVATE_50 = 'POST /api/v1/admin/imports/50/activate';

  /** Кнопка действия по доступному имени: в истории таких строк много. */
  function action(label: string): HTMLButtonElement {
    const found = document.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
    if (!found) {
      throw new Error(`action not found: ${label}`);
    }
    return found;
  }

  /** Ответ активации: интерфейсу важны сообщение и обновлённая история. */
  function activationResult(periods: string[]) {
    return {
      changed: true,
      selected_periods: periods,
      periods,
      no_op_periods: [],
      opened_periods: [],
      details: { ...PARTIAL_DETAILS, active_periods: periods },
    };
  }

  /** Предпросмотр отвечает по выбранным месяцам из строки запроса — как настоящий backend. */
  function previewHandler(override?: (selected: string[]) => unknown) {
    return (_init: RequestInit | undefined, url?: string) => {
      const selected = new URL(url ?? 'http://localhost/', 'http://localhost').searchParams.getAll(
        'periods',
      );
      const chosen = selected.length > 0 ? selected : [...YEAR_SCOPE];
      return jsonResponse(override ? override(chosen) : yearPreview(chosen));
    };
  }

  function renderYear(routes: Record<string, RouteHandler> = {}) {
    return renderAt('/admin/imports', {
      [HISTORY]: () => history([LATEST_YEAR_ROW, PARTIAL_ROW]),
      [DETAILS_50]: () => jsonResponse(PARTIAL_DETAILS),
      [PREVIEW_50]: previewHandler(),
      ...routes,
    });
  }

  async function openDialog() {
    await screen.findByText('Факт 2027 версия 1.xlsx');
    fireEvent.click(action('Сделать активной загрузку № 50'));
    const modal = await dialog();
    await within(modal).findByText('Какие периоды актуализировать');
    return modal;
  }

  function chooseMode(modal: HTMLElement, label: string) {
    fireEvent.click(within(modal).getByText(label, { selector: '.ant-segmented-item-label' }));
  }

  async function pick(modal: HTMLElement, label: string, options: string[]) {
    const select = within(modal).getByLabelText(label);
    fireEvent.mouseDown(select.closest('.ant-select') ?? select);
    for (const option of options) {
      const item = await waitFor(() => {
        const found = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option'))
          .filter((element) => element.textContent === option)
          .at(-1);
        if (!found) {
          throw new Error(`option not found: ${option}`);
        }
        return found;
      });
      fireEvent.click(item);
    }
  }

  function activatedBody(fetchMock: ReturnType<typeof renderAt>): unknown {
    const call = fetchMock.mock.calls.find(
      ([input, init]) => `${init?.method} ${String(input)}` === ACTIVATE_50,
    );
    return call?.[1]?.body === undefined ? undefined : JSON.parse(String(call[1].body));
  }

  it('история показывает частичную активность и точные месяцы', async () => {
    renderYear();
    await screen.findByText('Факт 2027 версия 1.xlsx');

    const badges = screen.getAllByText(/Частично активна/);
    expect(badges).toHaveLength(2);
    // Версия 1 активна в январе–марте, версия 2 — в остальных девяти месяцах.
    expect(screen.getByLabelText('Частично активна: 3 из 12')).toBeInTheDocument();
    expect(screen.getByLabelText('Частично активна: 9 из 12')).toBeInTheDocument();
    // Полностью активной версии в этой истории нет: метки «Активна» без уточнения тоже нет.
    expect(screen.queryByText('Активна', { exact: true })).not.toBeInTheDocument();
  });

  it('по умолчанию выбран весь год и лишнего запроса предпросмотра нет', async () => {
    const fetchMock = renderYear();
    const modal = await openDialog();

    expect(modal).toHaveTextContent('Январь 2027 — декабрь 2027');
    await within(modal).findByText('После активации:');
    const previews = requestKeys(fetchMock).filter((key) => key.startsWith(PREVIEW_50));
    expect(previews).toHaveLength(1);

    fireEvent.click(button('Сделать активной', modal));
    await waitFor(() => expect(activatedBody(fetchMock)).toBeUndefined());
  });

  it('один месяц: выбор уходит каноническим списком', async () => {
    const fetchMock = renderYear({ [ACTIVATE_50]: () => jsonResponse(activationResult(['2027-03'])) });
    const modal = await openDialog();

    chooseMode(modal, 'Месяц');
    await pick(modal, 'Месяцы', ['Март 2027']);
    await waitFor(() => expect(modal).toHaveTextContent('Выбрано: Март 2027'));
    await within(modal).findByText('После активации:');

    fireEvent.click(button('Сделать активной', modal));
    await waitFor(() => expect(activatedBody(fetchMock)).toEqual({ periods: ['2027-03'] }));
  });

  it('несколько месяцев: список остаётся отсортированным', async () => {
    const fetchMock = renderYear({ [ACTIVATE_50]: () => jsonResponse(activationResult(['2027-05', '2027-09'])) });
    const modal = await openDialog();

    chooseMode(modal, 'Месяц');
    await pick(modal, 'Месяцы', ['Сентябрь 2027', 'Май 2027']);
    await within(modal).findByText('После активации:');

    fireEvent.click(button('Сделать активной', modal));
    await waitFor(() =>
      expect(activatedBody(fetchMock)).toEqual({ periods: ['2027-05', '2027-09'] }),
    );
  });

  it('квартал разворачивается в три месяца', async () => {
    const fetchMock = renderYear({
      [ACTIVATE_50]: () => jsonResponse(activationResult(['2027-04', '2027-05', '2027-06'])),
    });
    const modal = await openDialog();

    chooseMode(modal, 'Квартал');
    await pick(modal, 'Кварталы', ['II квартал']);
    await waitFor(() => expect(modal).toHaveTextContent('Выбрано: Апрель 2027 — июнь 2027'));
    // Подтверждение доступно только после пересчёта предпросмотра под новый выбор.
    await within(modal).findByText('После активации:');

    fireEvent.click(button('Сделать активной', modal));
    await waitFor(() =>
      expect(activatedBody(fetchMock)).toEqual({ periods: ['2027-04', '2027-05', '2027-06'] }),
    );
  });

  it('несколько кварталов: второе полугодие одним выбором', async () => {
    const months = ['2027-07', '2027-08', '2027-09', '2027-10', '2027-11', '2027-12'];
    const fetchMock = renderYear({ [ACTIVATE_50]: () => jsonResponse(activationResult(months)) });
    const modal = await openDialog();

    chooseMode(modal, 'Квартал');
    await pick(modal, 'Кварталы', ['III квартал', 'IV квартал']);
    await within(modal).findByText('После активации:');

    fireEvent.click(button('Сделать активной', modal));
    await waitFor(() => expect(activatedBody(fetchMock)).toEqual({ periods: months }));
  });

  it('произвольный диапазон апрель–июль', async () => {
    const months = ['2027-04', '2027-05', '2027-06', '2027-07'];
    const fetchMock = renderYear({ [ACTIVATE_50]: () => jsonResponse(activationResult(months)) });
    const modal = await openDialog();

    chooseMode(modal, 'Диапазон');
    await pick(modal, 'Начало диапазона', ['Апрель 2027']);
    await pick(modal, 'Конец диапазона', ['Июль 2027']);
    await waitFor(() => expect(modal).toHaveTextContent('Выбрано: Апрель 2027 — июль 2027'));
    await within(modal).findByText('После активации:');

    fireEvent.click(button('Сделать активной', modal));
    await waitFor(() => expect(activatedBody(fetchMock)).toEqual({ periods: months }));
  });

  it('предпросмотр различает переключение и «без изменений»', async () => {
    renderYear();
    const modal = await openDialog();

    chooseMode(modal, 'Диапазон');
    await pick(modal, 'Начало диапазона', ['Февраль 2027']);
    await pick(modal, 'Конец диапазона', ['Апрель 2027']);
    await within(modal).findByText('После активации:');

    await waitFor(() =>
      expect(modal).toHaveTextContent('Февраль 2027 — версия уже активна, без изменений'),
    );
    expect(modal).toHaveTextContent(
      'Апрель 2027 — заменит загрузку № 51 (версия 2, файл Факт 2027 версия 2.xlsx)',
    );
    // В списке только выбранные месяцы: январь и май в нём не участвуют.
    expect(modal).not.toHaveTextContent('Январь 2027 —');
    expect(modal).not.toHaveTextContent('Май 2027 —');
  });

  it('закрытый месяц внутри выбора блокирует активацию и назван', async () => {
    const fetchMock = renderYear({
      [PREVIEW_50]: previewHandler((selected) => {
        const preview = yearPreview(selected);
        return {
          ...preview,
          can_activate: selected.includes('2027-05') ? false : preview.can_activate,
          activation_block_reason: selected.includes('2027-05') ? 'PERIOD_CLOSED' : null,
          closed_periods: selected.includes('2027-05') ? ['2027-05'] : [],
          periods: preview.periods.map((item) =>
            item.period === '2027-05' ? { ...item, closed: true } : item,
          ),
        };
      }),
    });
    const modal = await openDialog();

    chooseMode(modal, 'Квартал');
    await pick(modal, 'Кварталы', ['II квартал']);

    expect(await within(modal).findByText(/Закрытые месяцы/)).toHaveTextContent('май 2027');
    expect(within(modal).getByRole('link', { name: 'Перейти к периодам' })).toHaveAttribute(
      'href',
      '/admin/periods',
    );
    expect(button('Сделать активной', modal)).toBeDisabled();
    expect(requestKeys(fetchMock)).not.toContain(ACTIVATE_50);
  });

  it('пустой выбор не даёт подтвердить', async () => {
    renderYear();
    const modal = await openDialog();

    // Смена режима начинает выбор заново: пока месяц не выбран, подтверждать нечего.
    chooseMode(modal, 'Месяц');

    await waitFor(() => expect(button('Сделать активной', modal)).toBeDisabled());
    expect(modal).toHaveTextContent('Период не выбран');

    // Как только месяц выбран, подтверждение снова доступно.
    await pick(modal, 'Месяцы', ['Июнь 2027']);
    await waitFor(() => expect(button('Сделать активной', modal)).not.toBeDisabled());
  });

  it('отказ backend о периодах вне scope объясняется по-русски', async () => {
    const fetchMock = renderYear({
      [ACTIVATE_50]: () => errorBody('IMPORT_PERIODS_OUT_OF_SCOPE', 409),
    });
    const modal = await openDialog();

    chooseMode(modal, 'Месяц');
    await pick(modal, 'Месяцы', ['Июль 2027']);
    await within(modal).findByText('После активации:');
    fireEvent.click(button('Сделать активной', modal));

    expect(await screen.findByText(IMPORT_MESSAGES.activationOutOfScope)).toBeInTheDocument();
    await waitFor(() =>
      expect(requestKeys(fetchMock).filter((key) => key === HISTORY)).toHaveLength(2),
    );
  });

  it('годовой набор без выбора периодов: переключателя нет', async () => {
    renderAt('/admin/imports', {
      [HISTORY]: () => history([APPLIED_ROW, ROLLED_BACK_ROW]),
      [DETAILS]: () => jsonResponse(APPLIED),
      ['GET /api/v1/admin/imports/30']: () => jsonResponse(ROLLED_BACK_DETAILS),
      ['GET /api/v1/admin/imports/30/activation-preview']: () =>
        jsonResponse({ ...ACTIVATION_PREVIEW, supports_partial: false }),
    });
    await screen.findByText('Факт январь 2027.xlsx');

    fireEvent.click(action('Сделать активной загрузку № 30'));
    const modal = await dialog();
    await within(modal).findByText('После активации:');

    expect(within(modal).queryByText('Какие периоды актуализировать')).not.toBeInTheDocument();
    expect(within(modal).queryByLabelText('Режим выбора периодов')).not.toBeInTheDocument();
  });

  it('телефон: выбор периодов помещается и доступен', async () => {
    renderYear();
    const modal = await openDialog();

    chooseMode(modal, 'Квартал');
    await pick(modal, 'Кварталы', ['I квартал']);
    await waitFor(() => expect(modal).toHaveTextContent('Выбрано: Январь 2027 — март 2027'));
    expect(within(modal).getByLabelText('Режим выбора периодов')).toBeInTheDocument();
  });

  it('доступность: режимы и поля выбора имеют имена, диалог закрывается Escape', async () => {
    renderYear();
    const modal = await openDialog();

    expect(within(modal).getByLabelText('Режим выбора периодов')).toBeInTheDocument();
    chooseMode(modal, 'Месяц');
    expect(within(modal).getByLabelText('Месяцы')).toBeInTheDocument();
    chooseMode(modal, 'Диапазон');
    expect(within(modal).getByLabelText('Начало диапазона')).toBeInTheDocument();
    expect(within(modal).getByLabelText('Конец диапазона')).toBeInTheDocument();

    fireEvent.keyDown(modal, { key: 'Escape', code: 'Escape' });
    await waitFor(() => expect(document.querySelector('.ant-modal')).toBeNull());
  });
});

describe('Проверки группы и знака суммы в FIN_FACT (Phase 2.5D)', () => {
  const NEGATIVE_EXPENSE = importDetails({
    status: 'VALIDATED',
    can_apply: true,
    apply_block_reason: null,
    counts: { source_rows: 3, accepted_rows: 3, rejected_rows: 0, skipped_rows: 0, errors: 0, warnings: 1 },
    issues: [
      {
        severity: 'WARNING',
        code: 'NEGATIVE_EXPENSE_AMOUNT',
        message: 'отрицательная сумма расхода по категории «Топливо» (группа «Проект»): проверьте знак',
        sheet: 'Финансовый факт',
        row: 4,
        column: 'Сумма, млн ₽',
        value: '-1250000',
      },
    ],
  });

  const GROUP_MISMATCH = importDetails({
    status: 'VALIDATION_FAILED',
    can_apply: false,
    apply_block_reason: 'HAS_ERRORS',
    summary: null,
    counts: { source_rows: 3, accepted_rows: 2, rejected_rows: 1, skipped_rows: 0, errors: 1, warnings: 0 },
    issues: [
      {
        severity: 'ERROR',
        code: 'CATEGORY_GROUP_MISMATCH',
        message: 'указана группа «ФОТ», но категория «Топливо» относится к группе «Проект»',
        sheet: 'Финансовый факт',
        row: 3,
        column: 'Группа',
        value: 'ФОТ',
      },
    ],
  });

  it('отрицательный расход — предупреждение, применение остаётся доступным', async () => {
    renderDetails(NEGATIVE_EXPENSE);
    const card = (await screen.findByText('Замечания проверки')).closest('.ant-card') as HTMLElement;

    expect(within(card).getByText(/отрицательная сумма расхода по категории «Топливо»/)).toBeInTheDocument();
    expect(within(card).getByText('Предупреждение')).toBeInTheDocument();
    // Объяснение кода говорит, что знак система не исправляет.
    expect(within(card).getByText(/Система его не исправляет/)).toBeInTheDocument();
    // Предупреждение не запрещает применение: знак мог быть верным (сторно).
    expect(button('Применить данные')).not.toBeDisabled();
  });

  it('несовпадение группы и категории — ошибка, применение запрещено', async () => {
    renderDetails(GROUP_MISMATCH);
    const card = (await screen.findByText('Замечания проверки')).closest('.ant-card') as HTMLElement;

    expect(
      within(card).getByText(/указана группа «ФОТ», но категория «Топливо» относится к группе «Проект»/),
    ).toBeInTheDocument();
    expect(within(card).getByText('Ошибка')).toBeInTheDocument();
    expect(within(card).getByText(/Финансовый факт, строка 3, Группа/)).toBeInTheDocument();
    expect(within(card).getByText(/Группу определяет справочник категорий/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Применить данные' })).not.toBeInTheDocument();
    expect(await screen.findByText(IMPORT_MESSAGES.hasErrors)).toBeInTheDocument();
  });
});

describe('Замечания многолистовой книги (2.5L)', () => {
  const GGE_ERROR = importDetails({
    status: 'VALIDATION_FAILED',
    can_apply: false,
    apply_block_reason: 'HAS_ERRORS',
    summary: null,
    counts: { source_rows: 7, accepted_rows: 6, rejected_rows: 1, skipped_rows: 0, errors: 1, warnings: 1 },
    issues: [
      {
        severity: 'ERROR',
        code: 'REFERENCE_VALUE_UNKNOWN',
        message: 'значение отсутствует в справочнике «группа ГГЭ»',
        sheet: 'Лимиты ГГЭ',
        row: 3,
        column: 'Группа ГГЭ',
        value: 'НЕТ ТАКОЙ ГРУППЫ ГГЭ',
      },
      {
        severity: 'WARNING',
        code: 'BUDGET_MISSING',
        message: 'бюджет статьи не задан: остаток бюджета по ней не будет рассчитан',
        sheet: 'Лимиты',
        row: 5,
        column: 'Бюджет, млн ₽',
        value: null,
      },
    ],
  });

  it('на широком экране колонка «Лист» называет лист каждого замечания', async () => {
    useWideScreen();
    renderDetails(GGE_ERROR);
    const card = (await screen.findByText('Замечания проверки')).closest('.ant-card') as HTMLElement;

    // Без листа «строка 3» в книге из двух листов — не место, а загадка.
    // Заголовок колонки antd дублируется в скрытом измерительном ряду — важно, что он есть.
    expect(within(card).getAllByText('Лист').length).toBeGreaterThan(0);
    expect(within(card).getAllByText('Лимиты ГГЭ').length).toBeGreaterThan(0);
    expect(within(card).getAllByText('Лимиты').length).toBeGreaterThan(0);
    expect(within(card).getAllByText('3').length).toBeGreaterThan(0);
    expect(within(card).getAllByText('Группа ГГЭ').length).toBeGreaterThan(0);
    expect(
      within(card).getByText(/значение отсутствует в справочнике «группа ГГЭ»/),
    ).toBeInTheDocument();
  });

  it('на узком экране место замечания по-прежнему одной строкой', async () => {
    renderDetails(GGE_ERROR);
    const card = (await screen.findByText('Замечания проверки')).closest('.ant-card') as HTMLElement;

    expect(within(card).getByText(/Лимиты ГГЭ, строка 3, Группа ГГЭ/)).toBeInTheDocument();
    expect(within(card).queryByText('Лист')).not.toBeInTheDocument();
  });
});
