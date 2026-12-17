import { Button, Flex, Grid, Select, Typography } from 'antd';
import type { CatalogYear, Comparison, PeriodCatalog, PeriodRef } from '../../api/types';
import {
  formatPeriod,
  formatPeriodRef,
  formatQuarter,
  type ComparisonTarget,
} from '../../utils/periods';
import { capitalize } from './comparisonLabels';

/** Значение пункта «Предыдущий период» — сравнение по умолчанию. */
export const PREVIOUS_VALUE = 'previous';

export interface ComparisonOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface ComparisonOptionGroup {
  label: string;
  options: ComparisonOption[];
}

/** `m:2026-3` — март 2026, `q:2026-2` — II квартал 2026. */
export function targetKey(target: ComparisonTarget): string {
  return target.quarter != null
    ? `q:${target.year}-${target.quarter}`
    : `m:${target.year}-${target.month}`;
}

const KEY_PATTERN = /^([mq]):(\d{4})-(\d{1,2})$/;

export function parseTargetKey(value: string): ComparisonTarget | null {
  const match = KEY_PATTERN.exec(value);
  if (!match) {
    return null;
  }
  const year = Number.parseInt(match[2], 10);
  const number = Number.parseInt(match[3], 10);
  return match[1] === 'q' ? { year, quarter: number } : { year, month: number };
}

function yearOf(ref: PeriodRef): number | null {
  const first = ref.periods[0];
  return first ? Number.parseInt(first.slice(0, 4), 10) : null;
}

/** Ключ периода из ответа API: основной период или текущая база сравнения. */
export function refKey(ref: PeriodRef | null): string | null {
  const year = ref ? yearOf(ref) : null;
  if (!ref || year === null) {
    return null;
  }
  if (ref.mode === 'QUARTER' && ref.quarter !== null) {
    return targetKey({ year, quarter: ref.quarter });
  }
  if (ref.mode === 'MONTH' && ref.period) {
    return targetKey({ year, month: Number.parseInt(ref.period.slice(5), 10) });
  }
  return null;
}

function suffix(isCurrent: boolean, hasFact: boolean, open: boolean): string {
  if (isCurrent) {
    return ' — основной период';
  }
  if (!hasFact) {
    return ' — нет факта';
  }
  return open ? ' — предварительно' : '';
}

function monthOptions(year: CatalogYear, currentKey: string | null): ComparisonOption[] {
  return year.months.map((item) => {
    const value = targetKey({ year: year.year, month: item.month });
    const isCurrent = value === currentKey;
    return {
      value,
      label: `${capitalize(formatPeriod(item.period))}${suffix(isCurrent, item.has_fact, item.status === 'OPEN')}`,
      disabled: isCurrent || !item.has_fact,
    };
  });
}

function quarterOptions(year: CatalogYear, currentKey: string | null): ComparisonOption[] {
  return [1, 2, 3, 4].map((quarter) => {
    const months = year.months.filter((item) => item.quarter === quarter);
    const hasFact = months.some((item) => item.has_fact);
    const open = months.some((item) => item.has_fact && item.status === 'OPEN');
    const value = targetKey({ year: year.year, quarter });
    const isCurrent = value === currentKey;
    return {
      value,
      label: `${formatQuarter(quarter, year.year)}${suffix(isCurrent, hasFact, open)}`,
      disabled: isCurrent || !hasFact,
    };
  });
}

/**
 * Варианты базы сравнения из календаря — только того же типа, что основной период: месяцы
 * для месяца, кварталы для квартала. Периоды без факта видны с пометкой «нет факта» и не
 * выбираются; годы, где факта нет вовсе, не показываются — выбрать в них нечего.
 */
export function comparisonOptions(
  catalog: PeriodCatalog,
  current: PeriodRef,
): ComparisonOptionGroup[] {
  const currentKey = refKey(current);
  return catalog.years
    .filter((year) => year.has_fact)
    .map((year) => ({
      label: String(year.year),
      options:
        current.mode === 'QUARTER'
          ? quarterOptions(year, currentKey)
          : monthOptions(year, currentKey),
    }));
}

interface ComparisonSelectorProps {
  comparison: Comparison;
  onCompare: (target: ComparisonTarget | null) => void;
  /**
   * Календарь периодов — тот же, из которого страница берёт годы фильтра: один запрос на
   * страницу. `null` — ещё не загружен; выбранная база всё равно видна из ответа Dashboard.
   */
  catalog: PeriodCatalog | null;
}

/** «Основной: август 2026 · Сравнение: [июль 2026 ▾] · Предыдущий период». */
export function ComparisonSelector({ comparison, onCompare, catalog }: ComparisonSelectorProps) {
  const narrow = Grid.useBreakpoint().sm === false;

  const selected = comparison.basis === 'SELECTED';
  const selectedKey = selected ? refKey(comparison.previous) : null;
  const defaultBase =
    !selected && comparison.previous ? ` · ${formatPeriodRef(comparison.previous)}` : '';
  const groups = catalog ? comparisonOptions(catalog, comparison.current) : [];
  const known = groups.some((group) => group.options.some((item) => item.value === selectedKey));
  const fallback: ComparisonOption[] =
    selectedKey && comparison.previous && !known
      ? [{ value: selectedKey, label: capitalize(formatPeriodRef(comparison.previous)) }]
      : [];

  return (
    <Flex wrap align="center" gap="small" style={{ columnGap: 16 }}>
      <Flex align="baseline" gap={6}>
        <Typography.Text type="secondary">Основной:</Typography.Text>
        <Typography.Text strong>{capitalize(formatPeriodRef(comparison.current))}</Typography.Text>
      </Flex>
      {/* На телефоне подпись над списком: иначе название периода обрезается многоточием. */}
      <Flex
        vertical={narrow}
        align={narrow ? 'stretch' : 'center'}
        gap={narrow ? 2 : 6}
        style={narrow ? { flex: '1 1 100%', minWidth: 0 } : { minWidth: 0 }}
      >
        <Typography.Text type="secondary">Сравнение:</Typography.Text>
        <Select<string>
          aria-label="Период сравнения"
          value={selectedKey ?? PREVIOUS_VALUE}
          options={[
            { value: PREVIOUS_VALUE, label: `Предыдущий период${defaultBase}` },
            ...fallback,
            ...groups,
          ]}
          loading={catalog === null}
          onChange={(value) => {
            if (value === PREVIOUS_VALUE) {
              onCompare(null);
              return;
            }
            const target = parseTargetKey(value);
            if (target) {
              onCompare(target);
            }
          }}
          popupMatchSelectWidth={false}
          style={narrow ? { width: '100%' } : { flex: 1, minWidth: 220 }}
        />
      </Flex>
      {selected && (
        <Button size="small" onClick={() => onCompare(null)}>
          Предыдущий период
        </Button>
      )}
    </Flex>
  );
}
