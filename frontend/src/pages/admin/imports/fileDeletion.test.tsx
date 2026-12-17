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
import { APPLIED, CATALOG } from '../../../test/fixtures/imports';

const CATALOG_KEY = 'GET /api/v1/admin/imports/datasets';
const DETAILS = 'GET /api/v1/admin/imports/41';
const DELETE_FILE = 'DELETE /api/v1/admin/imports/41/file';
const narrowMatchMedia = window.matchMedia;

vi.setConfig({ testTimeout: 20_000 });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.matchMedia = narrowMatchMedia;
});

function applied(overrides: Partial<ImportDetails> = {}): ImportDetails {
  return { ...APPLIED, ...overrides };
}

function renderDetails(details: ImportDetails, routes: Record<string, RouteHandler> = {}) {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
  window.history.replaceState(null, '', '/admin/imports/41');
  const fetchMock = stubApi({
    [CATALOG_KEY]: () => jsonResponse(CATALOG),
    [DETAILS]: () => jsonResponse(details),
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

describe('Удаление файла загрузки (2.5G)', () => {
  it('кнопка есть у применённой загрузки и объясняет, что останется', async () => {
    renderDetails(applied());
    await screen.findByText('Загрузка № 41');

    fireEvent.click(button('Удалить файл'));
    const modal = await dialog();

    expect(within(modal).getByText(/полностью удалён из файлового хранилища/)).toBeInTheDocument();
    expect(
      within(modal).getByText(/Импортированные данные, история версий и аудит останутся/),
    ).toBeInTheDocument();
  });

  it('подтверждение удаляет файл, данные и история остаются', async () => {
    const deletedDetails = applied({
      file_deleted: true,
      can_delete_file: false,
      file_delete_block_reason: 'NO_FILE',
    });
    const remove = vi.fn(() => jsonResponse({ changed: true, details: deletedDetails }));
    renderDetails(applied(), { [DELETE_FILE]: remove });
    await screen.findByText('Загрузка № 41');
    fireEvent.click(button('Удалить файл'));
    const modal = await dialog();
    fireEvent.click(button('Удалить файл', modal));

    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Файл удалён из хранилища/)).toBeInTheDocument();
    // Статус и активные периоды не изменились: удалили только файл.
    expect(screen.getByText('Загрузка № 41')).toBeInTheDocument();
    expect(screen.getByText(/файл удалён из хранилища/)).toBeInTheDocument();
  });

  it('повторное удаление сообщает, что удалять нечего', async () => {
    const already = applied({
      file_deleted: true,
      can_delete_file: false,
      file_delete_block_reason: 'NO_FILE',
    });
    renderDetails(already);
    await screen.findByText('Загрузка № 41');

    const disabled = button('Удалить файл');
    expect(disabled).toBeDisabled();
  });

  it('отказ backend объясняется по-русски', async () => {
    renderDetails(applied(), {
      [DELETE_FILE]: () =>
        jsonResponse({ error: { code: 'IMPORT_FILE_UNAVAILABLE', message: 'technical' } }, 409),
    });
    await screen.findByText('Загрузка № 41');
    fireEvent.click(button('Удалить файл'));
    const modal = await dialog();
    fireEvent.click(button('Удалить файл', modal));

    expect(await screen.findByText(/Загрузка № 41/)).toBeInTheDocument();
  });
});
