import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { StructureChart } from './StructureChart';
import { TopExpensesChart } from './TopExpensesChart';

describe('пустые состояния: «нет данных» ≠ «нет движения»', () => {
  it('структура без факта — нет данных', () => {
    render(<StructureChart title="Структура доходов" structure={{ total: null, items: [] }} />);

    expect(screen.getByText('Нет данных за период')).toBeInTheDocument();
  });

  it('структура с нулевым фактом — нет движения, а не «нет данных»', () => {
    render(
      <StructureChart
        title="Структура доходов"
        structure={{
          total: '0.00',
          items: [{ code: 'ADV_SMR', name: 'Авансы', amount: '0.00', share_pct: null }],
        }}
      />,
    );

    expect(screen.getByText('Нет движения за период')).toBeInTheDocument();
    expect(screen.queryByText('Нет данных за период')).not.toBeInTheDocument();
  });

  it('Топ расходов без факта и без расходов', () => {
    const { unmount } = render(
      <TopExpensesChart
        top={{ limit: 20, total_expenses: null, excluded_zero: 0, negative_included: 0, items: [] }}
      />,
    );
    expect(screen.getByText('Нет данных за период')).toBeInTheDocument();
    unmount();

    render(
      <TopExpensesChart
        top={{ limit: 20, total_expenses: '0.00', excluded_zero: 27, negative_included: 0, items: [] }}
      />,
    );
    expect(screen.getByText('Нет расходов за период')).toBeInTheDocument();
  });
});
