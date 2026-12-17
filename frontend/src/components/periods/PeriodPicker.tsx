import { Flex, Segmented, Select, theme } from 'antd';

import type { DashboardPeriod } from '../../api/dashboard';
import {
  MONTH_OPTIONS,
  PERIOD_MODE_OPTIONS,
  QUARTER_OPTIONS,
  monthPeriod,
  monthPeriodOptions,
  periodModeOf,
  quarterOfMonth,
  type PeriodMode,
} from '../../utils/periods';

const FIRST_MONTH_OF_QUARTER = 3;
const MONTHS_IN_YEAR = 12;

/** Выбор периода: год, режим и его параметры — та же часть выбора, что понимает API. */
export type PeriodSelection = Pick<
  DashboardPeriod,
  'year' | 'month' | 'quarter' | 'periodFrom' | 'periodTo'
>;

interface PeriodPickerProps {
  period: PeriodSelection;
  /** Годы с данными — из календаря периодов backend, а не из константы. */
  years: readonly number[];
  onChange: (next: Partial<PeriodSelection>) => void;
  /** Префикс идентификаторов полей: на странице может быть несколько выборов периода. */
  idPrefix: string;
}

/**
 * Общий выбор периода Dashboard и Справки: месяц, квартал, произвольный диапазон месяцев
 * одного года (2.5C) или «Весь год» (YTD, D46).
 *
 * Смена режима не теряет выбор: месяц и его квартал выводятся друг из друга, а диапазон
 * начинается с выбранного месяца. Конец диапазона не может быть раньше начала — вторая
 * граница подтягивается следом, а не отклоняется запросом.
 */
export function PeriodPicker({ period, years, onChange, idPrefix }: PeriodPickerProps) {
  const { token } = theme.useToken();
  const mode = periodModeOf(period);
  const labelStyle = { color: token.colorTextSecondary };

  const selectMode = (next: PeriodMode) => {
    const empty = { month: null, quarter: null, periodFrom: null, periodTo: null };
    if (next === 'MONTH') {
      const month = period.month ?? (period.quarter ?? 1) * FIRST_MONTH_OF_QUARTER - 2;
      onChange({ ...empty, month });
      return;
    }
    if (next === 'QUARTER') {
      onChange({ ...empty, quarter: period.quarter ?? quarterOfMonth(period.month ?? 1) });
      return;
    }
    if (next === 'RANGE') {
      const first = monthPeriod(period.year, period.month ?? 1);
      const last = monthPeriod(period.year, Math.min((period.month ?? 1) + 2, MONTHS_IN_YEAR));
      onChange({
        ...empty,
        periodFrom: period.periodFrom ?? first,
        periodTo: period.periodTo ?? last,
      });
      return;
    }
    onChange(empty);
  };

  return (
    <>
      <Flex align="center" gap="small">
        <label htmlFor={`${idPrefix}-year`} style={labelStyle}>
          Год
        </label>
        <Select
          id={`${idPrefix}-year`}
          size="large"
          value={period.year}
          style={{ width: 110 }}
          options={years.map((year) => ({ label: String(year), value: year }))}
          onChange={(year: number) => onChange({ year })}
        />
      </Flex>
      <Segmented<PeriodMode>
        size="large"
        value={mode}
        options={[...PERIOD_MODE_OPTIONS]}
        onChange={selectMode}
        aria-label="Режим периода"
      />
      {mode === 'MONTH' && (
        <Flex align="center" gap="small">
          <label htmlFor={`${idPrefix}-month`} style={labelStyle}>
            Месяц
          </label>
          <Select
            id={`${idPrefix}-month`}
            size="large"
            value={period.month}
            style={{ width: 150 }}
            options={[...MONTH_OPTIONS]}
            onChange={(month: number) => onChange({ month, quarter: null })}
          />
        </Flex>
      )}
      {mode === 'RANGE' && (
        <Flex align="center" gap="small" wrap>
          <label htmlFor={`${idPrefix}-period-from`} style={labelStyle}>
            С
          </label>
          <Select
            id={`${idPrefix}-period-from`}
            size="large"
            virtual={false}
            value={period.periodFrom ?? undefined}
            style={{ width: 150 }}
            options={monthPeriodOptions(period.year)}
            onChange={(from: string) =>
              onChange({
                periodFrom: from,
                // Конец не может быть раньше начала: подтягиваем его следом.
                periodTo:
                  period.periodTo != null && period.periodTo < from ? from : period.periodTo,
              })
            }
          />
          <label htmlFor={`${idPrefix}-period-to`} style={labelStyle}>
            по
          </label>
          <Select
            id={`${idPrefix}-period-to`}
            size="large"
            virtual={false}
            value={period.periodTo ?? undefined}
            style={{ width: 150 }}
            options={monthPeriodOptions(period.year)}
            onChange={(to: string) =>
              onChange({
                periodTo: to,
                periodFrom:
                  period.periodFrom != null && period.periodFrom > to ? to : period.periodFrom,
              })
            }
          />
        </Flex>
      )}
      {mode === 'QUARTER' && (
        <Flex align="center" gap="small">
          <label htmlFor={`${idPrefix}-quarter`} style={labelStyle}>
            Квартал
          </label>
          <Select
            id={`${idPrefix}-quarter`}
            size="large"
            value={period.quarter}
            style={{ width: 150 }}
            options={[...QUARTER_OPTIONS]}
            onChange={(quarter: number) => onChange({ month: null, quarter })}
          />
        </Flex>
      )}
    </>
  );
}
