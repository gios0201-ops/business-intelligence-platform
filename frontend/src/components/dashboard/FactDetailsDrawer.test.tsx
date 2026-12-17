import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../../api/client';
import type { FactDetailsFetcher } from '../../api/dashboard';
import { FACT_DETAILS_TOTAL_ROWS, factDetailsPage } from '../../test/fixtures/dashboard';
import { FactDetailsDrawer, type FactDetailsTarget } from './FactDetailsDrawer';

// Testing Library приводит неразрывные пробелы форматтеров к обычным.
const SPACE = ' ';

const TARGET: FactDetailsTarget = {
  group: 'PAYROLL',
  category: 'SALARY',
  title: 'Заработная плата + НДФЛ',
};

function renderDrawer(fetcher: FactDetailsFetcher) {
  return render(
    <FactDetailsDrawer
      open
      target={TARGET}
      period={{ year: 2026, month: 3, quarter: null, group: null, category: null }}
      onClose={() => undefined}
      fetcher={fetcher}
    />,
  );
}

/**
 * В тестовом окружении `matchMedia` ни на что не отвечает «да» — это экран телефона. Полная
 * таблица — раскладка широкого экрана, поэтому по умолчанию тесты идут на нём.
 */
const narrowMatchMedia = window.matchMedia;
beforeEach(() => {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
});
afterEach(() => {
  window.matchMedia = narrowMatchMedia;
});

function pageFetcher() {
  return vi.fn<FactDetailsFetcher>(async (params) => factDetailsPage(params.offset, params.limit));
}

describe('Детализация факта', () => {
  it('строки выбранной статьи с суммами-строками и явным «—» вместо пустых значений', async () => {
    const fetcher = pageFetcher();
    renderDrawer(fetcher);

    expect((await screen.findAllByText('Площадка А'))[0]).toBeInTheDocument();
    expect(screen.getAllByText(`200,00${SPACE}₽`).length).toBeGreaterThan(0);
    // Отрицательная сумма остаётся видимой, а не прячется.
    expect(screen.getAllByText(`−50,00${SPACE}₽`).length).toBeGreaterThan(0);
    expect(screen.getAllByText('—').length).toBeGreaterThan(0);
    expect(screen.getByText('Детализация: Заработная плата + НДФЛ')).toBeInTheDocument();
    expect(screen.getByText(/строк всего: 120/)).toBeInTheDocument();

    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toMatchObject({
      year: 2026,
      month: 3,
      group: 'PAYROLL',
      category: 'SALARY',
      offset: 0,
    });
  });

  it('дата операции показывается датой, суточной аналитики не обещается', async () => {
    renderDrawer(pageFetcher());

    expect((await screen.findAllByText('Площадка А'))[0]).toBeInTheDocument();
    expect(screen.getAllByText('01.03.2025').length).toBeGreaterThan(0);
    expect(screen.getByText(/дата операции — первое число месяца/)).toBeInTheDocument();
    expect(screen.getByText(/Площадка известна только по строкам факта/)).toBeInTheDocument();
  });

  it('на телефоне — категория и сумма, остальное второй строкой, дата (всегда 1-е число) скрыта', async () => {
    window.matchMedia = narrowMatchMedia;
    renderDrawer(pageFetcher());

    expect((await screen.findAllByText('Площадка А'))[0]).toBeInTheDocument();
    const headers = screen.getAllByRole('columnheader').map((cell) => cell.textContent);
    expect(headers).toEqual(['Категория', 'Сумма']);
    expect(screen.getAllByText(`200,00${SPACE}₽`).length).toBeGreaterThan(0);
    expect(screen.queryByText('01.03.2025')).not.toBeInTheDocument();
  });

  it('следующая страница запрашивается у backend смещением, а не режется на клиенте', async () => {
    const fetcher = pageFetcher();
    renderDrawer(fetcher);

    expect((await screen.findAllByText('Площадка А'))[0]).toBeInTheDocument();
    const firstPageRows = fetcher.mock.results.length;
    expect(firstPageRows).toBe(1);

    fireEvent.click(screen.getByTitle('2'));

    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(fetcher.mock.calls[1]?.[0]).toMatchObject({ offset: 50, limit: 50 });
    expect(await screen.findByText('BATCH-22/50')).toBeInTheDocument();
    expect(FACT_DETAILS_TOTAL_ROWS).toBe(120);
  });

  it('отказ API — понятное сообщение с повтором, а не пустая таблица', async () => {
    const fetcher = vi
      .fn<FactDetailsFetcher>()
      .mockRejectedValueOnce(new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 }))
      .mockImplementation(async (params) => factDetailsPage(params.offset, params.limit));
    renderDrawer(fetcher);

    expect(await screen.findByText('Не удалось загрузить детализацию')).toBeInTheDocument();
    expect(screen.queryByText(/INTERNAL_ERROR|500/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Повторить' }));

    expect((await screen.findAllByText('Площадка А'))[0]).toBeInTheDocument();
  });

  it('закрытая панель ничего не запрашивает', () => {
    const fetcher = pageFetcher();
    render(
      <FactDetailsDrawer
        open={false}
        target={null}
        period={{ year: 2026, month: 3, quarter: null, group: null, category: null }}
        onClose={() => undefined}
        fetcher={fetcher}
      />,
    );

    expect(fetcher).not.toHaveBeenCalled();
  });
});
