import { fireEvent, render, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../../../App';
import { ADMIN_SESSION, fakeAuthApi, jsonResponse, stubApi } from '../../../test/auth';
import { CATALOG, importItem } from '../../../test/fixtures/imports';
import { saveDownloadedFile } from '../../../utils/download';

vi.mock('../../../utils/download', () => ({ saveFile: vi.fn(), saveDownloadedFile: vi.fn() }));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

function renderHistory(deleted = false, failure = false) {
  window.history.replaceState(null, '', '/admin/imports');
  const item = importItem({ status: 'APPLIED', file_deleted: deleted });
  const fetchMock = stubApi({
    'GET /api/v1/admin/imports/datasets': () => jsonResponse(CATALOG),
    'GET /api/v1/admin/imports?limit=20&offset=0': () => jsonResponse({ items: [item], total: 1, limit: 20, offset: 0 }),
    'GET /api/v1/admin/imports/41/file': () => failure
      ? jsonResponse({ error: { code: 'IMPORT_FILE_UNAVAILABLE', message: 'private/server/path' } }, 409)
      : new Response('original-bytes', { headers: { 'Content-Disposition': 'attachment; filename="original.xlsx"' } }),
  });
  render(<App authApi={fakeAuthApi({ getMe: vi.fn(async () => ADMIN_SESSION) })} />);
  return fetchMock;
}

// Тот же подход, что в AdminImports.test.tsx: role traversal antd в jsdom очень медленный.
async function downloadButton(): Promise<HTMLButtonElement> {
  return waitFor(() => {
    const button = document.querySelector<HTMLButtonElement>(
      'button[aria-label="Скачать Excel загрузки № 41"]',
    );
    expect(button).not.toBeNull();
    return button!;
  });
}

describe('Скачивание оригинала применённой загрузки', () => {
  it('сохраняет файл, не применяет и не откатывает данные', async () => {
    const fetchMock = renderHistory();
    const button = await downloadButton();
    fireEvent.click(button);
    await waitFor(() => expect(saveDownloadedFile).toHaveBeenCalledOnce());
    await waitFor(() => expect(button).toBeEnabled());
    await waitFor(() => expect(button).not.toHaveClass('ant-btn-loading'));
    expect(fetchMock.mock.calls.every(([, init]) => init?.method === 'GET')).toBe(true);
  });

  it('удалённый оригинал не предлагает скачать', async () => {
    renderHistory(true);
    expect(await downloadButton()).toBeDisabled();
  });

  it('ошибка безопасна, loading снимается и можно повторить попытку', async () => {
    const fetchMock = renderHistory(false, true);
    const button = await downloadButton();
    fireEvent.click(button);
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/41/file'))).toHaveLength(1));
    await waitFor(() => expect(button).toBeEnabled());
    const retry = await downloadButton();
    await waitFor(() => {
      expect(retry).toBeEnabled();
      expect(retry).not.toHaveClass('ant-btn-loading');
    });
    expect(document.body.textContent).not.toContain('private/server/path');
    await waitFor(() => expect(document.body.textContent).toContain(
      'Исходный Excel недоступен: файл удалён, отсутствует или повреждён.',
    ));
    expect(saveDownloadedFile).not.toHaveBeenCalled();
    fireEvent.click(retry);
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/41/file'))).toHaveLength(2));
  });
});
