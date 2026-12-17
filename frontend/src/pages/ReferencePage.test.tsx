// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/client';
import type { ReferenceExporter, ReferenceFetcher, ReferencePeriod } from '../api/reference';
import type { ReferenceResponse } from '../api/types';
import { renderAuthenticated } from '../test/auth';
import { multiYearPeriodCatalog } from '../test/fixtures/dashboard';
import {
  monthReference,
  rangeReference,
  zeroExpensesReference,
} from '../test/fixtures/reference';
import { ReferencePage } from './ReferencePage';

const loadCatalog = async () => multiYearPeriodCatalog;

/**
 * В тестовом окружении `matchMedia` ни на что не отвечает «да» — это экран телефона. Таблица
 * состава — раскладка широкого экрана, поэтому по умолчанию тесты идут на нём.
 */
const narrowMatchMedia = window.matchMedia;
beforeEach(() => {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
});
afterEach(() => {
  window.matchMedia = narrowMatchMedia;
  vi.unstubAllGlobals();
});

function renderReference({
  response = monthReference,
  url = '/reference?year=2026&month=8',
  exporter,
}: {
  response?: ReferenceResponse | ApiError;
  url?: string;
  exporter?: ReferenceExporter;
} = {}) {
  window.history.replaceState(null, '', url);
  const calls: ReferencePeriod[] = [];
  const fetcher = vi.fn<ReferenceFetcher>(async (period) => {
    calls.push(period);
    if (response instanceof ApiError) {
      throw response;
    }
    return response;
  });
  const view = renderAuthenticated(
    <ReferencePage fetcher={fetcher} exporter={exporter} catalogLoader={loadCatalog} />,
  );
  return { fetcher, calls, ...view };
}

function sectionTable(title: string): HTMLElement {
  const table = document.querySelector<HTMLElement>(`table[aria-label="${title}: состав"]`);
  if (!table) {
    throw new Error(`table not found: ${title}`);
  }
  return table;
}

function row(key: string): HTMLElement {
  const found = document.querySelector<HTMLElement>(`tr[data-row-key="${key}"]`);
  if (!found) {
    throw new Error(`row not found: ${key}`);
  }
  return found;
}

describe('Справка (Phase 2.5E)', () => {
  it('таблицы имеют широкие центрированные колонки, локальную прокрутку и различимую иерархию', async () => {
    renderReference();
    await screen.findByText('ФОТ');

    for (const title of ['Доходы', 'Расходы']) {
      const table = sectionTable(title);
      expect(table.closest('.bi-reference-table')).not.toBeNull();
      expect(table.closest('.ant-table-content')).toHaveStyle({ overflowX: 'auto' });
      for (const header of within(table).getAllByRole('columnheader')) {
        expect(header).toHaveStyle({ textAlign: 'center' });
      }
      expect(table.querySelector('col')).toHaveStyle({ width: '420px' });
      for (const cell of table.querySelectorAll('tbody tr[data-row-key] td')) {
        expect(cell).toHaveStyle({ textAlign: 'center' });
      }
    }
    expect(row('PAYROLL')).toHaveClass('bi-reference-group');
    expect(row('PAYROLL:SALARY')).toHaveClass('bi-reference-item');
    expect(screen.getByText('Заработная плата + НДФЛ').closest('.bi-reference-item-name')).not.toBeNull();
    expect(row('PAYROLL').querySelector('.bi-reference-value')).toBeInTheDocument();
    expect(screen.getByText('Выполнение_СМР')).toHaveClass('bi-reference-technical-name');
  });

  it('1. месяц: итоги разделов, группы и доли от итога раздела', async () => {
    const { calls } = renderReference();

    await screen.findByText('ФОТ');
    expect(calls[0]).toMatchObject({ year: 2026, month: 8 });
    expect(screen.getByText('Период: август 2026')).toBeInTheDocument();
    // Итог раздела — знаменатель долей: 1000 из 2000 — это 50 %.
    expect(within(row('PAYROLL')).getByText('50,00 %')).toBeInTheDocument();
    expect(within(row('PERSONNEL')).getByText('30,00 %')).toBeInTheDocument();
    expect(sectionTable('Доходы')).toBeInTheDocument();
    expect(sectionTable('Расходы')).toBeInTheDocument();
  });

  it('2. полный состав показан сразу, а «Свернуть» оставляет только группы (2.5L)', async () => {
    renderReference();
    await screen.findByText('ФОТ');

    // Страница открывается развёрнутой: статьи видны без единого щелчка.
    expect(screen.getByText('Страховые взносы')).toBeInTheDocument();
    expect(screen.getByText('Заработная плата + НДФЛ')).toBeInTheDocument();
    expect(screen.getByText('Услуги по организации питания')).toBeInTheDocument();
    expect(screen.getByText('Топливо')).toBeInTheDocument();
    expect(screen.getByText('Выполнение_СМР')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Свернуть состав статей' }));
    expect(screen.queryByText('Страховые взносы')).not.toBeInTheDocument();
    expect(screen.getByText('ФОТ')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Показать все статьи состава' }));
    expect(await screen.findByText('Страховые взносы')).toBeInTheDocument();
  });

  it('2в. в тексте страницы нет буквальных HTML-сущностей (2.5L)', async () => {
    renderReference();
    await screen.findByText('ФОТ');

    expect(document.body.textContent ?? '').not.toMatch(/&(#x?[0-9A-Fa-f]+|[A-Za-z]+);/u);
  });

  it('2а. кнопка состава сообщает состояние вспомогательным технологиям', async () => {
    renderReference();
    await screen.findByText('ФОТ');

    const button = screen.getByRole('button', { name: 'Свернуть состав статей' });
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(button).toHaveTextContent('Свернуть');

    fireEvent.click(button);
    const collapsed = screen.getByRole('button', { name: 'Показать все статьи состава' });
    expect(collapsed).toHaveAttribute('aria-expanded', 'false');
    expect(collapsed).toHaveTextContent('Показать все');
  });

  it('2б. выгрузка Excel не зависит от того, свёрнут ли состав (2.5L)', async () => {
    const exporter = vi.fn().mockResolvedValue({ blob: new Blob(['x']), fileName: 'ref.xlsx' });
    renderReference({ exporter });
    await screen.findByText('ФОТ');

    fireEvent.click(screen.getByRole('button', { name: 'Свернуть состав статей' }));
    fireEvent.click(screen.getByRole('button', { name: /Скачать Excel/u }));

    await waitFor(() => expect(exporter).toHaveBeenCalledTimes(1));
    // В запрос уходит только период: экран на состав файла не влияет.
    expect(exporter.mock.calls[0][0]).toMatchObject({ year: expect.any(Number) });
  });

  it('3. группа без данных остаётся строкой без суммы: нулём её не подменяют', async () => {
    renderReference();
    await screen.findByText('Прочие расходы');

    const cells = within(row('OTHER')).getAllByText('—');
    expect(cells.length).toBeGreaterThanOrEqual(2);
    expect(within(row('OTHER')).queryByText('0,00')).not.toBeInTheDocument();
  });

  it('4. нулевой итог раздела: доля не определена, а не ноль процентов', async () => {
    renderReference({ response: zeroExpensesReference });
    await screen.findByText('ФОТ');

    expect(within(row('PAYROLL')).queryByText('0,00 %')).not.toBeInTheDocument();
    expect(within(row('PAYROLL')).getByText('—')).toBeInTheDocument();
  });

  it('5. диапазон месяцев: период называют метаданные ответа', async () => {
    const { calls } = renderReference({
      response: rangeReference,
      url: '/reference?year=2026&period_from=2026-04&period_to=2026-06',
    });

    await screen.findByText('ФОТ');
    expect(calls[0]).toMatchObject({ periodFrom: '2026-04', periodTo: '2026-06' });
    expect(screen.getByText('Период: апрель–июнь 2026')).toBeInTheDocument();
    expect(screen.getByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).toBeInTheDocument();
  });

  it('6. «Скачать Excel» запрашивает файл за выбранный период', async () => {
    const exporter = vi.fn<ReferenceExporter>(async () => ({
      blob: new Blob(['x']),
      fileName: 'reference.xlsx',
    }));
    renderReference({ exporter });
    await screen.findByText('ФОТ');

    fireEvent.click(
      screen.getByRole('button', { name: 'Скачать Excel со Справкой за выбранный период' }),
    );
    await waitFor(() => expect(exporter).toHaveBeenCalledTimes(1));
    expect(exporter.mock.calls[0]?.[0]).toMatchObject({ year: 2026, month: 8 });
  });

  it('6.1. выгрузка диапазона забирает именно выбранные месяцы', async () => {
    const exporter = vi.fn<ReferenceExporter>(async () => ({
      blob: new Blob(['x']),
      fileName: 'nova-bi-reference-2026-04_2026-07.xlsx',
    }));
    renderReference({
      response: rangeReference,
      url: '/reference?year=2026&period_from=2026-04&period_to=2026-06',
      exporter,
    });
    await screen.findByText('ФОТ');

    fireEvent.click(
      screen.getByRole('button', { name: 'Скачать Excel со Справкой за выбранный период' }),
    );
    await waitFor(() => expect(exporter).toHaveBeenCalledTimes(1));
    expect(exporter.mock.calls[0]?.[0]).toMatchObject({
      year: 2026,
      periodFrom: '2026-04',
      periodTo: '2026-06',
    });
  });

  it('6.2. отказ выгрузки объясняется пользователю, страница остаётся', async () => {
    const exporter = vi.fn<ReferenceExporter>(async () => {
      throw new ApiError('network');
    });
    renderReference({ exporter });
    await screen.findByText('ФОТ');

    fireEvent.click(
      screen.getByRole('button', { name: 'Скачать Excel со Справкой за выбранный период' }),
    );

    expect(await screen.findByText(/Не удалось выгрузить справку/)).toBeInTheDocument();
    expect(screen.getByText('ФОТ')).toBeInTheDocument();
  });

  it('7. отказ API — сообщение об ошибке с повтором, а не пустая таблица', async () => {
    renderReference({ response: new ApiError('network') });

    expect(await screen.findByRole('button', { name: 'Повторить' })).toBeInTheDocument();
    expect(document.querySelector('table[aria-label="Расходы: состав"]')).toBeNull();
  });
});
