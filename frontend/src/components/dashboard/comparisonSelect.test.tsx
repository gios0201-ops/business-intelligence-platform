import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Comparison } from '../../api/types';
import {
  closedMonthDashboard,
  periodCatalog,
  quarterDashboard,
  selectedComparisonDashboard,
} from '../../test/fixtures/dashboard';
import { comparisonOptions, parseTargetKey, targetKey } from './ComparisonSelector';
import { InsightsPanel } from './InsightsPanel';
import { KpiCards } from './KpiCards';
import { PeriodComparisonPanel } from './PeriodComparisonPanel';
import { RankingsPanel } from './RankingsPanel';
import { VarianceDriversPanel } from './VarianceDriversPanel';

// Testing Library приводит неразрывные пробелы форматтеров к обычным.
const SPACE = ' ';

/** В тестовом окружении `matchMedia` ни на что не отвечает «да» — это экран телефона. */
const narrowMatchMedia = window.matchMedia;
function useWideScreen() {
  window.matchMedia = (query: string) => ({ ...narrowMatchMedia(query), matches: true });
}
afterEach(() => {
  window.matchMedia = narrowMatchMedia;
});

function comparisonOf(data: typeof closedMonthDashboard): Comparison {
  if (!data.comparison) {
    throw new Error('в фикстуре нет сравнения');
  }
  return data.comparison;
}

function selectBox(): HTMLElement {
  const input = screen.getByLabelText('Период сравнения');
  return (input.closest('.ant-select') as HTMLElement | null) ?? input;
}

async function openOptions(): Promise<HTMLElement[]> {
  fireEvent.mouseDown(selectBox());
  return waitFor(() => {
    const items = Array.from(document.querySelectorAll<HTMLElement>('.ant-select-item-option'));
    if (items.length < 3) {
      throw new Error('календарь периодов ещё не загружен');
    }
    return items;
  });
}

function option(items: HTMLElement[], text: string): HTMLElement {
  const found = items.find((item) => item.textContent === text);
  if (!found) {
    throw new Error(`нет варианта «${text}»: ${items.map((item) => item.textContent).join(', ')}`);
  }
  return found;
}

describe('Сравнение периодов: выбор базы (Phase 1.1)', () => {
  it('по умолчанию — предыдущий период; база видна и до загрузки календаря', () => {
    render(
      <PeriodComparisonPanel
        comparison={comparisonOf(closedMonthDashboard)}
        onCompare={vi.fn()}
        catalog={null}
      />,
    );

    expect(screen.getByText('Сравнение периодов')).toBeInTheDocument();
    expect(screen.getByText('Основной:')).toBeInTheDocument();
    expect(screen.getByText('Март 2025')).toBeInTheDocument();
    expect(selectBox()).toHaveTextContent('Предыдущий период · февраль 2025');
    expect(screen.queryByRole('button', { name: 'Предыдущий период' })).not.toBeInTheDocument();
  });

  it('список — только месяцы; без факта и основной период видны, но не выбираются', async () => {
    const onCompare = vi.fn();
    render(
      <PeriodComparisonPanel
        comparison={comparisonOf(closedMonthDashboard)}
        onCompare={onCompare}
        catalog={periodCatalog}
      />,
    );

    const items = await openOptions();

    const texts = items.map((item) => item.textContent);
    expect(texts).toContain('Январь 2025');
    expect(texts).toContain('Апрель 2025 — предварительно');
    // Годы без факта не предлагаются: выбрать в них нечего.
    expect(texts.some((text) => text?.includes('2024') || text?.includes('2026'))).toBe(false);
    for (const disabled of ['Март 2025 — основной период', 'Май 2025 — нет факта']) {
      expect(option(items, disabled)).toHaveClass('ant-select-item-option-disabled');
    }

    fireEvent.click(option(items, 'Январь 2025'));

    expect(onCompare).toHaveBeenCalledWith({ year: 2025, month: 1 });
  });

  it('выбранная база: подписи называют её, быстрый возврат к предыдущему периоду', () => {
    useWideScreen();
    const onCompare = vi.fn();
    render(
      <PeriodComparisonPanel
        comparison={comparisonOf(selectedComparisonDashboard)}
        onCompare={onCompare}
        catalog={periodCatalog}
      />,
    );

    expect(selectBox()).toHaveTextContent('Январь 2025');
    expect(screen.getByRole('columnheader', { name: 'январь 2025' })).toBeInTheDocument();
    // Несоседние периоды — это не MoM, а изменение к выбранному периоду.
    expect(
      screen.getByText(
        /Сравнивается факт с фактом: март 2025 к январю 2025 — изменение к выбранному периоду\./,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/MoM/)).not.toBeInTheDocument();
    const expenses = screen.getByText('Расходы').closest('tr') as HTMLElement;
    expect(expenses).toHaveTextContent(`+80${SPACE}₽ (+12,31${SPACE}%)`);

    fireEvent.click(screen.getByRole('button', { name: 'Предыдущий период' }));

    expect(onCompare).toHaveBeenCalledWith(null);
  });

  it('предварительность называется отдельно для основного периода и для базы', () => {
    const base = comparisonOf(selectedComparisonDashboard);
    const comparison: Comparison = {
      ...base,
      previous: base.previous && { ...base.previous, status: 'OPEN', preliminary: true },
    };

    render(<PeriodComparisonPanel comparison={comparison} onCompare={vi.fn()} />);

    expect(screen.getByText('БАЗА СРАВНЕНИЯ ПРЕДВАРИТЕЛЬНАЯ')).toBeInTheDocument();
    expect(screen.queryByText('ПРЕДВАРИТЕЛЬНЫЕ ДАННЫЕ')).not.toBeInTheDocument();
  });

  it('база без факта — причина, а не нули; выбор базы остаётся доступным', () => {
    const base = comparisonOf(selectedComparisonDashboard);
    const comparison: Comparison = {
      ...base,
      available: false,
      reason: 'COMPARISON_PERIOD_NO_FACT',
      totals: [],
      groups: [],
    };

    render(<PeriodComparisonPanel comparison={comparison} onCompare={vi.fn()} />);

    expect(
      screen.getByText('Нет данных для сравнения: в периоде сравнения нет факта'),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Период сравнения')).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(`0,00${SPACE}₽`))).not.toBeInTheDocument();
  });

  it('на телефоне блок — список без таблицы, выбор базы на всю ширину', () => {
    render(
      <PeriodComparisonPanel
        comparison={comparisonOf(selectedComparisonDashboard)}
        onCompare={vi.fn()}
      />,
    );

    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    const row = selectBox().parentElement as HTMLElement;
    expect(row.style.flex).toBe('1 1 100%');
  });

  it('без обработчика выбора блок только показывает сравнение', () => {
    render(<PeriodComparisonPanel comparison={comparisonOf(selectedComparisonDashboard)} />);

    expect(screen.queryByLabelText('Период сравнения')).not.toBeInTheDocument();
  });
});

describe('Сравнение периодов: варианты для квартала', () => {
  it('квартал сравнивается только с кварталом; квартал без факта недоступен', () => {
    const current = comparisonOf(quarterDashboard).current;

    const [group] = comparisonOptions(periodCatalog, current);

    expect(group?.label).toBe('2025');
    expect(group?.options.map((item) => [item.label, item.disabled])).toEqual([
      ['I квартал 2025 — основной период', true],
      ['II квартал 2025 — предварительно', false],
      ['III квартал 2025 — нет факта', true],
      ['IV квартал 2025 — нет факта', true],
    ]);
  });

  it('ключ варианта однозначно разбирается обратно', () => {
    expect(parseTargetKey(targetKey({ year: 2025, quarter: 3 }))).toEqual({ year: 2025, quarter: 3 });
    expect(parseTargetKey(targetKey({ year: 2026, month: 8 }))).toEqual({ year: 2026, month: 8 });
    expect(parseTargetKey('previous')).toBeNull();
  });
});

describe('Выбранная база в KPI, драйверах, рейтингах и утверждениях', () => {
  it('KPI подписывает изменение выбранным периодом', () => {
    render(<KpiCards data={selectedComparisonDashboard} />);

    const expenses = screen.getByText('Расходы').closest('.ant-card') as HTMLElement;
    expect(expenses).toHaveTextContent('К январю 2025');
    expect(expenses).not.toHaveTextContent('К февралю 2025');
    expect(expenses).toHaveTextContent(`+80${SPACE}₽`);
  });

  it('вкладка драйверов и рейтинги называют выбранную базу', () => {
    render(
      <>
        <VarianceDriversPanel
          drivers={selectedComparisonDashboard.drivers!}
          comparison={selectedComparisonDashboard.comparison}
        />
        <RankingsPanel
          top={selectedComparisonDashboard.top_expenses}
          rankings={{ ...selectedComparisonDashboard.rankings!, growth: [] }}
          comparison={selectedComparisonDashboard.comparison}
        />
      </>,
    );

    expect(screen.getByRole('tab', { name: 'Изменение к январю 2025' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Изменение к предыдущему периоду' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'Наибольший рост' }));
    expect(screen.getByText('Статей с ростом к январю 2025 нет')).toBeInTheDocument();
  });

  it('утверждения называют оба периода и не говорят «за месяц»', () => {
    render(
      <InsightsPanel
        insights={selectedComparisonDashboard.insights}
        alerts={selectedComparisonDashboard.alerts}
      />,
    );

    const card = screen.getByText('Ключевые изменения').closest('.ant-card') as HTMLElement;
    expect(
      within(card).getByText(`Расходы в марте 2025 больше, чем в январе 2025, на 80${SPACE}₽ (12,31${SPACE}%)`),
    ).toBeInTheDocument();
    expect(within(card).getByText(/^Наибольший рост к январю 2025 — Материалы/)).toBeInTheDocument();
    expect(
      within(card).getByText(`Изменение доходов к январю 2025 — 50,00${SPACE}% (порог внимания — 20,00${SPACE}%)`),
    ).toBeInTheDocument();
    expect(card).not.toHaveTextContent(/за месяц|к предыдущему периоду/);
  });
});
