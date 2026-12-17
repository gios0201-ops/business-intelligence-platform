// Modified for the Nova BI demo edition. See NOTICE.
import { Card, Table, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useMemo } from 'react';

import type { DecimalString, FullYearPlanItem, PctReason, PlanFact } from '../../api/types';
import { CompactMoney, PercentValue } from './values';

export interface PlanFactRow {
  key: string;
  name: string;
  groupCode: string;
  /** `null` — строка группы: детализация по ней не сужается до одной статьи. */
  categoryCode: string | null;
  isGroup: boolean;
  groupLevelPlan: boolean;
  plan: DecimalString | null;
  fact: DecimalString | null;
  varianceAmount: DecimalString | null;
  variancePct: DecimalString | null;
  /** Почему процентов нет при известных плане и факте (D59) — показывается «н/з». */
  pctReason: PctReason | null;
  annualPlan: DecimalString | null;
  children?: PlanFactRow[];
}

/** Строки дерева «группа → категории» из значений API, без расчётов. */
export function buildPlanFactRows(
  planFact: PlanFact,
  fullYearPlan: readonly FullYearPlanItem[] | null,
): PlanFactRow[] {
  const annual = new Map((fullYearPlan ?? []).map((item) => [item.code, item.plan]));
  return planFact.groups.map((group) => ({
    key: group.code,
    name: group.name,
    groupCode: group.code,
    categoryCode: null,
    isGroup: true,
    groupLevelPlan: group.plan_level === 'GROUP',
    plan: group.plan,
    fact: group.fact,
    varianceAmount: group.variance_amount,
    variancePct: group.variance_pct,
    pctReason: group.pct_reason,
    annualPlan: annual.get(group.code) ?? null,
    children: group.categories.map((category) => ({
      key: `${group.code}/${category.code}`,
      name: category.name,
      groupCode: group.code,
      categoryCode: category.code,
      isGroup: false,
      groupLevelPlan: false,
      plan: category.plan,
      fact: category.fact,
      varianceAmount: category.variance_amount,
      variancePct: category.variance_pct,
      pctReason: category.pct_reason,
      annualPlan: null,
    })),
  }));
}

/**
 * Деньги в таблице — тем же коротким форматом, что и карточки KPI: «640,3 млн ₽» вместо
 * «640 265 432,24 ₽». Точное значение не теряется: оно в подсказке ячейки.
 */
function money(value: DecimalString | null, signed = false) {
  return <CompactMoney value={value} signed={signed} />;
}


function columns(
  showAnnual: boolean,
  onSelect?: (row: PlanFactRow) => void,
): ColumnsType<PlanFactRow> {
  const name = (row: PlanFactRow) =>
    onSelect ? (
      <Typography.Link onClick={() => onSelect(row)}>{row.name}</Typography.Link>
    ) : (
      row.name
    );
  const base: ColumnsType<PlanFactRow> = [
    {
      title: 'Показатель',
      dataIndex: 'name',
      fixed: 'left',
      width: 260,
      render: (_: string, row) =>
        row.isGroup ? (
          <Typography.Text strong>
            {name(row)}
            {row.groupLevelPlan && (
              <Tooltip title="План задан на уровне группы и по категориям не распределяется">
                <Typography.Text type="secondary"> (план по группе)</Typography.Text>
              </Tooltip>
            )}
          </Typography.Text>
        ) : (
          name(row)
        ),
    },
    { title: 'План', dataIndex: 'plan', align: 'right', render: (value: DecimalString | null) => money(value) },
    { title: 'Факт', dataIndex: 'fact', align: 'right', render: (value: DecimalString | null) => money(value) },
    {
      title: 'Отклонение',
      dataIndex: 'varianceAmount',
      align: 'right',
      render: (value: DecimalString | null) => money(value, true),
    },
    {
      title: 'Отклонение, %',
      dataIndex: 'variancePct',
      align: 'right',
      render: (value: DecimalString | null, row) => (
        <PercentValue value={value} reason={row.pctReason} signed />
      ),
    },
  ];
  if (showAnnual) {
    base.push({
      title: 'План на год',
      dataIndex: 'annualPlan',
      align: 'right',
      render: (value: DecimalString | null, row) => (row.isGroup ? money(value) : ''),
    });
  }
  return base;
}

interface PlanFactTableProps {
  planFact: PlanFact;
  /** Полный годовой план групп — только в режиме «Весь год». */
  fullYearPlan: readonly FullYearPlanItem[] | null;
  /** Открыть детализацию факта по строке; без обработчика названия не кликабельны. */
  onSelect?: (row: PlanFactRow) => void;
}

export function PlanFactTable({ planFact, fullYearPlan, onSelect }: PlanFactTableProps) {
  const rows = useMemo(() => buildPlanFactRows(planFact, fullYearPlan), [planFact, fullYearPlan]);
  const tableColumns = useMemo(
    () => columns(fullYearPlan !== null, onSelect),
    [fullYearPlan, onSelect],
  );

  return (
    // Заголовок блока даёт раздел страницы (2.5M): второй такой же внутри карточки читался
    // бы как повтор. Имя таблицы для вспомогательных технологий остаётся при ней.
    <Card>
      <Table<PlanFactRow>
        aria-label="План и факт по статьям"
        size="small"
        rowKey="key"
        columns={tableColumns}
        dataSource={rows}
        pagination={false}
        scroll={{ x: 'max-content' }}
        expandable={{ indentSize: 20 }}
      />
    </Card>
  );
}
