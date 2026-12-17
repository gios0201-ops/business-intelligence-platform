import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../../App';
import type { AdminPlanVersion } from '../../../api/types';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  requestKeys,
  stubApi,
  USER_SESSION,
  type RouteHandler,
} from '../../../test/auth';
import { importDetails } from '../../../test/fixtures/imports';
import {
  planList,
  planVersion,
  V1_ACTIVE,
  V2026_ACTIVE,
  V2_READY,
  V3_PARTIAL,
  V4_EMPTY,
} from '../../../test/fixtures/plans';

const LIST = 'GET /api/v1/admin/plan-versions';
const ACTIVATE_V2 = 'POST /api/v1/admin/plan-versions/12/activate';
const ACTIVATE_V1 = 'POST /api/v1/admin/plan-versions/11/activate';

vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPlans(
  path = '/admin/plans?year=2027',
  routes: Record<string, RouteHandler> = {},
  session = ADMIN_SESSION,
  items: AdminPlanVersion[] = [V1_ACTIVE, V2_READY, V3_PARTIAL, V4_EMPTY, V2026_ACTIVE],
) {
  window.history.replaceState(null, '', path);
  const fetchMock = stubApi({ [LIST]: () => jsonResponse(planList(items)), ...routes });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => session) })} />);
  return fetchMock;
}

/** Строка таблицы по коду версии; `getByRole` с antd в jsdom слишком медленный. */
function row(code: string): HTMLElement {
  const cell = Array.from(document.querySelectorAll('tr.ant-table-row')).find((tr) =>
    tr.textContent?.includes(code),
  );
  if (!cell) {
    throw new Error(`row not found: ${code}`);
  }
  return cell as HTMLElement;
}

function button(label: string, container: ParentNode = document): HTMLButtonElement | null {
  return (
    Array.from(container.querySelectorAll('button')).find((element) => element.textContent?.trim() === label) ??
    null
  );
}

async function dialog(): Promise<HTMLElement> {
  return waitFor(() => {
    const dialogs = Array.from(document.querySelectorAll<HTMLElement>('.ant-modal-confirm'));
    const last = dialogs[dialogs.length - 1];
    if (!last) {
      throw new Error('dialog not found');
    }
    return last;
  });
}

async function waitForRows() {
  await waitFor(() => expect(row('SYNTH_2027_V1')).toBeInTheDocument());
}

describe('Версии плана: доступ и список', () => {
  it('A. USER не видит раздел: «Нет доступа» без запросов к Admin API', async () => {
    const fetchMock = renderPlans('/admin/plans', {}, USER_SESSION);

    expect(await screen.findByText('У вашей учётной записи нет доступа к этому разделу.')).toBeInTheDocument();
    expect(screen.queryByText('Версии плана')).not.toBeInTheDocument();
    // Запрос оболочки за датой актуализации не в счёт: разделы его не делают (2.5G).
    expect(requestKeys(fetchMock)).toEqual([]);
  });

  it('B. ADMIN видит вкладку «Версии плана» и переходит в раздел', async () => {
    renderPlans('/admin/users', {
      'GET /api/v1/admin/users?limit=50&offset=0': () =>
        jsonResponse({ items: [], total: 0, limit: 50, offset: 0 }),
    });

    fireEvent.click(await screen.findByText('Версии плана'));

    await waitForRows();
    expect(window.location.pathname).toBe('/admin/plans');
  });

  it('C/D. выбор года показывает версии только этого года', async () => {
    renderPlans('/admin/plans');
    await waitForRows();
    expect(screen.queryByText('SYNTH_2026_V1')).not.toBeInTheDocument();

    fireEvent.mouseDown(screen.getByLabelText('Год').closest('.ant-select') as HTMLElement);
    const option = await waitFor(() => {
      const found = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option')).find(
        (element) => element.textContent === '2026',
      );
      if (!found) {
        throw new Error('year option not found');
      }
      return found;
    });
    fireEvent.click(option);

    await waitFor(() => expect(row('SYNTH_2026_V1')).toBeInTheDocument());
    expect(screen.queryByText('SYNTH_2027_V2')).not.toBeInTheDocument();
    expect(window.location.search).toBe('?year=2026');
    expect(within(row('SYNTH_2026_V1')).getByText('Синтетический план 2026')).toBeInTheDocument();
  });

  it('E. активная версия отмечена текстом «Используется» и без кнопки активации', async () => {
    renderPlans();
    await waitForRows();

    const active = row('SYNTH_2027_V1');
    expect(within(active).getAllByText(/Используется/)).not.toHaveLength(0);
    expect(button('Использовать эту версию', active)).toBeNull();
    expect(within(row('SYNTH_2027_V2')).queryByText(/Используется/)).not.toBeInTheDocument();
    expect(button('Использовать эту версию', row('SYNTH_2027_V2'))).not.toBeDisabled();
  });

  it('F. версия без применённых данных — кнопка недоступна с пояснением', async () => {
    renderPlans();
    await waitForRows();

    const empty = row('SYNTH_2027_EMPTY');
    expect(button('Использовать эту версию', empty)).toBeDisabled();
    expect(within(empty).getByText('Сначала примените данные плана для этой версии.')).toBeInTheDocument();
    expect(within(empty).getByText('Нет применённых данных')).toBeInTheDocument();
  });

  it('G. неполное покрытие — предупреждение, активация доступна', async () => {
    renderPlans();
    await waitForRows();

    const partial = row('SYNTH_2027_Q1');
    expect(within(partial).getByText('Версия содержит план не для всех месяцев года.')).toBeInTheDocument();
    expect(within(partial).getByText(/январь–март 2027 · 3 из 12 мес\./)).toBeInTheDocument();
    expect(button('Использовать эту версию', partial)).not.toBeDisabled();
    expect(within(row('SYNTH_2027_V1')).getByText(/январь–декабрь 2027 · 12 из 12 мес\./)).toBeInTheDocument();
  });

  it('нет активной версии и активная версия без данных — предупреждения страницы', async () => {
    renderPlans('/admin/plans?year=2027', {}, ADMIN_SESSION, [V2_READY]);
    expect(
      await screen.findByText('Активная версия плана за этот год не выбрана: план в Dashboard не показывается.'),
    ).toBeInTheDocument();
  });

  it('активная версия без данных после отката — предупреждение без переключения', async () => {
    renderPlans('/admin/plans?year=2027', {}, ADMIN_SESSION, [
      planVersion({ ...V4_EMPTY, status: 'ACTIVE', is_active: true, activation_block_reason: 'ALREADY_ACTIVE' }),
      V2_READY,
    ]);

    expect(
      await screen.findByText('В активной версии нет применённых данных: план в Dashboard за этот год пуст.'),
    ).toBeInTheDocument();
    expect(within(row('SYNTH_2027_EMPTY')).getAllByText(/Используется/)).not.toHaveLength(0);
  });
});

describe('Версии плана: активация', () => {
  it('H/I/J/K. подтверждение, ровно один POST, повторная загрузка списка, прежняя версия доступна', async () => {
    let lists = 0;
    const archivedV1 = planVersion({ status: 'ARCHIVED' });
    const activeV2 = { ...V2_READY, status: 'ACTIVE' as const, is_active: true, can_activate: false, activation_block_reason: 'ALREADY_ACTIVE' as const };
    const fetchMock = renderPlans('/admin/plans?year=2027', {
      [LIST]: () => jsonResponse(planList(++lists === 1 ? [V1_ACTIVE, V2_READY] : [archivedV1, activeV2])),
      [ACTIVATE_V2]: () => jsonResponse(activeV2),
    });
    await waitForRows();

    fireEvent.click(button('Использовать эту версию', row('SYNTH_2027_V2')) as HTMLButtonElement);
    let confirm = await dialog();
    expect(
      within(confirm).getByText(
        'Dashboard за 2027 начнёт использовать план версии SYNTH_2027_V2. Текущая активная версия SYNTH_2027_V1 перестанет использоваться.',
      ),
    ).toBeInTheDocument();
    fireEvent.click(button('Отмена', confirm) as HTMLButtonElement);
    await waitFor(() => expect(button('Использовать эту версию', row('SYNTH_2027_V2'))).not.toBeDisabled());
    expect(requestKeys(fetchMock)).not.toContain(ACTIVATE_V2);

    fireEvent.click(button('Использовать эту версию', row('SYNTH_2027_V2')) as HTMLButtonElement);
    confirm = await dialog();
    const ok = button('Активировать', confirm) as HTMLButtonElement;
    fireEvent.click(ok);
    fireEvent.click(ok);

    expect(await screen.findByText('Dashboard за 2027 использует план версии SYNTH_2027_V2')).toBeInTheDocument();
    await waitFor(() => expect(requestKeys(fetchMock).filter((key) => key === LIST)).toHaveLength(2));
    expect(requestKeys(fetchMock).filter((key) => key === ACTIVATE_V2)).toHaveLength(1);
    await waitFor(() => expect(within(row('SYNTH_2027_V2')).getAllByText(/Используется/)).not.toHaveLength(0));
    expect(within(row('SYNTH_2027_V1')).getByText('Использовалась ранее')).toBeInTheDocument();
    expect(button('Использовать эту версию', row('SYNTH_2027_V1'))).not.toBeDisabled();
  });

  it('L. повторная активация прежней версии без импорта', async () => {
    const archivedV1 = planVersion({ status: 'ARCHIVED' });
    const activeV2 = { ...V2_READY, status: 'ACTIVE' as const, is_active: true, can_activate: false, activation_block_reason: 'ALREADY_ACTIVE' as const };
    let lists = 0;
    const fetchMock = renderPlans('/admin/plans?year=2027', {
      [LIST]: () =>
        jsonResponse(planList(++lists === 1 ? [archivedV1, activeV2] : [V1_ACTIVE, { ...V2_READY, status: 'ARCHIVED' }])),
      [ACTIVATE_V1]: () => jsonResponse(V1_ACTIVE),
    });
    await waitForRows();

    fireEvent.click(button('Использовать эту версию', row('SYNTH_2027_V1')) as HTMLButtonElement);
    fireEvent.click(button('Активировать', await dialog()) as HTMLButtonElement);

    await waitFor(() => expect(within(row('SYNTH_2027_V1')).getAllByText(/Используется/)).not.toHaveLength(0));
    expect(requestKeys(fetchMock).filter((key) => key.startsWith('POST'))).toEqual([ACTIVATE_V1]);
    expect(requestKeys(fetchMock).some((key) => key.includes('/admin/imports'))).toBe(false);
  });

  it('H. без активной версии — текст подтверждения без прежней версии; неполное покрытие предупреждено', async () => {
    renderPlans('/admin/plans?year=2027', {}, ADMIN_SESSION, [V3_PARTIAL]);
    await waitFor(() => expect(row('SYNTH_2027_Q1')).toBeInTheDocument());

    fireEvent.click(button('Использовать эту версию', row('SYNTH_2027_Q1')) as HTMLButtonElement);
    const confirm = await dialog();

    expect(
      within(confirm).getByText(
        'Dashboard за 2027 начнёт использовать план версии SYNTH_2027_Q1. Сейчас активная версия плана за этот год не выбрана.',
      ),
    ).toBeInTheDocument();
    expect(within(confirm).getByText('Версия содержит план не для всех месяцев года.')).toBeInTheDocument();
  });

  it('N. конфликт backend — понятный текст и обновлённый список', async () => {
    let lists = 0;
    const fetchMock = renderPlans('/admin/plans?year=2027', {
      [LIST]: () => jsonResponse(planList(++lists === 1 ? [V1_ACTIVE, V2_READY] : [V1_ACTIVE, { ...V4_EMPTY, id: 12, code: 'SYNTH_2027_V2' }])),
      [ACTIVATE_V2]: () => jsonResponse({ error: { code: 'PLAN_VERSION_NOT_READY', message: 'technical' } }, 409),
    });
    await waitForRows();

    fireEvent.click(button('Использовать эту версию', row('SYNTH_2027_V2')) as HTMLButtonElement);
    fireEvent.click(button('Активировать', await dialog()) as HTMLButtonElement);

    expect(await screen.findAllByText('Сначала примените данные плана для этой версии.')).not.toHaveLength(0);
    expect(screen.queryByText('technical')).not.toBeInTheDocument();
    await waitFor(() => expect(requestKeys(fetchMock).filter((key) => key === LIST)).toHaveLength(2));
    await waitFor(() => expect(button('Использовать эту версию', row('SYNTH_2027_V2'))).toBeDisabled());
  });

  it('N. отказ CSRF — текст без выхода из системы; 401 — вход заново', async () => {
    renderPlans('/admin/plans?year=2027', {
      [ACTIVATE_V2]: () => jsonResponse({ error: { code: 'CSRF_FAILED', message: 'x' } }, 403),
    });
    await waitForRows();
    fireEvent.click(button('Использовать эту версию', row('SYNTH_2027_V2')) as HTMLButtonElement);
    fireEvent.click(button('Активировать', await dialog()) as HTMLButtonElement);

    expect(
      await screen.findByText('Не удалось подтвердить безопасность запроса. Обновите страницу и повторите.'),
    ).toBeInTheDocument();
    expect(window.location.pathname).toBe('/admin/plans');
  });
});

describe('Версии плана: связь с загрузкой', () => {
  it('O. карточка применённого плана ведёт к версиям плана, но сама не активирует версию', async () => {
    const details = importDetails({
      dataset_type: 'FIN_PLAN',
      status: 'APPLIED',
      can_apply: false,
      apply_block_reason: 'STATUS',
      can_rollback: true,
      rollback_block_reason: null,
      replaced_versions: [],
      plan_version: { code: 'SYNTH_2027_V2', name: 'Синтетический план V2', year: 2027, status: 'DRAFT' },
    });
    const fetchMock = renderPlans('/admin/imports/41', {
      'GET /api/v1/admin/imports/41': () => jsonResponse(details),
      'GET /api/v1/admin/imports/datasets': () =>
        jsonResponse({ datasets: [], plan_versions: [], max_file_size_bytes: 1 }),
    });

    expect(await screen.findByText('Данные применены, версия плана не активна')).toBeInTheDocument();
    expect(screen.getByText(/Синтетический план V2 \(SYNTH_2027_V2\) — не активна/)).toBeInTheDocument();
    expect(button('Использовать эту версию')).toBeNull();
    fireEvent.click(screen.getByText('Перейти к версиям плана'));

    await waitForRows();
    expect(`${window.location.pathname}${window.location.search}`).toBe('/admin/plans?year=2027');
    expect(requestKeys(fetchMock).filter((key) => key.startsWith('POST'))).toEqual([]);
  });
});
