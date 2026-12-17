import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { closedMonthDashboard } from '../../test/fixtures/dashboard';
import { HeadcountPanel } from './HeadcountPanel';

/**
 * Пользовательский вид численности (2.5A): показываются только группы верхнего уровня.
 * Детализация (строители, водители) остаётся в данных и в ответе API — она источник агрегата
 * «Рабочий персонал», — но пользователю не выводится.
 */
describe('HeadcountPanel: только верхний уровень справочника', () => {
  it('показывает «Рабочий персонал» и «РСиС» и не показывает детализацию', () => {
    render(<HeadcountPanel headcount={closedMonthDashboard.headcount} isYtd={false} />);

    expect(screen.getAllByText('Рабочий персонал').length).toBeGreaterThan(0);
    expect(screen.getAllByText('РСиС').length).toBeGreaterThan(0);
    expect(screen.queryByText('Строители')).not.toBeInTheDocument();
    expect(screen.queryByText('Водители')).not.toBeInTheDocument();
  });

  it('дочерние группы остаются в данных ответа API', () => {
    const codes = closedMonthDashboard.headcount.periods[0].groups.map((group) => group.code);

    expect(codes).toContain('WORKERS_BUILDERS');
    expect(codes).toContain('WORKERS_DRIVERS');
  });

  it('средняя численность берётся из ответа и не пересчитывается на frontend', () => {
    render(<HeadcountPanel headcount={closedMonthDashboard.headcount} isYtd={false} />);

    // 108,00 из average_closed_actual — среднее по закрытым месяцам с фактом (105, 108, 111).
    // Frontend показывает его как есть, округляя только для показа.
    expect(screen.getAllByText('108 чел.').length).toBeGreaterThan(0);
    expect(screen.getAllByText('20 чел.').length).toBeGreaterThan(0);
  });
});
