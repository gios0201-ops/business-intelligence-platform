/**
 * Адаптер значений API для ECharts (D54).
 *
 * ECharts принимает только `number`, поэтому это ЕДИНСТВЕННОЕ место, где десятичная строка
 * превращается в число. Результат — координата точки на графике и ничего больше: он не
 * используется для KPI, таблиц, подписей сумм и не читается обратно из графика. Подписи и
 * подсказки берут исходные строки API и форматируются через `utils/formatters.ts`.
 */

import type { DecimalString } from '../api/types';
import { formatCompactAmount } from './formatters';

/**
 * Presentation-only conversion, not for business calculations.
 * `null` остаётся `null`: на графике это разрыв, а не ноль.
 */
export function toChartNumber(value: DecimalString | null): number | null {
  if (value === null) {
    return null;
  }
  const coordinate = Number(value);
  return Number.isFinite(coordinate) ? coordinate : null;
}

/**
 * Подпись деления денежной оси: тот же канонический формат, что у карточек и подсказок,
 * только без символа валюты — рубль назван в названии оси. `780000000` → «780,0 млн».
 *
 * Отдельной шкалы у оси нет: пока ось считала по-своему (компактный `Intl`), а подсказка —
 * по-своему, одно и то же число выглядело на графике двумя разными способами.
 */
export function formatAxisMoney(tick: number): string {
  return Number.isFinite(tick) ? formatCompactAmount(tick.toFixed(2)) : '';
}

const countFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });

/** Подпись деления оси численности: «2 500», а не «2,500». */
export function formatAxisCount(tick: number): string {
  return countFormat.format(tick);
}
