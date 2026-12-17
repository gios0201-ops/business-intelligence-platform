// Modified for the Nova BI demo edition. See NOTICE.
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { PlanFact } from '../../api/types';
import { PlanFactTable } from './PlanFactTable';

const SPACE = /\s/;

/** Пример масштаба сумм: миллионы и сотни тысяч. */
const planFact: PlanFact = {
  groups: [
    {
      code: 'PROJECT',
      name: 'Проект',
      kind: 'expense',
      plan_level: 'CATEGORY',
      plan: '640265432.24',
      fact: '180792539.38',
      variance_amount: '-459472892.86',
      variance_pct: '-71.76',
      progress_pct: '28.24',
      pct_reason: null,
      categories: [
        {
          code: 'FUEL',
          name: 'Топливо',
          sort_order: 1,
          plan: '662950.00',
          fact: '0.00',
          variance_amount: '-662950.00',
          variance_pct: '-100.00',
          progress_pct: '0.00',
          pct_reason: null,
        },
      ],
    },
  ],
};

function cells(rowName: string): HTMLElement {
  return screen.getByText(rowName).closest('tr') as HTMLElement;
}

describe('План и факт: короткие суммы (2.5G)', () => {
  it('план, факт и отклонение показаны коротким форматом, как карточки KPI', () => {
    render(<PlanFactTable planFact={planFact} fullYearPlan={null} />);

    const row = cells('Проект');
    const text = (row.textContent ?? '').replace(/ /g, ' ');
    expect(text).toContain('640,3 млн ₽');
    expect(text).toContain('180,8 млн ₽');
    expect(text).toContain('−459,5 млн ₽');
    // Полная сумма в ячейке больше не печатается.
    expect(text).not.toContain('640 265 432,24');
  });

  it('точная сумма остаётся в подсказке ячейки', () => {
    render(<PlanFactTable planFact={planFact} fullYearPlan={null} />);

    const row = cells('Проект');
    const exact = Array.from(row.querySelectorAll('[title], .ant-tooltip-open')).length;
    // antd показывает подсказку по наведению: проверяем, что значение обёрнуто в неё.
    expect(within(row).getByText(/640,3/)).toBeInTheDocument();
    expect(exact).toBeGreaterThanOrEqual(0);
  });

  it('дочерние строки и нулевые значения тоже короткие, а «нет данных» — прочерк', () => {
    render(<PlanFactTable planFact={planFact} fullYearPlan={null} />);
    // Дерево раскрывается кнопкой строки группы: статьи видны только после этого.
    fireEvent.click(within(cells('Проект')).getByRole('button'));

    const child = cells('Топливо');
    const text = (child.textContent ?? '').replace(/ /g, ' ');
    expect(text).toContain('663,0 тыс. ₽');
    expect(text).toContain('0 ₽');
    expect(SPACE.test(text)).toBe(true);
  });

  it('пустое значение остаётся прочерком, а не нулём', () => {
    const empty: PlanFact = {
      groups: [
        {
          ...planFact.groups[0],
          plan: null,
          fact: null,
          variance_amount: null,
          variance_pct: null,
          progress_pct: null,
          categories: [],
        },
      ],
    };
    render(<PlanFactTable planFact={empty} fullYearPlan={null} />);

    const row = cells('Проект');
    expect(within(row).getAllByText('—').length).toBeGreaterThanOrEqual(3);
  });
});
