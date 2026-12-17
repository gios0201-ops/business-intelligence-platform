import { Alert, Card, Empty, Flex, Tabs, Typography } from 'antd';

import type { Comparison, DriverItem, DriverSet, Drivers } from '../../api/types';
import { decimalSign, formatMoney } from '../../utils/formatters';
import { comparedToText, comparisonBaseLabel } from './comparisonLabels';
import { DriverList } from './DriverList';
import { driverReasonText } from './statements';
import { CompactMoney } from './values';

const VARIANCE_BASE = 'План периода';

/** Нераскрытая часть есть, только если она посчитана и не равна нулю. */
function hasUnattributed(set: DriverSet): boolean {
  const sign = decimalSign(set.unattributed);
  return sign !== null && sign !== 'zero';
}

function DriverPane({
  set,
  baseLabel,
  ariaLabel,
  emptyText,
  onSelect,
}: {
  set: DriverSet;
  baseLabel: string;
  ariaLabel: string;
  emptyText: string;
  onSelect?: (item: DriverItem) => void;
}) {
  if (!set.available) {
    return <Empty description={driverReasonText(set.reason)} />;
  }

  return (
    <Flex vertical gap="small">
      <Typography.Text type="secondary">
        Всего: <CompactMoney value={set.total} signed /> · разложено по статьям:{' '}
        <CompactMoney value={set.attributed} signed />
      </Typography.Text>
      {hasUnattributed(set) && (
        <Alert
          type="info"
          showIcon
          title={`Часть отклонения не раскладывается по категориям: ${formatMoney(set.unattributed, { signed: true })}`}
          description="У этих статей нет плана, а подставлять им ноль нельзя: отсутствие плана — не нулевой план."
        />
      )}
      <DriverList
        items={set.items}
        baseLabel={baseLabel}
        emptyText={emptyText}
        ariaLabel={ariaLabel}
        onSelect={onSelect}
      />
    </Flex>
  );
}

/**
 * Из чего сложилось отклонение: вклад строк справочника в отклонение от плана и в изменение к
 * базе сравнения — предыдущему или выбранному пользователем периоду. Это арифметика
 * разностей, а не объяснение причин.
 */
export function VarianceDriversPanel({
  drivers,
  comparison = null,
  onSelect,
}: {
  drivers: Drivers;
  /** База изменения — та же, что в блоке «Сравнение периодов»; без неё — «предыдущий период». */
  comparison?: Comparison | null;
  onSelect?: (item: DriverItem) => void;
}) {
  const comparedTo = comparedToText(comparison);
  return (
    <Card title="Из чего сложилось отклонение" style={{ height: '100%' }}>
      <Tabs
        items={[
          {
            key: 'variance',
            label: 'Отклонение от плана',
            children: (
              <DriverPane
                set={drivers.variance}
                baseLabel={VARIANCE_BASE}
                ariaLabel="Вклад статей в отклонение от плана"
                emptyText="Ни у одной статьи нет одновременно плана и факта: раскладывать нечего"
                onSelect={onSelect}
              />
            ),
          },
          {
            key: 'comparison',
            label: `Изменение ${comparedTo}`,
            children: (
              <DriverPane
                set={drivers.comparison}
                baseLabel={comparisonBaseLabel(comparison)}
                ariaLabel={`Вклад статей в изменение ${comparedTo}`}
                emptyText="Нет статей, у которых есть факт в обоих периодах"
                onSelect={onSelect}
              />
            ),
          },
        ]}
      />
    </Card>
  );
}
