import { Card, Tabs } from 'antd';

import type { Comparison, DriverItem, Rankings, TopExpenses } from '../../api/types';
import { comparedToText, comparisonBaseLabel } from './comparisonLabels';
import { DriverList } from './DriverList';
import { TopExpensesChart } from './TopExpensesChart';

const PLAN_BASE = 'План периода';

interface RankingsPanelProps {
  top: TopExpenses;
  /** `null` — рейтинги за период не считались; остаётся только Топ расходов. */
  rankings: Rankings | null;
  /** База роста и снижения — та же, что в блоке «Сравнение периодов». */
  comparison?: Comparison | null;
  onSelect?: (item: DriverItem) => void;
}

/**
 * Крупнейшие статьи и рейтинги одной карточкой: суммы расходов и три сортировки вкладов.
 * Отрицательные значения остаются видимыми — снижение такая же часть картины, как рост.
 */
export function RankingsPanel({ top, rankings, comparison = null, onSelect }: RankingsPanelProps) {
  const title = 'Крупнейшие статьи и рейтинги';
  const comparedTo = comparedToText(comparison);
  const base = comparisonBaseLabel(comparison);
  if (!rankings) {
    return (
      <Card title={title} style={{ height: '100%' }}>
        <TopExpensesChart top={top} />
      </Card>
    );
  }

  return (
    <Card title={title} style={{ height: '100%' }}>
      <Tabs
        items={[
          {
            key: 'top',
            label: 'Крупнейшие расходы',
            children: <TopExpensesChart top={top} />,
          },
          {
            key: 'variance',
            label: 'Наибольшее отклонение',
            children: (
              <DriverList
                items={rankings.variance}
                baseLabel={PLAN_BASE}
                emptyText="Отклонений от плана за период нет"
                ariaLabel="Статьи с наибольшим отклонением от плана"
                onSelect={onSelect}
              />
            ),
          },
          {
            key: 'growth',
            label: 'Наибольший рост',
            children: (
              <DriverList
                items={rankings.growth}
                baseLabel={base}
                emptyText={`Статей с ростом ${comparedTo} нет`}
                ariaLabel={`Статьи с наибольшим ростом ${comparedTo}`}
                onSelect={onSelect}
              />
            ),
          },
          {
            key: 'decline',
            label: 'Наибольшее снижение',
            children: (
              <DriverList
                items={rankings.decline}
                baseLabel={base}
                emptyText={`Статей со снижением ${comparedTo} нет`}
                ariaLabel={`Статьи с наибольшим снижением ${comparedTo}`}
                onSelect={onSelect}
              />
            ),
          },
        ]}
      />
    </Card>
  );
}
