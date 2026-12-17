import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { Actualization, DashboardMeta, PeriodString } from '../../api/types';
import { monthReference } from '../../test/fixtures/reference';
import { DataActualizationBanner } from './DataActualizationBanner';

/** Плашка получает состояние и, если месяц один, сам месяц: так её зовут все страницы. */
function props(
  actualization: Actualization,
  extra: Partial<DashboardMeta> = {},
): { actualization: Actualization; month: PeriodString | null } {
  const merged: DashboardMeta = { ...monthReference.meta, ...extra, actualization };
  return {
    actualization,
    month: merged.mode === 'MONTH' ? merged.requested_period : null,
  };
}

const COMPLETE: Actualization = {
  status: 'COMPLETE',
  effective_date: '2026-09-25',
  missing_periods: [],
};

describe('Плашка актуализации (2.5H)', () => {
  it('месяц называет и месяц, и дату', () => {
    render(
      <DataActualizationBanner
        {...props(COMPLETE, { mode: 'MONTH', requested_period: '2026-01' })}
      />,
    );

    expect(
      screen.getByText('Данные за январь 2026 актуализированы на 25.09.2026'),
    ).toBeInTheDocument();
  });

  it('несколько месяцев — дата состояния, без названия месяца', () => {
    render(
      <DataActualizationBanner
        {...props(COMPLETE, {
          mode: 'RANGE',
          requested_period: null,
          requested_periods: ['2026-01', '2026-02'],
        })}
      />,
    );

    expect(
      screen.getByText('Период актуализирован по состоянию на 25.09.2026'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/за январь/)).not.toBeInTheDocument();
  });

  it('месяц без даты — неполнота названа, выдуманной даты нет', () => {
    render(
      <DataActualizationBanner
        {...props({
          status: 'INCOMPLETE',
          effective_date: null,
          missing_periods: ['2026-03'],
        })}
      />,
    );

    expect(screen.getByText('Период актуализирован не полностью')).toBeInTheDocument();
    expect(screen.getByText('Нет даты актуализации: март 2026')).toBeInTheDocument();
    expect(screen.queryByText(/актуализированы на/)).not.toBeInTheDocument();
  });

  it('период ни разу не актуализировали — плашки нет', () => {
    const { container } = render(
      <DataActualizationBanner
        {...props({ status: 'NONE', effective_date: null, missing_periods: [] })}
      />,
    );

    expect(container).toBeEmptyDOMElement();
  });

  it('доступность: блок читается как статус, а не объявляется поверх работы', () => {
    render(
      <DataActualizationBanner
        {...props(COMPLETE, { mode: 'MONTH', requested_period: '2026-01' })}
      />,
    );

    const banner = screen.getByRole('status');
    expect(banner).toHaveTextContent('актуализированы на 25.09.2026');
    expect(banner).toHaveAttribute('aria-live', 'off');
  });

  it('чёрным по белому: светлый фон и основной цвет текста', () => {
    render(
      <DataActualizationBanner
        {...props(COMPLETE, { mode: 'MONTH', requested_period: '2026-01' })}
      />,
    );

    const banner = screen.getByRole('status');
    expect(banner).toHaveStyle({ background: '#FFFFFF' });
    expect(screen.getByText(/актуализированы на/)).toHaveStyle({ color: '#16233D' });
  });
});
