import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/client';
import type { DashboardFetcher, FactDetailsFetcher } from '../api/dashboard';
import type { DashboardResponse, PeriodCatalog } from '../api/types';
import type { DashboardExporter } from '../hooks/useDashboardExport';
import { renderAuthenticated } from '../test/auth';
import {
  closedMonthDashboard,
  dashboardPeriodCatalog,
  factDetailsPage,
  multiYearPeriodCatalog,
  selectedComparisonDashboard,
} from '../test/fixtures/dashboard';
import { DashboardPage } from './DashboardPage';

vi.setConfig({ testTimeout: 20_000 });

function renderDashboard(
  url: string,
  exporter?: DashboardExporter,
  catalog: PeriodCatalog = dashboardPeriodCatalog,
) {
  window.history.replaceState(null, '', url);
  const fetcher = vi.fn<DashboardFetcher>(async () => closedMonthDashboard);
  const detailsFetcher = vi.fn<FactDetailsFetcher>(async (params) =>
    factDetailsPage(params.offset, params.limit),
  );
  const catalogLoader = vi.fn(async () => catalog);
  renderAuthenticated(
    <DashboardPage
      fetcher={fetcher}
      detailsFetcher={detailsFetcher}
      exporter={exporter}
      catalogLoader={catalogLoader}
    />,
  );
  return { fetcher, detailsFetcher, catalogLoader };
}

async function waitForDashboard() {
  await screen.findByRole('status', { name: 'Статус данных' });
}

/** Выбор значения в antd Select: открыть список по подписи и щёлкнуть вариант. */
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

function lastQuery(fetcher: ReturnType<typeof renderDashboard>['fetcher']) {
  return fetcher.mock.calls[fetcher.mock.calls.length - 1]?.[0];
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Dashboard: фильтры справочника', () => {
  it('выбор группы попадает в адрес и в запрос', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&month=3');
    await waitForDashboard();

    await choose('Группа', 'ФОТ');

    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=3&group=PAYROLL'));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(lastQuery(fetcher)).toMatchObject({ year: 2026, month: 3, group: 'PAYROLL' });
  });

  it('статья выбирается из категорий выбранной группы', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&month=3&group=PAYROLL');
    await waitForDashboard();

    await choose('Статья', 'Страховые взносы');

    await waitFor(() =>
      expect(window.location.search).toBe('?year=2026&month=3&group=PAYROLL&category=SOCIAL_INS'),
    );
    expect(lastQuery(fetcher)).toMatchObject({ group: 'PAYROLL', category: 'SOCIAL_INS' });
  });

  it('смена группы снимает статью из другой группы', async () => {
    renderDashboard('/dashboard?year=2026&month=3&group=PAYROLL&category=SOCIAL_INS');
    await waitForDashboard();

    await choose('Группа', 'Проект');

    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=3&group=PROJECT'));
  });

  it('«Сбросить фильтры» убирает и группу, и статью', async () => {
    renderDashboard('/dashboard?year=2026&month=3&group=PAYROLL&category=SOCIAL_INS');
    await waitForDashboard();

    fireEvent.click(screen.getByRole('button', { name: 'Сбросить фильтры' }));

    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=3'));
    expect(screen.queryByRole('button', { name: 'Сбросить фильтры' })).not.toBeInTheDocument();
  });

  it('после выбора группы в списке остаются остальные группы', async () => {
    // Ответ с фильтром содержит только выбранную группу: справочник фильтров берётся из
    // последнего ответа без фильтра, иначе сменить группу было бы уже нельзя.
    window.history.replaceState(null, '', '/dashboard?year=2026&month=3');
    const narrowed: DashboardResponse = {
      ...closedMonthDashboard,
      filters: { group: 'PAYROLL', category: null },
      plan_fact: {
        groups: closedMonthDashboard.plan_fact.groups.filter((group) => group.code === 'PAYROLL'),
      },
    };
    const fetcher = vi.fn<DashboardFetcher>(async (period) =>
      period.group === 'PAYROLL' ? narrowed : closedMonthDashboard,
    );
    renderAuthenticated(
      <DashboardPage fetcher={fetcher} catalogLoader={async () => dashboardPeriodCatalog} />,
    );
    await waitForDashboard();

    await choose('Группа', 'ФОТ');
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));

    fireEvent.mouseDown(screen.getByLabelText('Группа').closest('.ant-select') as HTMLElement);
    const options = await waitFor(() => {
      const found = Array.from(document.querySelectorAll('.ant-select-item-option')).map(
        (item) => item.textContent,
      );
      if (found.length === 0) {
        throw new Error('no options');
      }
      return found;
    });

    expect(options).toContain('Проект');
  });

  it('неизвестный код фильтра в адресе не уходит в API', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&month=3&group=нет такой группы');
    await waitForDashboard();

    expect(lastQuery(fetcher)).toMatchObject({ group: null });
    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=3'));
  });
});

describe('Dashboard: режим периода', () => {
  it('месяц и квартал не встречаются в адресе вместе', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&month=8');
    await waitForDashboard();

    fireEvent.click(screen.getByRole('radio', { name: 'Квартал' }));

    await waitFor(() => expect(window.location.search).toBe('?year=2026&quarter=3'));
    expect(window.location.search).not.toContain('month=');
    await waitFor(() => expect(lastQuery(fetcher)).toMatchObject({ month: null, quarter: 3 }));

    fireEvent.click(screen.getByRole('radio', { name: 'Месяц' }));
    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=7'));
  });

  it('месяц и квартал в адресе одновременно — адрес исправляется в пользу месяца', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&month=8&quarter=2');
    await waitForDashboard();

    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=8'));
    expect(lastQuery(fetcher)).toMatchObject({ month: 8, quarter: null });
  });

  it('«Весь год» убирает и месяц, и квартал', async () => {
    renderDashboard('/dashboard?year=2026&quarter=2');
    await waitForDashboard();

    fireEvent.click(screen.getByRole('radio', { name: 'Весь год' }));

    await waitFor(() => expect(window.location.search).toBe('?year=2026'));
  });
});

describe('Dashboard: выгрузка', () => {
  it('кнопка «Экспорт» скачивает файл текущего среза', async () => {
    const created = vi.fn(() => 'blob:export');
    const revoked = vi.fn();
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
    const exporter = vi.fn<DashboardExporter>(async () => ({
      blob: new Blob(['xlsx']),
      fileName: 'dashboard-2026-03.xlsx',
    }));
    renderDashboard('/dashboard?year=2026&month=3&group=PAYROLL', exporter);
    await waitForDashboard();

    fireEvent.click(screen.getByRole('button', { name: 'Экспорт' }));

    await waitFor(() => expect(exporter).toHaveBeenCalledTimes(1));
    expect(exporter.mock.calls[0]?.[0]).toMatchObject({ year: 2026, month: 3, group: 'PAYROLL' });
    await waitFor(() => expect(revoked).toHaveBeenCalledWith('blob:export'));
  });

  it('отказ выгрузки объясняется, а не молчит', async () => {
    const exporter = vi.fn<DashboardExporter>(async () =>
      Promise.reject(new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 })),
    );
    renderDashboard('/dashboard?year=2026&month=3', exporter);
    await waitForDashboard();

    fireEvent.click(screen.getByRole('button', { name: 'Экспорт' }));

    const notice = await screen.findByText('Не удалось выгрузить данные. Попробуйте ещё раз.');
    expect(notice).toBeInTheDocument();
    // Код и статус ответа пользователю не показываются.
    expect(screen.queryByText(/INTERNAL_ERROR/)).not.toBeInTheDocument();
  });
});

describe('Dashboard: детализация из таблиц', () => {
  it('щелчок по статье плана и факта открывает строки факта', async () => {
    const { detailsFetcher } = renderDashboard('/dashboard?year=2026&month=3');
    await waitForDashboard();

    // Карточку таблицы ищем по имени самой таблицы: заголовок блока даёт раздел страницы.
    const table = screen.getByRole('table', { name: 'План и факт по статьям' })
      .closest('.ant-card') as HTMLElement;
    fireEvent.click(within(table).getByText('ФОТ'));

    expect(await screen.findByText('Детализация: ФОТ')).toBeInTheDocument();
    expect(detailsFetcher.mock.calls[0]?.[0]).toMatchObject({
      year: 2026,
      month: 3,
      group: 'PAYROLL',
      category: null,
    });
  });
});

describe('Dashboard: выбор периода сравнения (Phase 1.1)', () => {
  it('выбранная база попадает в адрес и в запрос; календарь — один запрос на страницу', async () => {
    const { fetcher, catalogLoader } = renderDashboard('/dashboard?year=2026&month=3');
    await waitForDashboard();

    await choose('Период сравнения', 'Январь 2026');

    await waitFor(() =>
      expect(window.location.search).toBe('?year=2026&month=3&compare_year=2026&compare_month=1'),
    );
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(lastQuery(fetcher)).toMatchObject({ month: 3, compareYear: 2026, compareMonth: 1 });
    // Годы фильтра и варианты базы — из одного календаря: второго запроса нет.
    expect(catalogLoader).toHaveBeenCalledTimes(1);
  });

  it('перезагрузка по ссылке сохраняет базу, экспорт выгружает то же сравнение', async () => {
    const exporter = vi.fn<DashboardExporter>(async () => ({ blob: new Blob(['x']), fileName: 'a.xlsx' }));
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: vi.fn() }));
    const { fetcher } = renderDashboard(
      '/dashboard?year=2026&month=3&compare_year=2026&compare_month=1',
      exporter,
    );
    await waitForDashboard();

    expect(fetcher.mock.calls[0]?.[0]).toMatchObject({ compareYear: 2026, compareMonth: 1 });
    fireEvent.click(screen.getByRole('button', { name: 'Экспорт' }));
    await waitFor(() => expect(exporter).toHaveBeenCalledTimes(1));
    expect(exporter.mock.calls[0]?.[0]).toMatchObject({ month: 3, compareYear: 2026, compareMonth: 1 });
  });

  it('смена режима сбрасывает базу: квартал с месяцем не сравнивается', async () => {
    renderDashboard('/dashboard?year=2026&month=3&compare_year=2026&compare_month=1');
    await waitForDashboard();

    fireEvent.click(screen.getByText('Квартал'));

    await waitFor(() => expect(window.location.search).toMatch(/^\?year=2026&quarter=\d$/));
  });

  it('«Предыдущий период» возвращает прежнюю ссылку и прежний запрос', async () => {
    window.history.replaceState(null, '', '/dashboard?year=2026&month=3&compare_year=2026&compare_month=1');
    // Ответ соответствует запросу: с выбранной базой — сравнение с ней, без — с предыдущим.
    const fetcher = vi.fn<DashboardFetcher>(async (period) =>
      period.compareMonth != null ? selectedComparisonDashboard : closedMonthDashboard,
    );
    renderAuthenticated(
      <DashboardPage fetcher={fetcher} catalogLoader={async () => dashboardPeriodCatalog} />,
    );
    await waitForDashboard();

    fireEvent.click(await screen.findByRole('button', { name: 'Предыдущий период' }));

    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=3'));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(lastQuery(fetcher)).not.toHaveProperty('compareMonth');
  });
});

describe('Dashboard: годы фильтра из календаря периодов', () => {
  function yearOptions(): string[] {
    fireEvent.mouseDown(screen.getByLabelText('Год').closest('.ant-select') ?? screen.getByLabelText('Год'));
    return Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option')).map(
      (item) => item.textContent ?? '',
    );
  }

  it('сейчас данные только за 2026 год — в фильтре один 2026', async () => {
    renderDashboard('/dashboard?year=2026&month=3');
    await waitForDashboard();

    await waitFor(() => expect(yearOptions()).toEqual(['2026']));
  });

  it('данные за 2025 и 2026: оба года; переключение на 2025 — в адресе и в запросе', async () => {
    const { fetcher, catalogLoader } = renderDashboard(
      '/dashboard?year=2026&month=3&compare_year=2026&compare_month=1',
      undefined,
      multiYearPeriodCatalog,
    );
    await waitForDashboard();
    await waitFor(() => expect(yearOptions()).toEqual(['2025', '2026']));

    await choose('Год', '2025');

    // Базу сравнения другого года выбор основного года не ломает.
    await waitFor(() =>
      expect(window.location.search).toBe('?year=2025&month=3&compare_year=2026&compare_month=1'),
    );
    await waitFor(() => expect(lastQuery(fetcher)).toMatchObject({ year: 2025, month: 3 }));
    expect(lastQuery(fetcher)).toMatchObject({ compareYear: 2026, compareMonth: 1 });
    expect(catalogLoader).toHaveBeenCalledTimes(1);
  });

  it('несколько лет: база сравнения из другого года выбирается из того же календаря', async () => {
    const { fetcher, catalogLoader } = renderDashboard(
      '/dashboard?year=2026&month=3',
      undefined,
      multiYearPeriodCatalog,
    );
    await waitForDashboard();

    // Ответ-фикстура описывает март 2025: он основной и недоступен, январь 2025 — выбирается.
    await choose('Период сравнения', 'Январь 2025');

    await waitFor(() =>
      expect(window.location.search).toBe('?year=2026&month=3&compare_year=2025&compare_month=1'),
    );
    await waitFor(() => expect(lastQuery(fetcher)).toMatchObject({ compareYear: 2025, compareMonth: 1 }));
    expect(catalogLoader).toHaveBeenCalledTimes(1);
  });

  it('год без данных в адресе: не падает, показывает год с данными и говорит об этом', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2025&month=3');
    await waitForDashboard();

    expect(screen.getByText('За 2025 год данных нет — показан 2026 год')).toBeInTheDocument();
    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=3'));
    // Расчёт за год без данных не запрашивается даже на мгновение.
    expect(fetcher.mock.calls.every(([period]) => period.year === 2026)).toBe(true);
  });

  it('календарь не загрузился — понятная ошибка с повтором, Dashboard не запрашивается', async () => {
    window.history.replaceState(null, '', '/dashboard?year=2026');
    const fetcher = vi.fn<DashboardFetcher>(async () => closedMonthDashboard);
    const catalogLoader = vi
      .fn<() => Promise<PeriodCatalog>>()
      .mockRejectedValueOnce(new ApiError('network'))
      .mockResolvedValueOnce(dashboardPeriodCatalog);
    renderAuthenticated(<DashboardPage fetcher={fetcher} catalogLoader={catalogLoader} />);

    fireEvent.click(await screen.findByRole('button', { name: 'Повторить' }));

    await waitForDashboard();
    expect(catalogLoader).toHaveBeenCalledTimes(2);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});

describe('Dashboard: диапазон месяцев (2.5C)', () => {
  /**
   * Выбор границы диапазона: у обоих списков одинаковые варианты, поэтому вариант ищется
   * внутри списка своего поля (`aria-controls` указывает на его контейнер).
   */
  async function chooseBound(id: string, option: string) {
    const input = document.querySelector<HTMLElement>(`#${id}`);
    if (!input) {
      throw new Error(`select not found: ${id}`);
    }
    fireEvent.mouseDown(input.closest('.ant-select') ?? input);
    const item = await waitFor(() => {
      const list = document.querySelector(`#${id}_list`)?.parentElement ?? document;
      const found = Array.from(list.querySelectorAll<HTMLElement>('.ant-select-item-option')).find(
        (element) => element.textContent === option,
      );
      if (!found) {
        throw new Error(`option not found: ${option}`);
      }
      return found;
    });
    fireEvent.click(item);
  }

  it('режим «Диапазон» подставляет границы, уходит в адрес и в запрос', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&month=4');
    await waitForDashboard();

    fireEvent.click(screen.getByRole('radio', { name: 'Диапазон' }));

    // По умолчанию диапазон начинается с выбранного месяца и длится квартал.
    await waitFor(() =>
      expect(window.location.search).toBe('?year=2026&period_from=2026-04&period_to=2026-06'),
    );
    await waitFor(() =>
      expect(lastQuery(fetcher)).toMatchObject({
        month: null,
        quarter: null,
        periodFrom: '2026-04',
        periodTo: '2026-06',
      }),
    );
  });

  it('границы выбираются списками и не переворачиваются', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&period_from=2026-04&period_to=2026-06');
    await waitForDashboard();

    await chooseBound('dashboard-period-to', 'Сентябрь');
    await waitFor(() =>
      expect(lastQuery(fetcher)).toMatchObject({ periodFrom: '2026-04', periodTo: '2026-09' }),
    );

    // Начало позже конца: конец подтягивается следом, перевёрнутого диапазона не возникает.
    await chooseBound('dashboard-period-from', 'Ноябрь');
    await waitFor(() =>
      expect(window.location.search).toBe('?year=2026&period_from=2026-11&period_to=2026-11'),
    );
    await waitFor(() =>
      expect(lastQuery(fetcher)).toMatchObject({ periodFrom: '2026-11', periodTo: '2026-11' }),
    );
  });

  it('адрес с диапазоном восстанавливается при загрузке страницы', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&period_from=2026-02&period_to=2026-05');
    await waitForDashboard();

    expect(window.location.search).toBe('?year=2026&period_from=2026-02&period_to=2026-05');
    expect(lastQuery(fetcher)).toMatchObject({ periodFrom: '2026-02', periodTo: '2026-05' });
    // Выбран режим диапазона: на экране поля его границ, а не месяц или квартал.
    expect(screen.getByLabelText('С')).toBeInTheDocument();
    expect(screen.getByLabelText('по')).toBeInTheDocument();
    expect(document.querySelector('#dashboard-month')).toBeNull();
  });

  it('некорректный диапазон в адресе не уходит в API', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&period_from=2026-09&period_to=2026-03');
    await waitForDashboard();

    await waitFor(() => expect(window.location.search).toBe('?year=2026'));
    expect(lastQuery(fetcher)).toMatchObject({ periodFrom: null, periodTo: null });
  });

  it('переход из диапазона в месяц очищает границы', async () => {
    const { fetcher } = renderDashboard('/dashboard?year=2026&period_from=2026-04&period_to=2026-07');
    await waitForDashboard();

    fireEvent.click(screen.getByRole('radio', { name: 'Месяц' }));

    await waitFor(() => expect(window.location.search).toBe('?year=2026&month=1'));
    expect(lastQuery(fetcher)).toMatchObject({ periodFrom: null, periodTo: null, month: 1 });
  });
});
