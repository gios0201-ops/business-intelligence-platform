// Modified for the Nova BI demo edition. See NOTICE.
import { render, screen, within } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../App';
import { ApiError } from '../api/client';
import type { DashboardFetcher } from '../api/dashboard';
import type { DashboardResponse } from '../api/types';
import { jsonResponse, renderAuthenticated, requestKeys, stubApi, USER_SESSION } from '../test/auth';
import {
  closedMonthDashboard,
  noDataMonthDashboard,
  openMonthDashboard,
  quarterDashboard,
  ytdDashboard,
  dashboardPeriodCatalog,
} from '../test/fixtures/dashboard';
import { limitsReport } from '../test/fixtures/limits';
import { DashboardPage } from './DashboardPage';

// Testing Library нормализует пробелы в DOM (включая неразрывные) в обычные: неразрывные
// пробелы форматтеров проверяются в utils/formatters.test.ts, здесь — нормализованный текст.
const SPACE = ' ';

/** Календарь периодов для примера: данные только за 2026 год. */
const loadCatalog = async () => dashboardPeriodCatalog;

function renderPage(response: DashboardResponse | ApiError, url = '/dashboard?year=2026') {
  window.history.replaceState(null, '', url);
  const fetcher = vi.fn<DashboardFetcher>(async () => {
    if (response instanceof ApiError) {
      throw response;
    }
    return response;
  });
  renderAuthenticated(<DashboardPage fetcher={fetcher} catalogLoader={loadCatalog} />);
  return fetcher;
}

async function waitForDashboard() {
  await screen.findByRole('status', { name: 'Статус данных' });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('DashboardPage: загрузка и URL', () => {
  it('до ответа — скелетон, а не нулевые KPI', () => {
    window.history.replaceState(null, '', '/dashboard?year=2026');
    renderAuthenticated(
      <DashboardPage fetcher={() => new Promise(() => undefined)} catalogLoader={loadCatalog} />,
    );

    expect(screen.getByLabelText('Загрузка данных Dashboard')).toBeInTheDocument();
    expect(screen.queryByText(/0,00/)).not.toBeInTheDocument();
  });

  it('?year=2026&month=8 — запрос августа', async () => {
    const fetcher = renderPage(closedMonthDashboard, '/dashboard?year=2026&month=8');
    await waitForDashboard();

    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toEqual({
      year: 2026,
      month: 8,
      quarter: null,
      periodFrom: null,
      periodTo: null,
      group: null,
      category: null,
    });
  });

  it('некорректный month — запрос всего года и исправленный URL', async () => {
    const fetcher = renderPage(ytdDashboard, '/dashboard?year=2026&month=99');
    await waitForDashboard();

    expect(fetcher.mock.calls[0]?.[0]).toEqual({
      year: 2026,
      month: null,
      quarter: null,
      periodFrom: null,
      periodTo: null,
      group: null,
      category: null,
    });
    expect(window.location.search).toBe('?year=2026');
  });

  it('приложение в StrictMode: один /me, затем один запрос Dashboard', async () => {
    const fetchMock = stubApi({
      'GET /api/v1/auth/me': () => jsonResponse(USER_SESSION),
      'GET /api/v1/periods': () => jsonResponse(dashboardPeriodCatalog),
      'GET /api/v1/dashboard?year=2026': () => jsonResponse(ytdDashboard),
    });
    window.history.replaceState(null, '', '/dashboard?year=2026');

    render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
    await waitForDashboard();

    // Календарь периодов — один запрос, до Dashboard: год проверяется до расчёта.
    expect(requestKeys(fetchMock)).toEqual([
      'GET /api/v1/auth/me',
      'GET /api/v1/periods',
      'GET /api/v1/dashboard?year=2026',
    ]);
  });

  it('лимиты года загружены — ровно один дополнительный запрос сводки лимитов', async () => {
    const withLimits: DashboardResponse = {
      ...ytdDashboard,
      meta: { ...ytdDashboard.meta, year: 2026, limits_available: true, limits_reason: null },
      limits: { available: true, reason: null, details: null },
    };
    const fetchMock = stubApi({
      'GET /api/v1/auth/me': () => jsonResponse(USER_SESSION),
      'GET /api/v1/periods': () => jsonResponse(dashboardPeriodCatalog),
      'GET /api/v1/dashboard?year=2026': () => jsonResponse(withLimits),
      'GET /api/v1/limits?year=2026': () => jsonResponse(limitsReport),
    });
    window.history.replaceState(null, '', '/dashboard?year=2026');

    render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
    // Поиск по роли в полном дереве Dashboard медленный: ждём текст ссылки сводки.
    expect(await screen.findByText('Открыть лимиты 2026 года', {}, { timeout: 5_000 })).toBeInTheDocument();

    // Запрос Dashboard не меняется; сводка — отдельный запрос года, без запросов по статьям.
    expect(requestKeys(fetchMock)).toEqual([
      'GET /api/v1/auth/me',
      'GET /api/v1/periods',
      'GET /api/v1/dashboard?year=2026',
      'GET /api/v1/limits?year=2026',
    ]);
  });
});

describe('DashboardPage: весь год', () => {
  it('статус, KPI и предупреждения', async () => {
    renderPage(ytdDashboard);
    await waitForDashboard();

    const status = screen.getByRole('status', { name: 'Статус данных' });
    expect(within(status).getByText('Факт закрыт по март 2025')).toBeInTheDocument();
    expect(within(status).getByText('Начальный остаток требует подтверждения')).toBeInTheDocument();
    expect(within(status).getByText('Лимиты за 2025 год не загружены')).toBeInTheDocument();
    expect(screen.queryByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).not.toBeInTheDocument();

    expect(screen.getAllByText('Доходы').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Денежный результат').length).toBeGreaterThan(0);
    expect(screen.getAllByText(`2,50${SPACE}тыс.${SPACE}₽`).length).toBeGreaterThan(0);
    // Технические коды пользователю не показываются.
    expect(screen.queryByText(/NO_LIMITS_INPUT|LIMITS_INPUT/)).not.toBeInTheDocument();
  });

  it('лимиты недоступны — пояснение без нулей', async () => {
    renderPage(ytdDashboard);
    await waitForDashboard();

    const limits = screen.getByText('Лимиты').closest('.ant-card') as HTMLElement;
    expect(within(limits).getByText('Лимиты за 2025 год не загружены')).toBeInTheDocument();
    expect(within(limits).queryByText(/₽|%/)).not.toBeInTheDocument();
  });

  it('средняя численность из average_closed_actual за закрытые месяцы', async () => {
    renderPage(ytdDashboard);
    await waitForDashboard();

    const headcount = screen.getByText('Численность').closest('.ant-card') as HTMLElement;
    expect(
      within(headcount).getByText('Средняя фактическая численность по закрытым месяцам'),
    ).toBeInTheDocument();
    expect(within(headcount).getByText('Среднее рассчитано за январь–март 2025')).toBeInTheDocument();
    expect(within(headcount).getByText(`108${SPACE}чел.`)).toBeInTheDocument();
    expect(within(headcount).getByText(`20${SPACE}чел.`)).toBeInTheDocument();
  });

  it('таблица план/факт — дерево групп с годовым планом', async () => {
    renderPage(ytdDashboard);
    await waitForDashboard();

    // Карточку таблицы ищем по имени самой таблицы: заголовок блока даёт раздел страницы.
    const table = screen.getByRole('table', { name: 'План и факт по статьям' })
      .closest('.ant-card') as HTMLElement;
    expect(within(table).getAllByText('План на год').length).toBeGreaterThan(0);
    // Суммы таблицы — коротким форматом, как карточки KPI (2.5G).
    expect(within(table).getByText(`10,8${SPACE}тыс.${SPACE}₽`)).toBeInTheDocument();
    expect(within(table).getByText(`−7,41${SPACE}%`)).toBeInTheDocument();
  });
});

describe('DashboardPage: месяцы', () => {
  it('CLOSED — без пометки предварительных данных', async () => {
    renderPage(closedMonthDashboard, '/dashboard?year=2026&month=3');
    await waitForDashboard();

    expect(screen.getAllByText('март 2025: Закрыт').length).toBeGreaterThan(0);
    expect(screen.queryByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).not.toBeInTheDocument();
  });

  it('OPEN — заметная пометка предварительных данных', async () => {
    renderPage(openMonthDashboard, '/dashboard?year=2026&month=4');
    await waitForDashboard();

    const status = screen.getByRole('status', { name: 'Статус данных' });
    expect(within(status).getByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).toBeInTheDocument();
    expect(within(status).getByText('апрель 2025: Открыт')).toBeInTheDocument();
    // Статус численности — из блока headcount.
    const headcount = screen.getByText('Численность').closest('.ant-card') as HTMLElement;
    expect(within(headcount).getByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).toBeInTheDocument();
  });

  it('NO_DATA — «Нет данных» и «—», а не ноль; план остаётся', async () => {
    renderPage(noDataMonthDashboard, '/dashboard?year=2026&month=5');
    await waitForDashboard();

    expect(
      screen.getByText('Фактических данных за май 2025 нет'),
    ).toBeInTheDocument();
    expect(screen.getAllByText('Нет данных').length).toBeGreaterThanOrEqual(3);
    expect(screen.queryByText(new RegExp(`^0(,00)?${SPACE}₽$`))).not.toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`^0(,00)?${SPACE}%$`))).not.toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`^0${SPACE}чел\\.$`))).not.toBeInTheDocument();

    // Карточку таблицы ищем по имени самой таблицы: заголовок блока даёт раздел страницы.
    const table = screen.getByRole('table', { name: 'План и факт по статьям' })
      .closest('.ant-card') as HTMLElement;
    expect(within(table).getByText(`1,00${SPACE}тыс.${SPACE}₽`)).toBeInTheDocument();
    expect(within(table).getAllByText('—').length).toBeGreaterThan(0);
  });
});

describe('DashboardPage: квартал', () => {
  it('?year=2026&quarter=1 — запрос квартала без месяца', async () => {
    const fetcher = renderPage(quarterDashboard, '/dashboard?year=2026&quarter=1');
    await waitForDashboard();

    expect(fetcher.mock.calls[0]?.[0]).toEqual({
      year: 2026,
      month: null,
      quarter: 1,
      periodFrom: null,
      periodTo: null,
      group: null,
      category: null,
    });
    expect(window.location.search).toBe('?year=2026&quarter=1');
  });

  it('период квартала назван кварталом, сравнивать его не с чем', async () => {
    renderPage(quarterDashboard, '/dashboard?year=2026&quarter=1');
    await waitForDashboard();

    expect(screen.getAllByText('I квартал 2025').length).toBeGreaterThan(0);
    // Причина повторяется в блоке сравнения и в уведомлениях: оба источника — один код ответа.
    expect(screen.getAllByText('Нет предыдущего периода в этом году').length).toBeGreaterThan(0);
  });

  it('некорректный квартал → весь год и исправленный адрес', async () => {
    const fetcher = renderPage(ytdDashboard, '/dashboard?year=2026&quarter=7');
    await waitForDashboard();

    expect(fetcher.mock.calls[0]?.[0]).toMatchObject({ month: null, quarter: null });
    expect(window.location.search).toBe('?year=2026');
  });
});

describe('DashboardPage: аналитика без данных', () => {
  it('NO_DATA — причины вместо нулей во всех новых блоках', async () => {
    renderPage(noDataMonthDashboard, '/dashboard?year=2026&month=5');
    await waitForDashboard();

    expect(
      screen.getAllByText('Нет данных для сравнения: в выбранном периоде нет факта').length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText('За выбранный период нет факта — раскладывать нечего').length,
    ).toBeGreaterThan(0);
    expect(screen.getByText('За май 2025 фактических данных нет')).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`^0(,00)?${SPACE}₽$`))).not.toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`^0(,00)?${SPACE}%$`))).not.toBeInTheDocument();
  });

  it('OPEN — предварительность видна и в сравнении периодов', async () => {
    renderPage(openMonthDashboard, '/dashboard?year=2026&month=4');
    await waitForDashboard();

    const comparison = screen
      .getByText('Сравнение периодов')
      .closest('.ant-card') as HTMLElement;
    expect(within(comparison).getByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).toBeInTheDocument();
    expect(
      screen.getByText('Апрель 2025: период открыт, данные предварительные'),
    ).toBeInTheDocument();
  });
});

describe('DashboardPage: ошибки', () => {
  it.each([
    [new ApiError('domain', { code: 'YEAR_NOT_AVAILABLE', status: 404 }), 'Данные за выбранный год недоступны'],
    [new ApiError('domain', { code: 'DATA_STATE_INCONSISTENT', status: 409 }), 'Данные Dashboard временно недоступны'],
    [new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 }), 'Не удалось загрузить данные Dashboard'],
    [new ApiError('network'), 'Нет связи с сервером'],
  ])('%s → понятное сообщение без технических деталей', async (error, title) => {
    renderPage(error);

    expect(await screen.findByText(title)).toBeInTheDocument();
    expect(screen.queryByText(/YEAR_NOT_AVAILABLE|DATA_STATE_INCONSISTENT|INTERNAL_ERROR|404|409|500/)).not.toBeInTheDocument();
  });
});

describe('DashboardPage: доступ', () => {
  it('401 AUTH_REQUIRED — сессия завершается, общей ошибки загрузки нет', async () => {
    window.history.replaceState(null, '', '/dashboard?year=2026');
    const { auth } = renderAuthenticated(
      <DashboardPage
        fetcher={async () => Promise.reject(new ApiError('domain', { code: 'AUTH_REQUIRED', status: 401 }))}
        catalogLoader={loadCatalog}
      />,
    );

    await vi.waitFor(() => expect(auth.endSession).toHaveBeenCalledTimes(1));
    expect(screen.queryByText('Не удалось загрузить данные Dashboard')).not.toBeInTheDocument();
  });

  it('403 FORBIDDEN — экран «Нет доступа», а не вход', async () => {
    window.history.replaceState(null, '', '/dashboard?year=2026');
    const { auth } = renderAuthenticated(
      <DashboardPage
        fetcher={async () => Promise.reject(new ApiError('domain', { code: 'FORBIDDEN', status: 403 }))}
        catalogLoader={loadCatalog}
      />,
    );

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(screen.getByText(USER_SESSION.user.email)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Выйти' })).toBeInTheDocument();
    expect(auth.endSession).not.toHaveBeenCalled();
    expect(screen.queryByText('Не удалось загрузить данные Dashboard')).not.toBeInTheDocument();
  });

  it('отказ доступа уже на календаре периодов — те же правила: 403 «Нет доступа», Dashboard не запрашивается', async () => {
    window.history.replaceState(null, '', '/dashboard?year=2026');
    const fetcher = vi.fn<DashboardFetcher>(async () => ytdDashboard);
    renderAuthenticated(
      <DashboardPage
        fetcher={fetcher}
        catalogLoader={async () => Promise.reject(new ApiError('domain', { code: 'FORBIDDEN', status: 403 }))}
      />,
    );

    expect(
      await screen.findByText('У вашей учётной записи нет доступа к этому разделу.'),
    ).toBeInTheDocument();
    expect(fetcher).not.toHaveBeenCalled();
  });
});

/**
 * Порядок блоков страницы (2.5M, D159). Проверяется фактическое положение в документе, а не
 * порядок в коде: это то, что видит пользователь.
 */
describe('DashboardPage: порядок блоков (2.5M)', () => {
  /** Позиция элемента в документе: чем меньше, тем выше на странице. */
  function positionOf(element: Element): number {
    return Array.from(document.querySelectorAll('*')).indexOf(element);
  }

  /** Заголовок раздела: там, где текст совпадает с заголовком карточки, раздел — первый. */
  function section(text: string): Element {
    return screen.getAllByText(text)[0];
  }

  function blockPositions() {
    return {
      banner: positionOf(screen.getByRole('status', { name: 'Актуальность данных' })),
      kpi: positionOf(section('Показатели периода')),
      structure: positionOf(section('Структура доходов и расходов')),
      table: positionOf(section('План и факт по статьям')),
      headcount: positionOf(section('Численность персонала')),
      money: positionOf(section('Деньги: поток и динамика')),
      analytics: positionOf(section('Отклонения и рейтинги')),
      limits: positionOf(section('Изменения периода и лимиты')),
    };
  }

  it('показатели → структура → план/факт → численность → остальное', async () => {
    // Плашка актуальности видна только у актуализированного периода — иначе её нет вовсе.
    const actualized: DashboardResponse = {
      ...closedMonthDashboard,
      meta: {
        ...closedMonthDashboard.meta,
        actualization: {
          status: 'COMPLETE',
          effective_date: '2025-04-15',
          missing_periods: [],
        },
      },
    };
    renderPage(actualized);
    await waitForDashboard();

    const at = blockPositions();
    expect(at.banner).toBeLessThan(at.kpi);
    expect(at.kpi).toBeLessThan(at.structure);
    expect(at.structure).toBeLessThan(at.table);
    expect(at.table).toBeLessThan(at.headcount);
    // Между планом/фактом и численностью посторонних разделов нет.
    expect(at.headcount).toBeLessThan(at.money);
    expect(at.headcount).toBeLessThan(at.analytics);
    expect(at.analytics).toBeLessThan(at.limits);
  });

  it('доходы выводятся отдельным показателем, денежный результат убран из карточек', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    const cardTitles = Array.from(document.querySelectorAll('.ant-card-head-title')).map(
      (node) => node.textContent,
    );
    for (const title of ['Доходы', 'Расходы', 'Остаток денежных средств']) {
      expect(cardTitles.some((value) => value?.startsWith(title))).toBe(true);
    }
    expect(cardTitles).not.toContain('Денежный результат');
    // Строка группы «Доход» в главной таблице остаётся: изменены карточки, а не данные.
    // Карточку таблицы ищем по имени самой таблицы: заголовок блока даёт раздел страницы.
    const table = screen.getByRole('table', { name: 'План и факт по статьям' })
      .closest('.ant-card') as HTMLElement;
    expect(within(table).getByText('Доход')).toBeInTheDocument();
  });

  it('структурные графики идут в порядке: доходы, расходы, проектные расходы', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    const titles = Array.from(document.querySelectorAll('.ant-card-head-title')).map(
      (node) => node.textContent ?? '',
    );
    const positions = [
      titles.indexOf('Структура доходов'),
      titles.indexOf('Структура расходов'),
      titles.indexOf('Структура проектных расходов'),
    ];
    expect(positions.every((position) => position >= 0)).toBe(true);
    expect(positions).toEqual([...positions].sort((left, right) => left - right));
  });

  it('за весь год блока «Сравнение периодов» нет и пустого места от него тоже', async () => {
    renderPage(ytdDashboard, '/dashboard?year=2025');
    await waitForDashboard();

    expect(screen.queryByText('Сравнение периодов')).not.toBeInTheDocument();
    // Освободившаяся половина ряда не остаётся пустой: рейтинги встают рядом с драйверами.
    const panels = Array.from(document.querySelectorAll('.ant-row > .ant-col')).filter((node) =>
      node.textContent?.includes('Крупнейшие статьи и рейтинги'),
    );
    expect(panels).toHaveLength(1);
    expect(panels[0].className).toMatch(/ant-col-xl-12/u);
  });

  it('вне режима года сравнение периодов остаётся', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    expect(screen.getByText('Сравнение периодов')).toBeInTheDocument();
  });

  it('в тексте страницы нет буквальных HTML-сущностей', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    // «&nbsp;» и «&#x20;» на экране — признак двойного экранирования текста.
    expect(document.body.textContent ?? '').not.toMatch(/&(#x?[0-9A-Fa-f]+|[A-Za-z]+);/u);
  });
});

/** Раскладка нижней аналитики: панели идут парами и не оставляют пустой половины (2.5M). */
describe('DashboardPage: раскладка нижней аналитики (2.5M)', () => {
  /** Колонки ряда, в котором лежат рейтинги: это и есть ряд нижней аналитики. */
  function analyticsColumns(): HTMLElement[] {
    const rows = Array.from(document.querySelectorAll('.ant-row'));
    const row = rows.find((node) => node.textContent?.includes('Крупнейшие статьи и рейтинги'));
    return Array.from(row?.children ?? []) as HTMLElement[];
  }

  it('за весь год драйверы и рейтинги стоят рядом, по половине ряда', async () => {
    renderPage(ytdDashboard, '/dashboard?year=2025');
    await waitForDashboard();

    const columns = analyticsColumns();
    expect(columns).toHaveLength(2);
    expect(columns[0].textContent).toContain('Из чего сложилось отклонение');
    expect(columns[1].textContent).toContain('Крупнейшие статьи и рейтинги');
    for (const column of columns) {
      expect(column.className).toMatch(/ant-col-xl-12/u);
    }
  });

  it('в режиме месяца панелей три: две в ряд, третья на всю ширину', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    const columns = analyticsColumns();
    expect(columns).toHaveLength(3);
    expect(columns[0].className).toMatch(/ant-col-xl-12/u);
    expect(columns[1].className).toMatch(/ant-col-xl-12/u);
    // Нечётная последняя занимает строку целиком — пустой половины не остаётся.
    expect(columns[2].className).toMatch(/ant-col-xl-24/u);
    expect(columns[2].textContent).toContain('Крупнейшие статьи и рейтинги');
  });

  it('«Крупнейшие статьи и рейтинги» остаются на странице', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    expect(screen.getAllByText('Крупнейшие статьи и рейтинги').length).toBeGreaterThan(0);
  });

  it('«Справка» в Dashboard не встроена', async () => {
    renderPage(closedMonthDashboard);
    await waitForDashboard();

    const main = document.querySelector('main') as HTMLElement;
    expect(main.textContent).not.toContain('Справка');
  });
});
