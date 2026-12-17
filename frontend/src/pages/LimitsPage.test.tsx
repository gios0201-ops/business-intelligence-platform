// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from '../App';
import { ApiError } from '../api/client';
import type {
  GgeGroupFetcher,
  LimitArticleFetcher,
  LimitsExporter,
  LimitsFetcher,
} from '../api/limits';
import type { AuthSession, LimitsReport } from '../api/types';
import {
  ADMIN_SESSION,
  fakeAuthApi,
  jsonResponse,
  NO_ROLE_SESSION,
  renderAuthenticated,
  requestKeys,
  stubApi,
  USER_SESSION,
} from '../test/auth';
import { multiYearPeriodCatalog } from '../test/fixtures/dashboard';
import {
  limitsReport,
  limitsReportFor,
  materialsGroup,
  noBudgetArticle,
  noLimitsInputReport,
  overheadGroup,
  overheadGroupDetail,
  withinArticleDetail,
} from '../test/fixtures/limits';
import { LimitsPage } from './LimitsPage';

// Testing Library приводит неразрывные пробелы форматтеров к обычным.
const MINUS = '−';

const loadCatalog = async () => multiYearPeriodCatalog;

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
  vi.unstubAllGlobals();
});

function renderLimits({
  response = limitsReport,
  url = '/limits?year=2026',
  exporter,
  articleDetail = withinArticleDetail,
  groupDetail = overheadGroupDetail,
}: {
  response?: LimitsReport | ApiError | ((year: number) => LimitsReport);
  url?: string;
  exporter?: LimitsExporter;
  articleDetail?: typeof withinArticleDetail;
  groupDetail?: typeof overheadGroupDetail;
} = {}) {
  window.history.replaceState(null, '', url);
  const fetcher = vi.fn<LimitsFetcher>(async (year) => {
    if (response instanceof ApiError) {
      throw response;
    }
    return typeof response === 'function' ? response(year) : response;
  });
  const articleFetcher = vi.fn<LimitArticleFetcher>(async () => articleDetail);
  const groupFetcher = vi.fn<GgeGroupFetcher>(async () => groupDetail);
  const view = renderAuthenticated(
    <LimitsPage
      fetcher={fetcher}
      articleFetcher={articleFetcher}
      groupFetcher={groupFetcher}
      exporter={exporter}
      catalogLoader={loadCatalog}
    />,
  );
  return { fetcher, articleFetcher, groupFetcher, auth: view.auth };
}

async function waitForArticles() {
  await screen.findByText('Материалы синтетические');
}

function articleRow(code: string): HTMLElement {
  const found = document.querySelector<HTMLElement>(`tr[data-row-key="${code}"]`);
  if (!found) {
    throw new Error(`row not found: ${code}`);
  }
  return found;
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

describe('Лимиты: состояния страницы', () => {
  it('1. доступные лимиты — все статьи и группы из ответа, метаданные года', async () => {
    const { fetcher } = renderLimits();
    await waitForArticles();

    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toBe(2026);
    for (const article of limitsReport.articles) {
      expect(articleRow(article.code)).toBeInTheDocument();
    }
    expect(articleRow('SYN_GGE_MAT')).toBeInTheDocument();
    expect(articleRow('SYN_GGE_OVH')).toBeInTheDocument();
    expect(
      screen.getByText(
        /По состоянию на весь год · файл загрузки на 30\.06\.2026 · версия загрузки 2/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Закрыто по текущий период: июль 2026')).toBeInTheDocument();
    expect(screen.getByText('Предварительно: по август 2026')).toBeInTheDocument();
    // Сводка — подсчёт статусов backend по официальному набору.
    expect(
      screen.getByText(
        'По статьям (официально): превышение — 1, остаток меньше 10 % — 1, нет данных — 1, в лимите — 4.',
      ),
    ).toBeInTheDocument();
  });

  it('2. NO_LIMITS_INPUT — бизнес-состояние: без таблиц, нулей и ошибки', async () => {
    renderLimits({ response: noLimitsInputReport() });

    expect(await screen.findByText('Лимиты за 2026 год не загружены')).toBeInTheDocument();
    expect(screen.getByText(/Это не ошибка и не нулевые лимиты/)).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.queryByText(/₽|%/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Не удалось|Нет связи/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Повторить' })).not.toBeInTheDocument();
    // Технический код причины пользователю не показывается.
    expect(screen.queryByText(/NO_LIMITS_INPUT/)).not.toBeInTheDocument();
  });

  it('3. ошибка API отличается от NO_LIMITS_INPUT и повторяется', async () => {
    const { fetcher } = renderLimits({
      response: new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 }),
    });

    expect(await screen.findByText('Не удалось загрузить лимиты')).toBeInTheDocument();
    expect(screen.queryByText(/не загружены/)).not.toBeInTheDocument();
    expect(screen.queryByText(/INTERNAL_ERROR/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Повторить' }));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
  });

  it('3a. нет связи — сетевая ошибка, а не отсутствие лимитов', async () => {
    renderLimits({ response: new ApiError('network') });

    expect(await screen.findByText('Нет связи с сервером')).toBeInTheDocument();
    expect(screen.queryByText(/не загружены/)).not.toBeInTheDocument();
  });

  it('до ответа — скелетон, а не нулевые лимиты', () => {
    window.history.replaceState(null, '', '/limits?year=2026');
    renderAuthenticated(<LimitsPage fetcher={() => new Promise(() => undefined)} catalogLoader={loadCatalog} />);

    expect(screen.getByLabelText('Загрузка лимитов')).toBeInTheDocument();
    expect(screen.queryByText(/₽|%/)).not.toBeInTheDocument();
  });

  it('403 — «Нет доступа» вместо ошибки загрузки', async () => {
    renderLimits({ response: new ApiError('domain', { code: 'FORBIDDEN', status: 403 }) });
    expect(await screen.findByText('Нет доступа')).toBeInTheDocument();
  });

  it('401 завершает сессию во frontend', async () => {
    const { auth } = renderLimits({ response: new ApiError('domain', { code: 'AUTH_REQUIRED', status: 401 }) });
    await waitFor(() => expect(auth.endSession).toHaveBeenCalled());
  });
});

describe('Лимиты: статьи', () => {
  it('4. таблица показывает только официальный набор с бизнес-заголовками', async () => {
    renderLimits();
    await waitForArticles();

    const headers = screen.getAllByRole('columnheader').map((cell) => cell.textContent ?? '');
    expect(headers.some((text) => text.startsWith('Официально · закрытые месяцы по июль 2026'))).toBe(true);
    expect(headers).toContain('Факт на 30.06.2026');
    expect(headers).toContain('Накопительно');
    expect(headers).toContain('Использовано лимита');
    expect(headers.some((text) => text.startsWith('Предварительно ·'))).toBe(false);
    const within1 = within(articleRow('SYN_WITHIN'));
    expect(within1.getByText('700 ₽')).toBeInTheDocument();
    expect(within1.queryByText('750 ₽')).not.toBeInTheDocument();
    expect(within1.getByLabelText('официально: В лимите')).toBeInTheDocument();
    expect(within1.queryByLabelText('предварительно: В лимите')).not.toBeInTheDocument();
    expect(within1.queryByText(/SYN_WITHIN|ТМЦ|ГГЭ SYN_GGE_MAT/u)).not.toBeInTheDocument();
    expect(within1.queryByText('на 30.06.2026')).not.toBeInTheDocument();
  });

  it('5. NO_DATA — «—» и «Нет данных» с причиной, а не ноль', async () => {
    renderLimits();
    await waitForArticles();

    const noData = within(articleRow('SYN_NOBUDGET'));
    expect(noData.queryByText(/^0 ₽$|^0,00 %$/)).not.toBeInTheDocument();
    expect(noData.getAllByText('—').length).toBeGreaterThan(3);
    expect(noData.getByLabelText('официально: Нет данных: бюджет не задан')).toBeInTheDocument();
    expect(noData.queryByLabelText('предварительно: Нет данных: бюджет не задан')).not.toBeInTheDocument();
    expect(noData.queryByText('дата исторического факта не задана')).not.toBeInTheDocument();
  });

  it('6. реальный ноль факта остаётся нулём', async () => {
    renderLimits();
    await waitForArticles();

    const zero = within(articleRow('SYN_ZERO'));
    expect(zero.getAllByText('0 ₽').length).toBeGreaterThan(0);
    expect(zero.getAllByText('0,00 %').length).toBeGreaterThan(0);
    expect(zero.getByLabelText('официально: В лимите')).toBeInTheDocument();
  });

  it('7–8. статусы: в лимите с превышением 0,00 %, превышение — с процентом backend', async () => {
    renderLimits();
    await waitForArticles();

    const inside = within(articleRow('SYN_WITHIN'));
    expect(inside.getAllByText('0,00 %').length).toBeGreaterThan(0);
    expect(inside.getByLabelText('официально: В лимите')).toHaveTextContent('✓ В лимите');

    const over = within(articleRow('SYN_OVER'));
    expect(over.getByLabelText('официально: Превышение 25,00 %')).toHaveTextContent('▲ Превышение 25,00 %');
    expect(over.queryByLabelText('предварительно: Превышение 30,00 %')).not.toBeInTheDocument();
  });

  it('9. остаток меньше 10 % — предупреждение по признаку backend', async () => {
    renderLimits();
    await waitForArticles();

    const warning = within(articleRow('SYN_WARN'));
    // В таблице остаётся только официальный статус с предупреждением backend.
    expect(warning.getAllByText('Остаток меньше 10 %')).toHaveLength(1);
    expect(warning.getByLabelText('официально: В лимите')).toBeInTheDocument();
    expect(warning.queryByLabelText('предварительно: Превышение 4,00 %')).not.toBeInTheDocument();
  });

  it('10. остаток ровно 10,00 % — без предупреждения', async () => {
    renderLimits();
    await waitForArticles();

    const ten = within(articleRow('SYN_TEN'));
    expect(ten.getAllByText('10,00 %').length).toBeGreaterThan(0);
    expect(ten.queryByText('Остаток меньше 10 %')).not.toBeInTheDocument();
  });

  it('11. нулевой бюджет — NO_DATA с причиной, проценты пустые', async () => {
    const zeroBudget = {
      ...noBudgetArticle,
      code: 'SYN_ZEROBUDGET',
      name: 'Охрана синтетическая',
      flags: [],
      budget_rub: '0.00',
      official_status_reason: 'ZERO_BUDGET' as const,
      preliminary_status_reason: 'ZERO_BUDGET' as const,
    };
    renderLimits({ response: { ...limitsReport, articles: [...limitsReport.articles, zeroBudget] } });
    await waitForArticles();

    const zero = within(articleRow('SYN_ZEROBUDGET'));
    expect(zero.getByLabelText('официально: Нет данных: бюджет равен нулю')).toBeInTheDocument();
    expect(zero.queryByText(/%/)).not.toBeInTheDocument();
  });

  it('12. итоговой строки по статьям нет', async () => {
    renderLimits();
    await waitForArticles();

    const keys = Array.from(document.querySelectorAll('tr[data-row-key]')).map((element) =>
      element.getAttribute('data-row-key'),
    );
    expect(keys).toEqual([...limitsReport.articles.map((article) => article.code), 'SYN_GGE_MAT', 'SYN_GGE_OVH']);
    expect(document.querySelector('.ant-table-summary')).toBeNull();
    expect(screen.queryByText(/^Итого|^Всего/)).not.toBeInTheDocument();
  });
});

describe('Лимиты: группы ГГЭ', () => {
  it('13. строгая полнота: у группы «нет данных» и названы статьи без данных', async () => {
    renderLimits();
    await waitForArticles();

    const group = within(articleRow('SYN_GGE_OVH'));
    expect(group.getByLabelText('официально: Нет данных: нет данных по части статей группы')).toBeInTheDocument();
    expect(group.getAllByText('Нет данных по статьям: Аренда синтетическая')).toHaveLength(1);
  });

  it('14. статья с нулевым фактом не считается отсутствующей', async () => {
    renderLimits();
    await waitForArticles();

    const group = within(articleRow('SYN_GGE_OVH'));
    expect(group.queryByText(/Нет данных по статьям:.*Связь синтетическая/)).not.toBeInTheDocument();
    expect(group.queryByText(/статьи: Аренда синтетическая, Связь синтетическая/)).not.toBeInTheDocument();
    const titleCell = articleRow('SYN_GGE_OVH').querySelector('td');
    expect(titleCell).toHaveTextContent(/^Накладные ГГЭ синтетические$/);
  });

  it('15. корректировка показана справочно и повторно не вычитается', async () => {
    renderLimits();
    await waitForArticles();

    const group = within(articleRow('SYN_GGE_MAT'));
    // Лимит — итоговый из ответа (1 500), а не 1 500 − 100.
    expect(group.getByText('1,50 тыс. ₽')).toBeInTheDocument();
    expect(group.queryByText('1,40 тыс. ₽')).not.toBeInTheDocument();
    expect(group.getByText(`${MINUS}100 ₽`)).toBeInTheDocument();
    expect(group.getByText(/уже в лимите/)).toBeInTheDocument();
    expect(group.getByText('259 ₽')).toBeInTheDocument();
  });
});

describe('Лимиты: детализация по требованию', () => {
  it.each(['desktop', 'mobile'])('оба drawers показывают только закрытую колонку (%s)', async (layout) => {
    if (layout === 'mobile') window.matchMedia = narrowMatchMedia;
    renderLimits();
    await waitForArticles();
    for (const [button, tableLabel] of [
      ['Подробнее о статье: Материалы синтетические', 'Показатели статьи'],
      ['Подробнее о группе ГГЭ: Накладные ГГЭ синтетические', 'Показатели группы ГГЭ'],
    ]) {
      fireEvent.click(screen.getByRole('button', { name: button }));
      const table = await screen.findByLabelText(tableLabel);
      const drawer = within(screen.getByRole('dialog'));
      expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent))
        .toEqual(['Показатель', 'Закрыто по 31.07.2026']);
      for (const row of within(table).getAllByRole('row').slice(1)) {
        const cells = within(row).getAllByRole('cell');
        expect(cells).toHaveLength(2);
        expect(cells[1]).toHaveStyle({ textAlign: 'center' });
      }
      expect(drawer.queryByText(/Предварительно|Официально/)).not.toBeInTheDocument();
      expect(drawer.queryByText('Код', { exact: true })).not.toBeInTheDocument();
      expect(drawer.queryByText('750 ₽', { exact: true })).not.toBeInTheDocument();
      expect(drawer.queryByText('150 ₽', { exact: true })).not.toBeInTheDocument();
      expect(drawer.queryByText('75,00 %', { exact: true })).not.toBeInTheDocument();
      expect(drawer.getAllByText('Остаток', { exact: true }).length).toBeGreaterThan(0);
      expect(drawer.getAllByText('Статус', { exact: true }).length).toBeGreaterThan(0);
      if (tableLabel === 'Показатели статьи') {
        expect(within(table).getByText('700 ₽')).toBeInTheDocument();
        expect(drawer.getByText('Бюджет')).toBeInTheDocument();
      } else {
        const members = drawer.getByLabelText('Статьи группы ГГЭ');
        expect(within(members).getAllByRole('columnheader').map((cell) => cell.textContent))
          .toEqual(['Статья', 'Закрыто по 31.07.2026']);
      }
      fireEvent.click(drawer.getByRole('button', { name: 'Close' }));
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    }
  });

  it.each([
    ['2026-09', 'Закрыто по 30.09.2026'],
    ['2024-02', 'Закрыто по 29.02.2024'],
    [null, 'Закрытых месяцев нет'],
  ])('дата закрытия берётся из периода API: %s', async (period, title) => {
    renderLimits({ articleDetail: {
      ...withinArticleDetail,
      meta: { ...withinArticleDetail.meta, official_actual_through: period },
    } });
    await waitForArticles();
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о статье: Материалы синтетические' }));
    const table = within(await screen.findByLabelText('Показатели статьи'));
    expect(table.getByRole('columnheader', { name: title! })).toHaveStyle({ textAlign: 'center' });
  });

  it.each(['desktop', 'mobile'])('drawer статьи скрывает identifiers, сохраняя бизнес-поля (%s)', async (layout) => {
    if (layout === 'mobile') window.matchMedia = narrowMatchMedia;
    const article = { ...withinArticleDetail.article, code: 'SCAFFOLD_RENT', name: 'Аренда лесов', gge_group_code: 'OVERHEAD', note: 'Договор аренды' };
    const response = {
      ...limitsReport,
      articles: [article, ...limitsReport.articles.slice(1)],
      gge_groups: [{ ...materialsGroup, code: 'OVERHEAD', name: 'Накладные расходы' }, overheadGroup],
    };
    renderLimits({ response, articleDetail: {
      ...withinArticleDetail, article,
      mapping: [{ ...withinArticleDetail.mapping[0]!, site_code: 'INTERNAL_SITE' }],
    } });
    await screen.findByText('Аренда лесов');
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о статье: Аренда лесов' }));
    const drawer = within(await screen.findByRole('dialog'));
    await drawer.findByText('Договор аренды');
    for (const code of ['Код', 'SCAFFOLD_RENT', 'OVERHEAD', 'SYN_CAT_MAT', 'INTERNAL_SITE']) {
      expect(drawer.queryByText(code, { exact: true })).not.toBeInTheDocument();
    }
    for (const label of ['Бюджет', 'Исторический факт', 'Накладные расходы', 'Одна площадка', 'Остаток', 'Статус']) {
      expect(drawer.getAllByText(label, { exact: true }).length).toBeGreaterThan(0);
    }
    expect(drawer.getByText('Материалы в факте')).toBeInTheDocument();
    expect(drawer.getAllByText('700 ₽').length).toBeGreaterThan(0);
  });

  it.each(['desktop', 'mobile'])('drawer ГГЭ не выводит коды, включая неизвестную статью (%s)', async (layout) => {
    if (layout === 'mobile') window.matchMedia = narrowMatchMedia;
    renderLimits({ groupDetail: {
      ...overheadGroupDetail,
      group: { ...overheadGroupDetail.group, official_missing_members: ['UNKNOWN_INTERNAL'], adjustment_rub: '100.00', adjustment_note: 'Согласованная корректировка' },
    } });
    await waitForArticles();
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о группе ГГЭ: Накладные ГГЭ синтетические' }));
    const drawer = within(await screen.findByRole('dialog'));
    await drawer.findByText('Согласованная корректировка');
    for (const code of ['Код', 'SYN_GGE_OVH', 'SYN_ZERO', 'SYN_NOBUDGET', 'UNKNOWN_INTERNAL']) {
      expect(drawer.queryByText(code, { exact: true })).not.toBeInTheDocument();
    }
    expect(drawer.getByText('Статья без названия')).toBeInTheDocument();
    expect(drawer.getByText('Лимит ГГЭ (итоговый)')).toBeInTheDocument();
    expect(drawer.getByText('500 ₽')).toBeInTheDocument();
    expect(drawer.getByText('Связь синтетическая')).toBeInTheDocument();
  });

  it('16. статья — один запрос только при открытии карточки', async () => {
    const { fetcher, articleFetcher, groupFetcher } = renderLimits();
    await waitForArticles();

    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(articleFetcher).not.toHaveBeenCalled();
    expect(groupFetcher).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о статье: Материалы синтетические' }));

    expect(await screen.findByText('Статья: Материалы синтетические')).toBeInTheDocument();
    await waitFor(() => expect(articleFetcher).toHaveBeenCalledTimes(1));
    expect(articleFetcher.mock.calls[0]?.slice(0, 2)).toEqual(['SYN_WITHIN', 2026]);
    const drawer = within(await screen.findByLabelText('Факт по месяцам'));
    expect(drawer.getByText('учтён в закрытых месяцах')).toBeInTheDocument();
    expect(drawer.getByText('не учтён: месяц не закрыт')).toBeInTheDocument();
    expect(drawer.getByText('до даты исторического факта')).toBeInTheDocument();
    // Месяц без факта — «не учтён», его сумма «—», а не 0.
    expect(drawer.getByText('не учтён: факта нет')).toBeInTheDocument();
    const mapping = screen.getByLabelText('Сопоставление с категориями факта');
    expect(mapping).toBeInTheDocument();
    for (const rule of withinArticleDetail.mapping) {
      expect(within(mapping).queryByText(rule.category_code)).not.toBeInTheDocument();
      expect(within(mapping).getByText(rule.category_name)).toBeInTheDocument();
    }
    expect(groupFetcher).not.toHaveBeenCalled();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('16a. неизвестная статья — понятное «не найдена», без повтора', async () => {
    const { articleFetcher } = renderLimits();
    articleFetcher.mockRejectedValueOnce(new ApiError('domain', { code: 'LIMIT_ARTICLE_NOT_FOUND', status: 404 }));
    await waitForArticles();

    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о статье: Материалы синтетические' }));

    expect(await screen.findByText('Статья не найдена в справочнике лимитов')).toBeInTheDocument();
    expect(screen.queryByText(/LIMIT_ARTICLE_NOT_FOUND/)).not.toBeInTheDocument();
  });

  it('17. группа ГГЭ — один запрос только при открытии карточки', async () => {
    const { fetcher, articleFetcher, groupFetcher } = renderLimits();
    await waitForArticles();

    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о группе ГГЭ: Накладные ГГЭ синтетические' }));

    expect(await screen.findByText('Группа ГГЭ: Накладные ГГЭ синтетические')).toBeInTheDocument();
    await waitFor(() => expect(groupFetcher).toHaveBeenCalledTimes(1));
    expect(groupFetcher.mock.calls[0]?.slice(0, 2)).toEqual(['SYN_GGE_OVH', 2026]);
    const members = within(await screen.findByLabelText('Статьи группы ГГЭ'));
    expect(members.getByText('Связь синтетическая')).toBeInTheDocument();
    expect(members.queryByText('SYN_ZERO')).not.toBeInTheDocument();
    expect(members.queryByText('SYN_NOBUDGET')).not.toBeInTheDocument();
    const measures = within(screen.getByLabelText('Показатели группы ГГЭ'));
    expect(measures.getAllByText('Аренда синтетическая')).toHaveLength(1);
    expect(articleFetcher).not.toHaveBeenCalled();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('17a. неизвестная группа — «не найдена»', async () => {
    const { groupFetcher } = renderLimits();
    groupFetcher.mockRejectedValueOnce(new ApiError('domain', { code: 'GGE_GROUP_NOT_FOUND', status: 404 }));
    await waitForArticles();

    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о группе ГГЭ: Материалы ГГЭ синтетические' }));

    expect(await screen.findByText('Группа ГГЭ не найдена в справочнике')).toBeInTheDocument();
  });
});

describe('Лимиты: год', () => {
  it('18. год из адреса — в запросе сводки, смена года — новый запрос и адрес', async () => {
    const { fetcher, articleFetcher } = renderLimits({ response: limitsReportFor, url: '/limits?year=2025' });
    await waitForArticles();

    expect(fetcher.mock.calls.map((call) => call[0])).toEqual([2025]);
    expect(window.location.search).toBe('?year=2025');

    await choose('Год', '2026');

    await waitFor(() => expect(fetcher.mock.calls.map((call) => call[0])).toEqual([2025, 2026]));
    expect(window.location.search).toBe('?year=2026');
    await screen.findByText('Закрыто по текущий период: июль 2026');

    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о статье: Материалы синтетические' }));
    await waitFor(() => expect(articleFetcher).toHaveBeenCalledTimes(1));
    expect(articleFetcher.mock.calls[0]?.[1]).toBe(2026);
  });

  it('год без данных в адресе — показан год по умолчанию с пояснением', async () => {
    const { fetcher } = renderLimits({ url: '/limits?year=2031' });
    await waitForArticles();

    expect(screen.getByText('За 2031 год данных нет — показан 2026 год')).toBeInTheDocument();
    expect(fetcher.mock.calls.map((call) => call[0])).toEqual([2026]);
    expect(window.location.search).toBe('?year=2026');
  });
});

describe('Лимиты: дата актуальности BI (2.5E)', () => {
  it('выбор месяца уходит в запрос параметром представления, данные не меняются', async () => {
    const { fetcher, articleFetcher } = renderLimits();
    await waitForArticles();

    expect(fetcher.mock.calls[0]?.[1] ?? null).toBeNull();
    await choose('Дата актуальности', 'Июнь');

    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(fetcher.mock.calls[1]).toEqual(expect.arrayContaining([2026, '2026-06']));
    // Детализация смотрит на тот же срез, что и таблица.
    fireEvent.click(screen.getByRole('button', { name: 'Подробнее о статье: Материалы синтетические' }));
    await waitFor(() => expect(articleFetcher).toHaveBeenCalledTimes(1));
    expect(articleFetcher.mock.calls[0]?.[2]).toBe('2026-06');
  });

  it('смена года снимает выбранный месяц: месяц другого года бессмыслен', async () => {
    const { fetcher } = renderLimits({ response: limitsReportFor, url: '/limits?year=2025' });
    await waitForArticles();
    await choose('Дата актуальности', 'Февраль');
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));

    await choose('Год', '2026');

    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3));
    expect(fetcher.mock.calls[2]?.[0]).toBe(2026);
    expect(fetcher.mock.calls[2]?.[1] ?? null).toBeNull();
  });
});

describe('Лимиты: выгрузка XLSX', () => {
  it('выгрузка выбранного года — файл backend сохраняется', async () => {
    const created = vi.fn(() => 'blob:limits');
    const revoked = vi.fn();
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
    const exporter = vi.fn<LimitsExporter>(async () => ({
      blob: new Blob(['xlsx']),
      fileName: 'nova-bi-limits-2026.xlsx',
    }));
    renderLimits({ exporter });
    await waitForArticles();

    fireEvent.click(screen.getByRole('button', { name: 'Экспорт' }));

    await waitFor(() => expect(exporter).toHaveBeenCalledTimes(1));
    expect(exporter.mock.calls[0]?.[0]).toBe(2026);
    await waitFor(() => expect(revoked).toHaveBeenCalledWith('blob:limits'));
  });

  it('24. год без загрузки лимитов — выгрузка выключена, данных не придумывает', async () => {
    const exporter = vi.fn<LimitsExporter>();
    renderLimits({ response: noLimitsInputReport(), exporter });
    await screen.findByText('Лимиты за 2026 год не загружены');

    const button = screen.getByRole('button', { name: 'Экспорт' });
    expect(button).toBeDisabled();
    fireEvent.click(button);
    expect(exporter).not.toHaveBeenCalled();
  });

  it('отказ выгрузки объясняется, а не молчит', async () => {
    const exporter = vi.fn<LimitsExporter>(async () =>
      Promise.reject(new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 })),
    );
    renderLimits({ exporter });
    await waitForArticles();

    fireEvent.click(screen.getByRole('button', { name: 'Экспорт' }));

    expect(await screen.findByText('Не удалось выгрузить лимиты. Попробуйте ещё раз.')).toBeInTheDocument();
  });
});

describe('Лимиты: найдено браузерной приёмкой', () => {
  it('кнопки детализации статьи и группы ГГЭ с одинаковым названием различаются', async () => {
    const sameName = { ...materialsGroup, name: 'Материалы синтетические' };
    const { articleFetcher, groupFetcher } = renderLimits({
      response: { ...limitsReport, gge_groups: [sameName, overheadGroup] },
    });
    await screen.findAllByText('Материалы синтетические');

    // Имена берутся из aria-label напрямую: роли в большом дереве jsdom считает медленно.
    const named = (name: string) => document.querySelectorAll<HTMLElement>(`button[aria-label="${name}"]`);
    expect(named('Подробнее о статье: Материалы синтетические')).toHaveLength(1);
    const groups = named('Подробнее о группе ГГЭ: Материалы синтетические');
    expect(groups).toHaveLength(1);
    fireEvent.click(groups[0] as HTMLElement);

    await waitFor(() => expect(groupFetcher).toHaveBeenCalledTimes(1));
    expect(groupFetcher.mock.calls[0]?.[0]).toBe('SYN_GGE_MAT');
    expect(articleFetcher).not.toHaveBeenCalled();
  });

  it('закреплённая колонка не перекрывает липкую шапку: у таблиц свой контекст наложения', async () => {
    renderLimits();
    await waitForArticles();

    const wrappers = Array.from(document.querySelectorAll<HTMLElement>('.ant-table-wrapper'));
    expect(wrappers).toHaveLength(2);
    for (const wrapper of wrappers) {
      expect(wrapper.style.isolation).toBe('isolate');
    }
  });

  it('заголовки центрированы, числа и проценты выровнены вправо, подзаголовков групп нет', async () => {
    renderLimits();
    await waitForArticles();

    const tables = document.querySelectorAll('.bi-limits-table-wide');
    expect(tables).toHaveLength(2);
    for (const table of tables) {
      const cells = table.querySelectorAll<HTMLElement>('tbody .bi-limits-number');
      expect(cells.length).toBeGreaterThan(0);
      for (const cell of cells) expect(cell.style.textAlign).toBe('right');
      for (const header of table.querySelectorAll<HTMLElement>('th')) {
        expect(header.style.textAlign).toBe('center');
        expect(header.style.verticalAlign).toBe('middle');
      }
    }
    for (const group of limitsReport.gge_groups) {
      expect(articleRow(group.code).querySelector('td')?.textContent).toBe(group.name);
    }
  });
});

describe('Лимиты: телефон', () => {
  it('27. узкий экран — одна колонка, только официальные значения читаемы', async () => {
    window.matchMedia = narrowMatchMedia;
    renderLimits();
    await waitForArticles();

    const headers = screen.getAllByRole('columnheader').map((cell) => cell.textContent);
    expect(headers).toEqual(['Статья', 'Группа ГГЭ']);
    for (const header of screen.getAllByRole('columnheader')) {
      expect(header).toHaveStyle({ textAlign: 'center', verticalAlign: 'middle' });
    }
    expect(within(articleRow('SYN_GGE_OVH')).queryByText(/SYN_GGE_OVH|статьи:/)).not.toBeInTheDocument();
    const card = within(articleRow('SYN_WITHIN'));
    expect(card.getByText('Закрыто по текущий период:')).toBeInTheDocument();
    expect(screen.queryByText('Официально:')).not.toBeInTheDocument();
    expect(screen.queryByText(/накоплено/)).not.toBeInTheDocument();
    for (const table of screen.getAllByRole('table')) {
      for (const row of within(table).getAllByRole('row').slice(1)) {
        expect(within(row).getByText('Закрыто по текущий период:')).toBeInTheDocument();
        expect(within(row).getByText(/накопительно/)).toBeInTheDocument();
      }
    }
    expect(card.queryByText('Предварительно:')).not.toBeInTheDocument();
    expect(card.getByText('700 ₽')).toBeInTheDocument();
    expect(card.queryByText('750 ₽')).not.toBeInTheDocument();
    expect(card.getByLabelText('официально: В лимите')).toBeInTheDocument();
    expect(card.getByRole('button', { name: 'Подробнее о статье: Материалы синтетические' })).toBeInTheDocument();
  });
});

describe('Лимиты в приложении: роли и запросы', () => {
  const LIMITS_2026 = 'GET /api/v1/limits?year=2026';
  const PERIODS = 'GET /api/v1/periods';

  function renderApp(session: AuthSession) {
    window.history.replaceState(null, '', '/limits?year=2026');
    const fetchMock = stubApi({
      [PERIODS]: () => jsonResponse(multiYearPeriodCatalog),
      [LIMITS_2026]: () => jsonResponse(limitsReport),
    });
    render(
      <StrictMode>
        <App authApi={fakeAuthApi({ getMe: vi.fn(async () => session) })} />
      </StrictMode>,
    );
    return fetchMock;
  }

  it.each([
    ['19. USER', USER_SESSION],
    ['20. ADMIN', ADMIN_SESSION],
  ])('%s видит лимиты: один запрос сводки, без запросов детализации', async (_, session) => {
    const fetchMock = renderApp(session);
    expect(await screen.findByText('Материалы синтетические', {}, { timeout: 5_000 })).toBeInTheDocument();

    expect(requestKeys(fetchMock)).toEqual([PERIODS, LIMITS_2026]);
    const menu = screen.queryAllByRole('menuitem').map((item) => item.textContent);
    expect(menu).toContain('Лимиты');
  });

  it('21. элементов изменения данных нет, запросы только на чтение', async () => {
    const fetchMock = renderApp(ADMIN_SESSION);
    await screen.findByText('Материалы синтетические', {}, { timeout: 5_000 });

    // Роли кнопок в большом дереве jsdom считает медленно: имена берутся из разметки напрямую.
    const buttons = Array.from(document.querySelectorAll('button')).map(
      (button) => `${button.getAttribute('aria-label') ?? ''} ${button.textContent ?? ''}`,
    );
    expect(buttons.length).toBeGreaterThan(0);
    expect(
      buttons.filter((name) => /Удалить|Изменить|Создать|Загрузить|Сохранить|Применить|Добавить|Откатить/.test(name)),
    ).toEqual([]);
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(fetchMock.mock.calls.every(([, init]) => (init?.method ?? 'GET') === 'GET')).toBe(true);
  });

  it('без роли — «Нет доступа», лимиты не запрашиваются', async () => {
    const fetchMock = renderApp(NO_ROLE_SESSION);

    expect(await screen.findByText('Нет доступа', {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(requestKeys(fetchMock)).not.toContain(LIMITS_2026);
  });
});

describe('Лимиты: дата актуальности данных (2.5N)', () => {
  it('на странице видно, на какую дату актуальны месяцы факта', async () => {
    renderLimits();
    await waitForArticles();

    const banner = screen.getByRole('status', { name: 'Актуальность данных' });
    expect(banner).toHaveTextContent('Период актуализирован по состоянию на 25.09.2026');
  });

  it('это не «дата актуальности BI»: обе величины показаны и не подменяют друг друга', async () => {
    renderLimits();
    await waitForArticles();

    const banner = screen.getByRole('status', { name: 'Актуальность данных' });
    // Плашка отвечает «когда обновляли», строка метаданных — «какие месяцы включены».
    expect(banner).not.toHaveTextContent('По состоянию на');
    expect(screen.getByText(/По состоянию на весь год/u)).toBeInTheDocument();
  });

  it('без дат плашки нет: система ничего не обещает', async () => {
    renderLimits({
      response: {
        ...limitsReport,
        meta: {
          ...limitsReport.meta,
          actualization: { status: 'NONE', effective_date: null, missing_periods: [] },
        },
      },
    });
    await waitForArticles();

    expect(screen.queryByRole('status', { name: 'Актуальность данных' })).not.toBeInTheDocument();
  });
});
