// Modified for the Nova BI demo edition. See NOTICE.
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { DashboardResponse, MetricValues } from '../../api/types';
import {
  closedMonthDashboard,
  noDataMonthDashboard,
  openMonthDashboard,
  quarterDashboard,
  ytdDashboard,
} from '../../test/fixtures/dashboard';
import { KpiCards, ytdContextOf } from './KpiCards';

// Testing Library приводит неразрывные пробелы форматтеров к обычным.
const SPACE = ' ';

function ytdBlocks(): HTMLElement[] {
  return screen.queryAllByTestId('kpi-ytd');
}

function cardOf(title: string): HTMLElement {
  const card = screen.getByText(title).closest('.ant-card');
  if (!(card instanceof HTMLElement)) {
    throw new Error(`карточка «${title}» не найдена`);
  }
  return card;
}

const NULL_METRICS: MetricValues = {
  fact: null,
  plan: null,
  variance_amount: null,
  variance_pct: null,
  progress_pct: null,
  pct_reason: null,
};

describe('KpiCards: накопленный итог года (D46)', () => {
  it('в режиме месяца показывает итог с начала года отдельно от выбранного месяца', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    // Две главные карточки — у каждой свой блок итога; у остатка его нет.
    expect(ytdBlocks()).toHaveLength(2);
    const expenses = within(cardOf('Расходы')).getByTestId('kpi-ytd');
    expect(expenses).toHaveTextContent('С начала года · январь–март 2025');
    expect(expenses).toHaveTextContent(`1,90${SPACE}тыс.${SPACE}₽`);
    expect(expenses).toHaveTextContent(`2,42${SPACE}тыс.${SPACE}₽`);
    expect(expenses).toHaveTextContent('−21,49');
    expect(within(cardOf('Остаток денежных средств')).queryByTestId('kpi-ytd')).toBeNull();
  });

  it('в режиме квартала показывает тот же итог с начала года', () => {
    render(<KpiCards data={quarterDashboard} />);

    expect(ytdBlocks()).toHaveLength(2);
    expect(within(cardOf('Расходы')).getByTestId('kpi-ytd')).toHaveTextContent(
      `С начала года · январь–март 2025`,
    );
  });

  it('отделяет предварительный месяц от итога года и говорит об этом явно', () => {
    render(<KpiCards data={openMonthDashboard} />);

    const expenses = cardOf('Расходы');
    // Факт выбранного открытого апреля — отдельно, итог года — январь–март.
    expect(expenses).toHaveTextContent(`310${SPACE}₽`);
    // Подпись сравнения — в дательном падеже.
    expect(expenses).toHaveTextContent('К марту 2025');
    expect(expenses).not.toHaveTextContent('К март 2025');
    const ytd = within(expenses).getByTestId('kpi-ytd');
    expect(ytd).toHaveTextContent('январь–март 2025');
    expect(ytd).toHaveTextContent(
      'Апрель 2025 — предварительные данные, в итог с начала года не входят.',
    );
  });

  it('для месяца без данных оставляет «Нет данных», а итог года — по закрытым месяцам', () => {
    render(<KpiCards data={noDataMonthDashboard} />);

    const expenses = cardOf('Расходы');
    expect(expenses).toHaveTextContent('Нет данных');
    const ytd = within(expenses).getByTestId('kpi-ytd');
    expect(ytd).toHaveTextContent('январь–март 2025');
    expect(ytd).toHaveTextContent('За май 2025 данных нет; итог с начала года — по закрытым месяцам.');
    expect(expenses).not.toHaveTextContent(`0,00${SPACE}₽`);
  });

  it('без закрытых месяцев не выдумывает нулей', () => {
    const data: DashboardResponse = {
      ...openMonthDashboard,
      ytd: {
        periods: [],
        period_from: null,
        period_to: null,
        totals: { income: NULL_METRICS, expenses: NULL_METRICS, net_cashflow: NULL_METRICS },
        groups: [],
      },
    };

    render(<KpiCards data={data} />);

    const ytd = within(cardOf('Расходы')).getByTestId('kpi-ytd');
    expect(ytd).toHaveTextContent('Закрытых месяцев нет — итога с начала года нет');
    expect(ytd).not.toHaveTextContent('₽');
    expect(ytd).not.toHaveTextContent('0,00');
  });

  it('в режиме квартала остаток подписан концом цепочки закрытых месяцев, а не «—»', () => {
    render(<KpiCards data={quarterDashboard} />);

    const balance = cardOf('Остаток денежных средств');
    expect(balance).toHaveTextContent(/На конец\s*марта 2025/);
  });

  it('в режиме «Весь год» второй блок итога не нужен', () => {
    render(<KpiCards data={ytdDashboard} />);

    expect(ytdBlocks()).toHaveLength(0);
  });
});

describe('ytdContextOf', () => {
  it('объясняет квартал с открытым месяцем', () => {
    const context = ytdContextOf(openMonthDashboard.ytd, {
      mode: 'QUARTER',
      period: null,
      quarter: 2,
      periods: ['2025-04', '2025-05', '2025-06'],
      status: null,
      preliminary: true,
      has_fact: true,
    });

    expect(context).toEqual({
      range: 'январь–март 2025',
      note: 'Открытые месяцы квартала — предварительные данные и в итог с начала года не входят.',
    });
  });

  it('не показывает итог без ответа backend или в режиме года', () => {
    expect(ytdContextOf(null, closedMonthDashboard.selected_period)).toBeNull();
    expect(ytdContextOf(ytdDashboard.ytd, ytdDashboard.selected_period)).toBeNull();
  });
});

describe('KpiCards: бизнес-вид карточки (2.5A)', () => {
  it('показывает План, Факт и Отклонение и не показывает Выполнение', () => {
    render(<KpiCards data={closedMonthDashboard} />);
    const card = cardOf('Доходы');

    expect(within(card).getAllByText('План').length).toBeGreaterThan(0);
    expect(within(card).getAllByText('Отклонение').length).toBeGreaterThan(0);
    // «Факт» подписан в блоке итога года; основное значение карточки — сам факт периода.
    expect(within(card).getAllByText('Факт').length).toBeGreaterThan(0);
    expect(within(card).queryByText('Выполнение')).not.toBeInTheDocument();
  });

  it('ни в одной карточке дашборда нет строки «Выполнение»', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    expect(screen.queryByText('Выполнение')).not.toBeInTheDocument();
  });

  it('крупные суммы показаны сокращённо, точное значение — в подсказке', () => {
    render(<KpiCards data={closedMonthDashboard} />);
    const card = cardOf('Расходы');

    // Значение карточки — сокращённая сумма вида «640,3 млн ₽»; полная сумма остаётся в title.
    const compact = within(card).getAllByText(/(млн|млрд|тыс\.) ₽/u);
    expect(compact.length).toBeGreaterThan(0);
  });
});

describe('KpiCards: состав показателей (2.5L)', () => {
  it('доходы показаны отдельной карточкой', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    expect(cardOf('Доходы')).toBeInTheDocument();
  });

  it('денежный результат в показателях периода не показывается', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    expect(screen.queryByText('Денежный результат')).not.toBeInTheDocument();
  });

  it('расходные группы показаны такими же карточками, а не плашками (2.5N)', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    for (const name of ['ФОТ', 'Расходы по персоналу', 'Проект', 'Прочие расходы']) {
      const card = screen.getByText(name).closest('.ant-card');
      expect(card).not.toBeNull();
      expect(card?.className).toContain('ant-card-small');
      expect(card?.querySelector('.ant-card-head')).not.toBeNull();
      expect(card?.querySelector('.ant-card-body')).not.toBeNull();
    }
    // Полосы-плашки больше нет.
    expect(screen.queryByRole('group', { name: 'Расходы по группам' })).not.toBeInTheDocument();
  });

  it('доля группы приходит из ответа backend и не пересчитывается страницей', () => {
    const data: DashboardResponse = {
      ...closedMonthDashboard,
      finance_summary: {
        ...closedMonthDashboard.finance_summary,
        groups: closedMonthDashboard.finance_summary.groups.map((group) =>
          group.code === 'PAYROLL' ? { ...group, share_pct: '24.80' } : group,
        ),
      },
    };

    render(<KpiCards data={data} />);

    const card = screen.getByText('ФОТ').closest('.ant-card') as HTMLElement;
    expect(card).toHaveTextContent(`24,8${SPACE}%`);
    expect(within(card).getByText('Доля расходов')).toBeInTheDocument();
  });

  it('без итога расходов доля — «н/з», а не ноль', () => {
    const data: DashboardResponse = {
      ...closedMonthDashboard,
      finance_summary: {
        ...closedMonthDashboard.finance_summary,
        groups: closedMonthDashboard.finance_summary.groups.map((group) =>
          group.kind === 'expense' ? { ...group, share_pct: null } : group,
        ),
      },
    };

    render(<KpiCards data={data} />);

    const card = screen.getByText('ФОТ').closest('.ant-card') as HTMLElement;
    expect(within(card).getByText('н/з')).toBeInTheDocument();
    expect(card).not.toHaveTextContent(`0,0${SPACE}%`);
  });

  it('без суммы группы доли нет вовсе: «—», а не «н/з»', () => {
    render(<KpiCards data={noDataMonthDashboard} />);

    const card = screen.getByText('ФОТ').closest('.ant-card') as HTMLElement;
    expect(within(card).queryByText('н/з')).not.toBeInTheDocument();
    expect(within(card).getAllByText('—').length).toBeGreaterThan(0);
  });
});

describe('KpiCards: карточки одного вида (2.5M)', () => {
  function kpiCards(): HTMLElement[] {
    return ['Доходы', 'Расходы', 'Остаток денежных средств'].map((title) => {
      const card = screen.getByText(title).closest('.ant-card');
      if (!(card instanceof HTMLElement)) {
        throw new Error(`карточка «${title}» не найдена`);
      }
      return card;
    });
  }

  it('три показателя периода — три карточки одной конструкции', () => {
    render(<KpiCards data={closedMonthDashboard} />);
    const cards = kpiCards();

    expect(cards).toHaveLength(3);
    for (const card of cards) {
      // Одна и та же карточка antd: размер, шапка, тело и акцент сверху.
      expect(card.className).toContain('ant-card-small');
      expect(card.querySelector('.ant-card-head')).not.toBeNull();
      expect(card.querySelector('.ant-card-body')).not.toBeNull();
      expect(card.style.borderTop).toMatch(/3px solid/u);
      expect(card.style.height).toBe('100%');
    }
  });

  it('ряд показателей выровнен по высоте, а не по верхнему краю', () => {
    render(<KpiCards data={closedMonthDashboard} />);
    const row = kpiCards()[0].closest('.ant-row');

    // Без align=stretch карточка без блока итога года заканчивалась бы выше соседних.
    expect(row?.className).toContain('ant-row-stretch');
  });

  it('вторичные строки у всех трёх отбиты одинаково', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    for (const card of kpiCards()) {
      const separated = Array.from(card.querySelectorAll<HTMLElement>('.ant-card-body div')).filter(
        (node) => node.style.borderTop.includes('1px solid'),
      );
      expect(separated.length).toBeGreaterThan(0);
    }
  });

  it('расходные карточки сохраняют сумму и долю', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    for (const name of ['ФОТ', 'Расходы по персоналу', 'Проект', 'Прочие расходы']) {
      const card = screen.getByText(name).closest('.ant-card') as HTMLElement;
      expect(card.textContent).toContain('₽');
      expect(card.textContent).toContain('%');
    }
  });
});

/** Единый визуальный контракт всех семи показателей периода (2.5N). */
describe('KpiCards: все показатели одного класса (2.5N)', () => {
  const ALL = [
    'Доходы',
    'Расходы',
    'Остаток денежных средств',
    'ФОТ',
    'Расходы по персоналу',
    'Проект',
    'Прочие расходы',
  ];

  function cardOfTitle(title: string): HTMLElement {
    const head = Array.from(document.querySelectorAll('.ant-card-head-title')).find((node) =>
      (node.textContent ?? '').trim().startsWith(title),
    );
    const card = head?.closest('.ant-card');
    if (!(card instanceof HTMLElement)) {
      throw new Error(`карточка «${title}» не найдена`);
    }
    return card;
  }

  it('семь показателей — семь карточек одной конструкции', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    for (const title of ALL) {
      const card = cardOfTitle(title);
      expect(card.className).toContain('ant-card-small');
      expect(card.querySelector('.ant-card-head')).not.toBeNull();
      expect(card.querySelector('.ant-card-body')).not.toBeNull();
      expect(card.style.borderTop).toMatch(/3px solid/u);
      expect(card.style.height).toBe('100%');
      // Тело — колонка с крупным значением и вторичными строками за чертой.
      const separated = Array.from(card.querySelectorAll<HTMLElement>('.ant-card-body div')).filter(
        (node) => node.style.borderTop.includes('1px solid'),
      );
      expect(separated.length).toBeGreaterThan(0);
    }
  });

  it('главное значение расходной карточки — такая же сумма, как у остальных', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    const sizes = ALL.map((title) => {
      const value = cardOfTitle(title).querySelector<HTMLElement>('.bi-numeric');
      return value?.style.fontSize;
    });
    expect(new Set(sizes).size).toBe(1);
    expect(sizes[0]).toBe('30px');
  });

  it('расходные карточки лежат в своём ряду и выровнены по высоте', () => {
    render(<KpiCards data={closedMonthDashboard} />);
    const row = cardOfTitle('ФОТ').closest('.ant-row');

    expect(row?.className).toContain('ant-row-stretch');
    expect(row?.children).toHaveLength(4);
    for (const column of Array.from(row?.children ?? [])) {
      expect(column.className).toMatch(/ant-col-xl-6/u);
    }
  });

  it('плашек, чипов и бейджей вместо карточек больше нет', () => {
    render(<KpiCards data={closedMonthDashboard} />);

    for (const name of ['ФОТ', 'Расходы по персоналу', 'Проект', 'Прочие расходы']) {
      expect(screen.getByText(name).closest('.ant-tag')).toBeNull();
      expect(screen.getByText(name).closest('.ant-badge')).toBeNull();
    }
  });
});
