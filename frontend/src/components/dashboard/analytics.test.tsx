// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Statement } from '../../api/types';
import {
  closedMonthDashboard,
  noDataMonthDashboard,
  openMonthDashboard,
  quarterDashboard,
  ytdDashboard,
} from '../../test/fixtures/dashboard';
import { DashboardStatus } from './DashboardStatus';
import { DataQualityBar } from './DataQualityBar';
import { buildDriversOption } from './DriverList';
import { buildStructureOption } from './StructureChart';
import { buildTopExpensesOption } from './TopExpensesChart';
import { InsightsPanel } from './InsightsPanel';
import { PeriodComparisonPanel, buildComparisonRows } from './PeriodComparisonPanel';
import { RankingsPanel } from './RankingsPanel';
import { VarianceDriversPanel } from './VarianceDriversPanel';

// Testing Library приводит неразрывные пробелы форматтеров к обычным.
const SPACE = ' ';

function comparisonOf(fixture: typeof ytdDashboard) {
  const comparison = fixture.comparison;
  if (!comparison) {
    throw new Error('в фикстуре нет блока сравнения');
  }
  return comparison;
}

function driversOf(fixture: typeof ytdDashboard) {
  const drivers = fixture.drivers;
  if (!drivers) {
    throw new Error('в фикстуре нет блока драйверов');
  }
  return drivers;
}

/** Строка таблицы или, на узком экране, строка списка сравнения. */
function row(name: string): HTMLElement {
  const cell = screen.getAllByText(name)[0];
  const found = cell.closest<HTMLElement>('tr, [data-row-key]');
  if (!found) {
    throw new Error(`строка не найдена: ${name}`);
  }
  return found;
}

/**
 * В тестовом окружении `matchMedia` ни на что не отвечает «да» — это экран уже 576 px.
 * Широкий экран включается явно и возвращается обратно после теста.
 */
const narrowMatchMedia = window.matchMedia;
function useWideScreen() {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
}
afterEach(() => {
  window.matchMedia = narrowMatchMedia;
});

function openTab(name: string) {
  fireEvent.click(screen.getByRole('tab', { name }));
}

describe('Сравнение с предыдущим периодом', () => {
  it('итоги и группы: текущее, предыдущее и изменение из ответа', () => {
    useWideScreen();
    render(<PeriodComparisonPanel comparison={comparisonOf(closedMonthDashboard)} />);

    // Названия периодов стоят заголовками столбцов «текущий» и «предыдущий».
    expect(screen.getByRole('columnheader', { name: 'март 2025' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'февраль 2025' })).toBeInTheDocument();

    const expenses = row('Расходы');
    expect(expenses.tagName).toBe('TR');
    expect(within(expenses).getByText(`730${SPACE}₽`)).toBeInTheDocument();
    expect(within(expenses).getByText(`520${SPACE}₽`)).toBeInTheDocument();
    // Изменение — один столбец: сумма и процент вместе.
    expect(within(expenses).getByText(`+210${SPACE}₽`)).toBeInTheDocument();
    expect(expenses).toHaveTextContent(`+210${SPACE}₽ (+40,38${SPACE}%)`);
    expect(within(expenses).getByLabelText('больше')).toBeInTheDocument();
    expect(
      screen.getByText(
        /Сравнивается факт с фактом: март 2025 к февралю 2025 — изменение к предыдущему месяцу \(MoM\)\./,
      ),
    ).toBeInTheDocument();
  });

  it('на узком экране строки идут списком, без таблицы и горизонтальной прокрутки', () => {
    render(<PeriodComparisonPanel comparison={comparisonOf(closedMonthDashboard)} />);

    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    const expenses = row('Расходы');
    expect(expenses).toHaveTextContent(`март 2025730${SPACE}₽`);
    expect(expenses).toHaveTextContent(`февраль 2025520${SPACE}₽`);
    expect(expenses).toHaveTextContent(`+210${SPACE}₽ (+40,38${SPACE}%)`);
    expect(within(expenses).getByLabelText('больше')).toBeInTheDocument();
  });

  it('деление на ноль оставляет процент пустым, а не нулевым', () => {
    render(<PeriodComparisonPanel comparison={comparisonOf(closedMonthDashboard)} />);

    // 0 ₽ к 0 ₽: процент не считается, и на экране его нет — ни «0,00 %», ни выдуманного числа.
    const personnel = row('Расходы по персоналу');
    expect(personnel).not.toHaveTextContent('%');
    expect(within(personnel).getByLabelText('без изменения')).toBeInTheDocument();
  });

  it.each([
    [ytdDashboard, 'Для режима «Весь год» сопоставимого периода нет'],
    [quarterDashboard, 'Нет предыдущего периода в этом году'],
    [noDataMonthDashboard, 'Нет данных для сравнения: в выбранном периоде нет факта'],
  ])('недоступность объясняется причиной, а не нулями', (fixture, reason) => {
    render(<PeriodComparisonPanel comparison={comparisonOf(fixture)} />);

    expect(screen.getByText(reason)).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`0,00${SPACE}₽`))).not.toBeInTheDocument();
    expect(screen.queryByText(/NOT_APPLICABLE|NO_PREVIOUS|NO_FACT/)).not.toBeInTheDocument();
  });

  it('итоги идут раньше групп и не смешиваются с ними', () => {
    const comparison = comparisonOf(closedMonthDashboard);
    const rows = buildComparisonRows(comparison);

    expect(rows.slice(0, 3).every((item) => item.total)).toBe(true);
    expect(rows.slice(3).every((item) => !item.total)).toBe(true);
    expect(rows).toHaveLength(comparison.totals.length + comparison.groups.length);
  });

  it('открытый период помечается предварительным', () => {
    render(<PeriodComparisonPanel comparison={comparisonOf(openMonthDashboard)} />);

    expect(screen.getByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).toBeInTheDocument();
  });
});

describe('Драйверы отклонения', () => {
  it('вкладки плана и предыдущего периода, вклад и доля из ответа', () => {
    render(<VarianceDriversPanel drivers={driversOf(closedMonthDashboard)} />);

    expect(screen.getByRole('tab', { name: 'Отклонение от плана' })).toBeInTheDocument();
    const income = row('Доход');
    expect(within(income).getByText(`−100${SPACE}₽`)).toBeInTheDocument();
    expect(within(income).getByText(`32,26${SPACE}%`)).toBeInTheDocument();

    openTab('Изменение к предыдущему периоду');
    expect(screen.getByText('Материалы')).toBeInTheDocument();
    expect(screen.getByText(`+400${SPACE}₽`)).toBeInTheDocument();
  });

  it('нераскрытая часть показывается отдельной оговоркой', () => {
    render(<VarianceDriversPanel drivers={driversOf(ytdDashboard)} />);

    expect(
      screen.getByText(`Часть отклонения не раскладывается по категориям: +179,00${SPACE}₽`),
    ).toBeInTheDocument();
    expect(screen.getByText(/у этих статей нет плана/i)).toBeInTheDocument();
  });

  it('нулевая нераскрытая часть оговорки не добавляет', () => {
    render(<VarianceDriversPanel drivers={driversOf(closedMonthDashboard)} />);

    expect(screen.queryByText(/не раскладывается по категориям/)).not.toBeInTheDocument();
  });

  it('недоступное разложение объясняется причиной', () => {
    render(<VarianceDriversPanel drivers={driversOf(noDataMonthDashboard)} />);

    expect(screen.getByText('За выбранный период нет факта — раскладывать нечего')).toBeInTheDocument();

    openTab('Изменение к предыдущему периоду');
    // Обе вкладки объясняют одну и ту же причину: факта за период нет.
    expect(screen.getAllByText('За выбранный период нет факта — раскладывать нечего')).toHaveLength(2);
  });

  it('у режима «Весь год» нет сопоставимого периода', () => {
    render(<VarianceDriversPanel drivers={driversOf(ytdDashboard)} />);

    openTab('Изменение к предыдущему периоду');
    expect(screen.getByText('Сопоставимого периода для сравнения нет')).toBeInTheDocument();
  });

  it('вклад рисуется по знаку: снижение и рост различаются цветом, а не знаком «минус»', () => {
    const items = driversOf(closedMonthDashboard).comparison.items;
    const option = buildDriversOption(items, 'Предыдущий период');
    const series = Array.isArray(option.series) ? option.series[0] : undefined;
    const points = (series?.data ?? []) as { value: number | null; itemStyle: { color: string } }[];

    expect(points).toHaveLength(items.length);
    expect(points[0]?.value).toBe(400);
    expect(points[0]?.itemStyle.color).not.toBe(points[1]?.itemStyle.color);
    expect((option.yAxis as { data: string[] }).data[0]).toBe('Материалы');
  });

  it('на узком экране у графика короче подписи статей и меньше делений оси', () => {
    const items = driversOf(closedMonthDashboard).comparison.items;
    const wide = buildDriversOption(items, 'Предыдущий период');
    const narrow = buildDriversOption(items, 'Предыдущий период', { narrow: true });
    const labelWidth = (option: typeof wide) =>
      (option.yAxis as { axisLabel: { width: number } }).axisLabel.width;
    const splitNumber = (option: typeof wide) => (option.xAxis as { splitNumber: number }).splitNumber;

    expect(labelWidth(narrow)).toBeLessThan(labelWidth(wide));
    expect(splitNumber(narrow)).toBeLessThan(splitNumber(wide));
  });

  it('щелчок по названию открывает детализацию строки', () => {
    const onSelect = vi.fn();
    render(<VarianceDriversPanel drivers={driversOf(closedMonthDashboard)} onSelect={onSelect} />);

    fireEvent.click(screen.getByText('НДС'));

    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect.mock.calls[0]?.[0]).toMatchObject({ group_code: 'OTHER', category_code: 'VAT' });
  });
});

describe('Крупнейшие статьи и рейтинги', () => {
  it('четыре вкладки; снижение показывается отрицательными суммами', () => {
    render(<RankingsPanel top={closedMonthDashboard.top_expenses} rankings={closedMonthDashboard.rankings} />);

    expect(screen.getByRole('tab', { name: 'Крупнейшие расходы' })).toBeInTheDocument();

    openTab('Наибольшее снижение');
    expect(screen.getByText(`−300${SPACE}₽`)).toBeInTheDocument();
    expect(screen.getByText('Авансы_СМР')).toBeInTheDocument();

    openTab('Наибольший рост');
    expect(screen.getByText(`+400${SPACE}₽`)).toBeInTheDocument();
  });

  it('пустой рейтинг — пояснение, а не нули', () => {
    render(<RankingsPanel top={noDataMonthDashboard.top_expenses} rankings={noDataMonthDashboard.rankings} />);

    openTab('Наибольшее отклонение');
    expect(screen.getByText('Отклонений от плана за период нет')).toBeInTheDocument();
  });

  it('без блока рейтингов остаётся один Топ расходов', () => {
    render(<RankingsPanel top={ytdDashboard.top_expenses} rankings={null} />);

    expect(screen.queryByRole('tab')).not.toBeInTheDocument();
    expect(screen.getByText(/Всего расходов:/)).toBeInTheDocument();
  });
});

describe('Качество данных', () => {
  it('версия плана, импорт, остаток и состояние периода', () => {
    const quality = ytdDashboard.data_quality;
    if (!quality) {
      throw new Error('в фикстуре нет блока качества данных');
    }
    render(<DataQualityBar quality={quality} />);

    expect(screen.getByText('SYNTH_2025_V1')).toBeInTheDocument();
    expect(screen.getByText('не подтверждён')).toBeInTheDocument();
    // Статус периода и «факт закрыт по» — в полосе статуса, здесь они не повторяются.
    expect(screen.queryByText(/Факт закрыт по/)).not.toBeInTheDocument();
    expect(screen.queryByText(/ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ/)).not.toBeInTheDocument();
    // Момент импорта показывается датой и временем, а не строкой ISO.
    expect(screen.getByText(/11\.04\.(20)?25/)).toBeInTheDocument();
    expect(screen.queryByText(/2025-04-11T09:20:00Z/)).not.toBeInTheDocument();
  });

  it('состав наборов данных убран в подсказку', async () => {
    const quality = ytdDashboard.data_quality;
    if (!quality) {
      throw new Error('в фикстуре нет блока качества данных');
    }
    render(<DataQualityBar quality={quality} />);

    // Технический код набора на самой полосе не показывается — только в подсказке.
    expect(screen.queryByText('FIN_PLAN')).not.toBeInTheDocument();
    if (quality.last_applied_dataset !== null) {
      expect(screen.queryByText(new RegExp(quality.last_applied_dataset))).not.toBeInTheDocument();
    }

    fireEvent.click(screen.getByText('Наборы данных'));

    expect(await screen.findByText('FIN_PLAN')).toBeInTheDocument();
  });
});

describe('Полоса статуса', () => {
  it('в режиме квартала называет квартал: у него нет одного месяца', () => {
    render(<DashboardStatus meta={quarterDashboard.meta} selected={quarterDashboard.selected_period} />);

    expect(screen.getByText('I квартал 2025')).toBeInTheDocument();
  });
});

describe('Ключевые изменения', () => {
  it('утверждения превращаются во фразы, а уведомления — в сообщения', () => {
    render(<InsightsPanel insights={closedMonthDashboard.insights} alerts={closedMonthDashboard.alerts} />);

    expect(screen.getByText(`Расходы ниже плана на 210${SPACE}₽ (22,34${SPACE}%)`)).toBeInTheDocument();
    expect(
      screen.getByText(`Наибольший вклад в отклонение от плана — Доход (−100${SPACE}₽, 32,26${SPACE}% итога)`),
    ).toBeInTheDocument();
    expect(screen.getByText('Начальный остаток года не подтверждён бизнесом')).toBeInTheDocument();
  });

  it('уровень важности нейтрален: ATTENTION — предупреждение, INFO — сведения', () => {
    render(<InsightsPanel insights={[]} alerts={closedMonthDashboard.alerts} />);

    expect(document.querySelectorAll('.ant-alert-warning')).toHaveLength(4);
    expect(document.querySelectorAll('.ant-alert-info')).toHaveLength(1);
    expect(screen.queryByText(/хорошо|плохо/i)).not.toBeInTheDocument();
  });

  it('неизвестный код не показывается и не ломает список', () => {
    const insights: Statement[] = [
      { code: 'CODE_FROM_THE_FUTURE', severity: 'INFO', values: { amount: '1.00' } },
      ...ytdDashboard.insights,
    ];
    render(<InsightsPanel insights={insights} alerts={[]} />);

    expect(screen.queryByText(/CODE_FROM_THE_FUTURE/)).not.toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(ytdDashboard.insights.length);
  });

  it('без утверждений — пояснение, а не пустая карточка', () => {
    render(<InsightsPanel insights={[]} alerts={[]} />);

    expect(screen.getByText('Нет утверждений, подтверждённых числами периода')).toBeInTheDocument();
  });
});

describe('подсказки графиков считают каноническим форматом (2.5P)', () => {
  const NBSP = '\u00A0';

  function tooltipOf(option: { tooltip?: unknown }, index: number): string {
    const tooltip = option.tooltip as { formatter: (params: unknown) => string };
    return tooltip.formatter([{ dataIndex: index }]);
  }

  it('структура (donut): сумма показана коротко, а не сырыми рублями', () => {
    const item = { ...ytdDashboard.structures.expenses.items[0], amount: '640265432.24' };
    const option = buildStructureOption([{ item, value: 640265432.24 }]);
    // У donut подсказка по элементу: параметр приходит объектом, а не массивом.
    const tooltip = option.tooltip as { formatter: (params: unknown) => string };
    const text = tooltip.formatter({ dataIndex: 0 });
    expect(text).toContain(`640,3${NBSP}млн${NBSP}₽`);
    expect(text).not.toContain(`780${NBSP}264${NBSP}867,24`);
  });

  it('крупнейшие статьи (bar): та же шкала', () => {
    const item = ytdDashboard.top_expenses.items[0];
    const option = buildTopExpensesOption([{ ...item, amount: '7720000000.00' }]);

    const text = tooltipOf(option, 0);
    expect(text).toContain(`7,72${NBSP}млрд${NBSP}₽`);
    expect(text).not.toContain(`7${NBSP}720${NBSP}000${NBSP}000,00`);
  });

  it('драйверы (bar): та же шкала', () => {
    const drivers = ytdDashboard.drivers?.variance;
    const item = { ...drivers!.items[0], contribution: '125400.00', category_name: 'Топливо' };
    const option = buildDriversOption([item], 'План периода');

    const text = tooltipOf(option, 0);
    expect(text).toContain(`125,4${NBSP}тыс.${NBSP}₽`);
    expect(text).not.toContain(`125${NBSP}400,00`);
  });

  it('оси считают той же шкалой, что подсказки', () => {
    const option = buildTopExpensesOption([...ytdDashboard.top_expenses.items]);
    const axis = option.xAxis as { axisLabel: { formatter: (tick: number) => string } };

    expect(axis.axisLabel.formatter(780_000_000)).toBe(`780,0${NBSP}млн`);
    expect(axis.axisLabel.formatter(125_400)).toBe(`125,4${NBSP}тыс.`);
  });
});
